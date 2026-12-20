"""Remove a registered clone only. Never accept deletion paths from the UI."""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import plistlib
import re
import shutil

from backend_protocol import BackendError
import profile_store as store
import profile_updates
from safe_io import atomic_write, contained, digest, stable_read


def checked_profile(pid):
    profiles = store.load()
    p = next((x for x in profiles if x['id']==pid), None)
    if not p:
        raise BackendError('profile_missing')
    apps = Path.home()/'Applications'
    app = Path(p['bundle'])
    if (not p['name'].casefold().startswith('claude') or app.name != p['name']+'.app'
            or app.parent != apps or p['bundleID'] != 'local.anle.claude.desktop.'+pid
            or app.name.casefold() in ('claude.app','claude harbor.app','claude harbor.previous.app')
            or any(x['id'] != pid and (x['id'].casefold()==pid.casefold()
                or x['bundle'].casefold()==str(app).casefold() or x['bundleID']==p['bundleID']) for x in profiles)):
        raise BackendError('unsafe_clone')
    contained(app, apps)
    base = contained(store.ROOT/'profiles'/pid, store.ROOT)
    if base.exists() and not base.is_dir():
        raise BackendError('unsafe_clone')
    return profiles, p, app, base


def bundles(app, p):
    pattern = re.compile(re.escape(app.name)+r'\.harbor-(?:backup|incomplete)-[0-9a-f]{32}')
    paths = [f for f in app.parent.iterdir() if pattern.fullmatch(f.name)]
    if app.exists():
        paths.append(app)
    for f in paths:
        contained(f, app.parent)
        info = plistlib.loads(stable_read(f/'Contents/Info.plist', f)[0])
        if (info.get('CFBundleIdentifier') != p['bundleID'] or info.get('CFBundleExecutable') != 'Claude'
                or not contained(f/'Contents/MacOS/Claude.bin', f).is_file()):
            raise BackendError('unsafe_clone')
    return paths


def prepare(pid):
    _, p, app, base = checked_profile(pid)
    paths = bundles(app, p)
    fingerprint = [(str(f),f.stat().st_dev,f.stat().st_ino) for f in sorted(paths+[base]) if f.exists()]
    key = digest(json.dumps([p,fingerprint],sort_keys=True).encode())
    return dict(name=p['name'], app=str(app), present=app.exists(), copies=len(paths),
                data=str(base), key=key)


def private_files(p, base):
    library = Path.home()/'Library'
    bid = p['bundleID']
    for category, suffix in [('Caches',''),('Caches','.ShipIt'),('HTTPStorages',''),
                             ('HTTPStorages','.binarycookies'),('WebKit',''),('Preferences','.plist'),
                             ('Saved Application State','.savedState'),('Application Support','')]:
        f = contained(library/category/(bid+suffix), library)
        if f.exists():
            yield f
    # Older transfers entirely within this profile. Cross-account exports are shared.
    for directory in (store.ROOT/'transfers').glob('*'):
        report = directory/'report.json'
        if report.is_file():
            meta = json.loads(stable_read(report, store.ROOT)[0])
            if meta.get('source') == meta.get('target') == p['id']:
                yield contained(directory, store.ROOT)
    for directory in (store.ROOT/'sync-backups').glob('*'):
        index = directory/'paths.json'
        if not index.is_file():
            continue
        entries = json.loads(stable_read(index, store.ROOT)[0])
        owned = [e for e in entries if Path(os.path.abspath(e['path'])).is_relative_to(base)]
        for e in owned:
            if e.get('backup'):
                backup = Path(e['backup'])
                if backup.parent != directory or not backup.name.isdecimal():
                    raise BackendError('unsafe_clone')
                if backup.exists():
                    yield contained(backup, store.ROOT)


