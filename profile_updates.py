"""One update schedule per clone, with immutable, vendor-signed release inputs."""
import fcntl
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import tempfile
import time
import zipfile

import profile_store as store
from backend_protocol import BackendError
from safe_io import atomic_write, contained, private_dir, stable_read

BASE = 'https://downloads.claude.ai/releases/darwin/universal/'
REQUIREMENT = ('anchor apple generic and identifier "com.anthropic.claudefordesktop" '
               'and certificate leaf[subject.OU] = "Q6L2SF6YDW"')


def version(value):
    if not re.fullmatch(r'[0-9]+(?:\.[0-9]+){2,3}', value):
        raise ValueError('Invalid version')
    return tuple(map(int, value.split('.')))


def app_version(app):
    return plistlib.loads((app/'Contents/Info.plist').read_bytes())['CFBundleShortVersionString']


def verify(app, expected):
    subprocess.run(['/usr/bin/codesign', '--verify', '--deep', '--strict', '-R='+REQUIREMENT,
                    str(app)], check=True, capture_output=True, timeout=100)
    if app_version(app) != expected:
        raise ValueError('Release mismatch')


def fetch(url, dest=None):
    args = ['/usr/bin/curl', '-q', '--proto', '=https', '--fail', '--silent', '--show-error',
            '--connect-timeout', '15', '--max-time', '1800' if dest else '35',
            '--max-filesize', '1200000000' if dest else '2097152']
    if dest:
        args += ['--output', str(dest)]
    return subprocess.run(args+[url], check=True, capture_output=True).stdout


def latest():
    feed = json.loads(fetch(BASE+'RELEASES.json'))
    tag = feed['currentRelease']
    version(tag)
    release = next(r['updateTo'] for r in feed['releases'] if r['version'] == tag)
    url = release['url']
    if release['version'] != tag or not re.fullmatch(re.escape(BASE+tag+'/')+r'Claude-[a-fA-F0-9]+\.zip', url):
        raise ValueError('Unexpected release URL')
    return tag, url


def local_version(app):
    try:
        tag = app_version(app)
        version(tag)
        return tag
    except (OSError, ValueError, KeyError, TypeError, plistlib.InvalidFileException):
        return None


def prepare(tag, url, original):
    if local_version(original) == tag:
        verify(original, tag)
        return original
    if not url:
        raise BackendError('source_unavailable')
    cache = store.ROOT/'updates'
    private_dir(cache)
    target = cache/tag/'Claude.app'
    with (cache/(tag+'.lock')).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if target.exists():
            try:
                verify(target, tag)
                return target
            except (ValueError, subprocess.CalledProcessError):
                # Quarantine a damaged cache instead of retrying it forever.
                target.rename(target.with_name('invalid-' + str(time.time_ns())))
        with tempfile.TemporaryDirectory(dir=cache) as temp:
            archive = Path(temp)/'release.zip'
            fetch(url, archive)
            with zipfile.ZipFile(archive) as z:
                if sum(i.file_size for i in z.infolist()) > 4_000_000_000:
                    raise ValueError('Oversize release')
                for name in z.namelist():
                    if Path(name).is_absolute() or '..' in Path(name).parts:
                        raise ValueError('Invalid archive path')
            dest = Path(temp)/'expanded'
            subprocess.run(['/usr/bin/ditto','-x','-k',str(archive),str(dest)],
                           check=True, capture_output=True, timeout=180)
            app = contained(dest/'Claude.app', dest)
            verify(app, tag)
            private_dir(target.parent)
            app.rename(target)
    return target


def schedule(profile):
    pid = profile['id']
    label = 'io.github.anlvdt.claudeharbor.update.'+pid
    path = Path.home()/'Library/LaunchAgents'/(label+'.plist')
    args = ['/usr/bin/python3', str(store.ROOT/'manager.py'), 'auto-update', pid]
    data = plistlib.dumps(dict(Label=label, ProgramArguments=args, StartInterval=180, RunAtLoad=True,
                               ProcessType='Background', LowPriorityIO=True))
    domain = 'gui/'+str(os.getuid())
    def launch(*argv):
        return subprocess.run(['/bin/launchctl', *argv], capture_output=True, timeout=20).returncode
    enabled = profile.get('autoUpdate', True)
    if path.exists() and plistlib.loads(path.read_bytes()).get('Label') != label:
        raise ValueError('Unexpected launch agent')
    if not enabled or profile.get('uninstalled') or profile.get('removalPending') or not Path(profile['bundle']).is_dir():
        if path.exists():
            if launch('bootout', domain+'/'+label) and not launch('print', domain+'/'+label):
                raise BackendError('operation_failed')
            path.unlink()
        return
    if not path.exists() or path.read_bytes() != data:
        atomic_write(path, data)
        launch('bootout', domain+'/'+label)
    if launch('print', domain+'/'+label) and launch('bootstrap', domain, str(path)):
        raise BackendError('operation_failed')


def set_enabled(pid, enabled):
    with (store.ROOT/'registry.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        profiles = store.load()
        item = next((p for p in profiles if p['id']==pid), None)
        if not item:
            raise BackendError('profile_missing')
        item['autoUpdate'] = enabled
        store.save(profiles)
    schedule(item)
    return {'enabled': enabled}


def status(p):
    path = store.ROOT/'profiles'/p['id']/'update.json'
    try:
        return json.loads(stable_read(path, store.ROOT)[0])
    except (OSError, ValueError):
        return {}


def update(pid, manager, automatic, expected=None):
    p = next((p for p in store.load() if p['id']==pid), None)
    if not p:
        raise BackendError('profile_missing')
    if p.get('uninstalled') or p.get('removalPending') or (automatic and not p.get('autoUpdate', True)):
        return {'state':'disabled'}
    base = store.ROOT/'profiles'/pid
    app = Path(p['bundle'])
    if app.parent != Path.home()/'Applications' or not app.is_dir() or app.is_symlink():
        raise BackendError('profile_missing')
    with (base/'update.lock').open('a') as lock:
        # The exit hook and the explicit installation may arrive together.
        if expected is not None:
            version(expected)
            fcntl.flock(lock, fcntl.LOCK_EX)
            p = next((item for item in store.load() if item['id']==pid), None)
            if not p or p['bundle'] != str(app) or p.get('removalPending') or p.get('uninstalled'):
                raise BackendError('profile_missing')
        else:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        prior = status(p)
        if expected is not None:
            if version(app_version(app)) >= version(expected) and app_version(app) == p.get('sourceVersion'):
                return {'state':'installed', 'version':app_version(app)}
            if prior.get('state') != 'pending' or prior.get('version') != expected:
                raise BackendError('store_busy')
        now = time.time()
        def save(state, tag=''):
            info = {'state':state, 'version':tag, 'checked':int(time.time())}
            atomic_write(base/'update.json', json.dumps(info).encode())
            return info
        try:
            current = app_version(app)
            if current != p.get('sourceVersion') or plistlib.loads((app/'Contents/Info.plist').read_bytes())['CFBundleIdentifier'] != p['bundleID']:
                raise BackendError('clone_stale')
            # Read the actual bundle before trusting the last check. A newer
            # signed Claude on disk can be installed even without network access.
            local = local_version(manager.SOURCE)
            if local and version(local) <= version(current):
                local = None
            if (automatic and not local and prior.get('state') in ('current','installed')
                    and prior.get('version') == current and 0 <= now-prior.get('checked',0) < 1800):
                return prior
            source = None
            if prior.get('state') == 'pending':
                tag = prior['version']
                if version(tag) > version(current) and (expected or not local or version(local) <= version(tag)):
                    cached = store.ROOT/'updates'/tag/'Claude.app'
                    candidate = cached if cached.exists() else manager.SOURCE
                    if local_version(candidate) == tag:
                        if automatic and manager.running([p]):
                            return prior
                        try:
                            verify(candidate, tag)
                            source = candidate
                        except (ValueError, subprocess.CalledProcessError):
                            if candidate != cached:
                                raise
            if source is None and expected is not None:
                raise BackendError('source_unavailable')
            if source is None:
                save('checking')
                try:
                    tag, url = latest()
                except (OSError, subprocess.SubprocessError, ValueError, KeyError, StopIteration):
                    if not local:
                        raise
                    tag, url = local, None
                if local and version(local) > version(tag):
                    tag, url = local, None
                if version(tag) <= version(current):
                    return save('current', current)
                save('downloading', tag)
                source = prepare(tag, url, manager.SOURCE)
            if manager.running([p]):
                return save('pending', tag)
            save('installing', tag)
            try:
                manager.create(p['name'], p['kind'], repair_id=pid, release=(source, tag, automatic))
            except (BlockingIOError, BackendError) as error:
                if isinstance(error, BackendError) and error.code not in ('profiles_running', 'store_busy'):
                    raise
                # A second profile may be swapping bundles, or this app may
                # have reopened. Keep the verified release for an offline retry.
                return save('pending', tag)
            return save('installed', tag)
        except BlockingIOError:
            return save('retry')
        except Exception:
            save('failed')
            raise