def scrub(p, base):
    root = store.ROOT
    def inside(value):
        return isinstance(value,str) and (value==str(base) or value.startswith(str(base)+'/'))
    for name in ('history-index.json', 'history-audit.json', 'sync-state.json',
                 'profiles.previous.json', 'clone-repair.json'):
        path = root/name
        if not path.exists():
            continue
        raw = stable_read(path,root)[0]
        data = json.loads(raw)
        if name=='clone-repair.json':
            if data.get('previous',{}).get('id')==p['id']:
                path.unlink()
            continue
        if name=='profiles.previous.json':
            data['profiles'] = [x for x in data['profiles'] if x['id']!=p['id']]
        elif name=='sync-state.json':
            members = data['members']
            removed = {v for k,v in members.items() if inside(k)}
            data['members'] = {k:v for k,v in members.items() if not inside(k)}
            for group in removed-set(data['members'].values()):
                data.get('auxiliary',{}).pop(group,None)
                data.get('targets',{}).pop(group,None)
            for targets in data.get('targets',{}).values():
                if p['id'] in targets:
                    targets.remove(p['id'])
        else:
            for key in ('paths','sources'):
                if key in data:
                    data[key] = {k:v for k,v in data[key].items() if not inside(k)}
            if 'warnings' in data:
                data['warnings'] = [w for w in data['warnings'] if str(base)+'/' not in json.dumps(w)]
        if json.loads(raw) != data:
            atomic_write(path,json.dumps(data,ensure_ascii=False).encode())


def erase(path):
    if path.is_symlink():
        raise BackendError('unsafe_clone')
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def remove(pid, mode, key, confirmation, manager):
    if mode not in ('keep','purge'):
        raise BackendError('invalid_request')
    root = store.ROOT
    with contextlib.ExitStack() as stack:
        def lock(path, flags=fcntl.LOCK_EX):
            contained(path,root)
            handle = stack.enter_context(path.open('a'))
            fcntl.flock(handle, flags | fcntl.LOCK_NB)
        lock(root/'registry.lock')
        lock(root/'sync.lock',fcntl.LOCK_SH)
        profiles, p, app, base = checked_profile(pid)
        if manager.recovery_issues():
            raise BackendError('recovery_required')
        if confirmation != p['name'] or prepare(pid)['key'] != key:
            raise BackendError('stale_removal')
        if base.exists():
            lock(base/'update.lock')
            lock(base/'transfer.lock')
        elif mode == 'keep' and not p.get('removalPending'):
            raise BackendError('unsafe_clone')
        if manager.running([p]):
            raise BackendError('profiles_running')
        targets = bundles(app,p)
        if mode=='keep' and not targets and not p.get('removalPending'):
            raise BackendError('invalid_request')
        extra = list(private_files(p,base)) if mode=='purge' else []
        stage = contained(root/('uninstall-'+pid),root)
        if stage.exists() and not p.get('removalPending'):
            raise BackendError('unsafe_clone')
        if p.get('removalPending')=='purge' and mode!='purge':
            raise BackendError('stale_removal')
        # Keep a retryable registry entry until cleanup completes. If interrupted
        # never resume a destructive operation without a fresh confirmation.
        profile_updates.schedule(dict(p,autoUpdate=False))
        p['removalPending'] = mode
        try:
            store.save(profiles)
            stage.mkdir(mode=0o700,exist_ok=True)
            for path in targets:
                path.rename(stage/path.name)
            erase(stage)
            if mode=='purge':
                scrub(p,base)
                for path in extra:
                    erase(path)
                erase(base)
                remaining = [x for x in profiles if x['id']!=pid]
                # store.save would put the deleted row back into profiles.previous.
                atomic_write(store.REGISTRY,json.dumps({'version':1,'profiles':remaining},ensure_ascii=False).encode())
            else:
                p.pop('removalPending',None)
                p['uninstalled']=True
                store.save(profiles)
        except Exception as exc:
            raise BackendError('removal_incomplete') from exc
        return {'removed':pid, 'kept':mode=='keep'}
