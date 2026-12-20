"""Explicit one-way local Code copies, independent of the sync checkboxes."""
import fcntl
import json
import re
import uuid
import time
from pathlib import Path

import profile_store as store
import sync_transaction
from backend_protocol import BackendError
from safe_io import contained, digest, stable_read, transcript_rows

# Never grant the source account's trust, tools, remote access or credentials.
FIELDS = """sessionId cliSessionId priorCliSessionIds title titleSource cwd originCwd
folderPlace branch sourceBranch worktreeName worktreePath enteredWorktree recordKind
createdAt lastActivityAt completedTurns latestUserFrameAt lastAssistantUuid
lastAssistantCliSessionId postTurnSummary postTurnSummaryFor isArchived archived
isStarred spawnedFrom rewindEdges priorCliSessionLeftAt""".split()


def token(*parts):
    return digest(json.dumps(parts, sort_keys=True).encode())


def records(account):
    for path in sorted(account.glob('local_*.json')):
        if (account / ('deleted_' + path.stem[6:])).exists():
            continue
        data = json.loads(stable_read(path, store.ROOT)[0])
        if not data.get('cliSessionId'):
            continue
        if data.get('sessionId') != path.stem or str(uuid.UUID(path.stem[6:])) != path.stem[6:]:
            raise ValueError('Invalid local record')
        for sid in [data['cliSessionId'], *data.get('priorCliSessionIds', [])]:
            if str(uuid.UUID(sid)) != sid:
                raise ValueError('Invalid transcript identifier')
        yield path, data


def pair(source, target):
    profiles = {p['id']: p for p in store.load()}
    if source == target or not {source, target} <= profiles.keys():
        raise BackendError('invalid_request')
    result = []
    for pid in (source, target):
        p = profiles[pid]
        account = contained(store.account(p), store.gui(p)/'claude-code-sessions')
        contained(account, store.ROOT/'profiles'/pid)
        if not account.is_dir():
            raise BackendError('profiles_not_ready')
        result.append((p, account))
    return result


def project_folder(data):
    """Never treat a default working directory as an entire project."""
    place = data.get('folderPlace') or {}
    raw = data.get('originCwd') or (place.get('origin') or {}).get('cwd') or data.get('cwd')
    if not isinstance(raw, str) or not Path(raw).is_absolute() or '..' in Path(raw).parts:
        return None
    path = Path(raw)
    home = Path.home()
    generic = {home, *home.parents, *(home/name for name in
               ('Desktop','Downloads','Documents','Applications','Library','Movies','Music','Pictures','Public','Documents/Codex'))}
    if path in generic or path.name.startswith('.') or path.parts[1:2] in [('tmp',), ('private',), ('var',), ('System',)]:
        return None
    if any(part in {'.Trash', 'claude-code-sessions', 'scratch', 'scratchpad'} for part in path.parts):
        return None
    anchors = [a.get('gitRoot') for a in data.get('gitAnchors') or [] if isinstance(a, dict)]
    explicit = data.get('projectId') or str(path) in anchors or (path/'.git').exists()
    selected = (place.get('origin') or place).get('cwd') == str(path) and path.is_dir()
    if not (explicit or selected):
        return None
    return str(path)


def choices(bindings):
    (_, account), _ = bindings
    identity = [(p['id'], p['name'], str(a)) for p, a in bindings]
    groups = {}
    for path, data in records(account):
        cwd = project_folder(data)
        if not cwd:
            continue
        groups.setdefault(cwd, []).append((path, data))
    for cwd, group in groups.items():
        group.sort(key=lambda item: item[1].get('lastActivityAt') or 0, reverse=True)
        for items in [group] + [[entry] for entry in group]:
            project = items is group
            key = token(identity, cwd, project, [(p.name, d['cliSessionId'], d.get('title')) for p,d in items])
            yield dict(key=key, folder=cwd, count=len(items), project=project,
                       title='' if project else (items[0][1].get('title') or items[0][0].stem),
                       date=items[0][1].get('lastActivityAt') or 0), items


def catalog(source, target):
    return sorted((option for option, _ in choices(pair(source, target))),
                  key=lambda item: -item['date'])


def transfer(source, target, key, running):
    root = store.ROOT
    bindings = pair(source, target)
    (_, _), (dest, account) = bindings
    if running([dest]):
        raise BackendError('profiles_running')
    with (root/'registry.lock').open('a') as registry, (root/'sync.lock').open('a') as shared, \
            (root/'profiles'/target/'transfer.lock').open('a') as lease:
        for lock, mode in [(registry, fcntl.LOCK_EX), (shared, fcntl.LOCK_SH), (lease, fcntl.LOCK_EX)]:
            fcntl.flock(lock, mode | fcntl.LOCK_NB)
        if sync_transaction.pending(root):
            raise BackendError('recovery_required')
        if running([dest]) or pair(source, target) != bindings:
            raise BackendError('store_busy')
        for option, selected in choices(bindings):
            if option['key'] == key:
                break
        else:
            raise BackendError('invalid_request')
        state_path = root/'sync-state.json'
        raw = stable_read(state_path, root)[0] if state_path.exists() else None
        state = json.loads(raw) if raw else {'version': 1, 'members': {}}
        if state.get('version') != 1 or not isinstance(state.get('members'), dict):
            raise BackendError('recovery_required')
        existing = {}
        for path, data in records(account):
            for identifier in (path.stem, data['cliSessionId'], state['members'].get(str(path)),
                               data.get('threeAppSync', {}).get('group')):
                if identifier:
                    existing.setdefault(identifier, []).append(data)
        tx = sync_transaction.Transaction(root)
        try:
            result = copy_selected(tx, bindings, selected, option, state, existing)
            if result['copied']:
                # Record lineage without changing source records. A future Sync
                # must not fan these copies out as unrelated conversations.
                tx.guards[str(state_path)] = digest(raw) if raw is not None else None
                tx.write(state_path, json.dumps(state, ensure_ascii=False).encode())
            if pair(source, target) != bindings or running([dest]):
                raise BackendError('store_busy')
            for path, checksum in {**tx.guards, **tx.expected}.items():
                if digest(stable_read(path, root)[0]) != checksum:
                    raise BackendError('verification_failed')
            tx.commit()
            return result
        except BaseException:
            if tx.state != 'committed':
                tx.rollback()
            raise


def copy_selected(tx, bindings, selected, option, state, existing):
    (src, _), (dst, account) = bindings
    root = store.ROOT
    a, b = [root/'profiles'/p['id']/'code' for p in (src, dst)]
    copied = skipped = conflicts = 0
    refs = [f for k in ('plans', 'paste-cache') for f in (a/k).glob('*') if f.is_file()]

    def read(path):
        data = stable_read(path, root)[0]
        tx.guards.setdefault(str(path), digest(data))
        return data

    def put(path, data, optional=False):
        nonlocal conflicts
        contained(path, root)
        if path.exists():
            if read(path) != data:
                if not optional:
                    raise BackendError('store_busy')
                conflicts += 1
            return
        tx.guards[str(path)] = None
        tx.write(path, data)

    def tree(folder, target, optional=False):
        contained(folder, root)
        for f in folder.rglob('*'):
            contained(f, root)
            if f.is_file():
                put(target/f.relative_to(folder), read(f), optional)

    for path, record in selected:
        local = path.stem
        cli = record['cliSessionId']
        group = state['members'].get(str(path)) or record.get('threeAppSync', {}).get('group')
        if (account/('deleted_'+local[6:])).exists():
            skipped += 1
            continue
        matches = existing.get(local, []) + existing.get(cli, []) + existing.get(group, [])
        previous = record.get('priorCliSessionIds', [])
        mapping = {sid: sid for sid in [cli, *previous]}
        if matches:
            # Keep both branches when the user hands a changed session back.
            # Never overwrite work already performed in the destination.
            def marker(d):
                return (d.get('lastAssistantUuid'), d.get('latestUserFrameAt'), d.get('completedTurns'))
            if option['project'] or any(marker(d)==marker(record) for d in matches):
                skipped += 1
                continue
            mapping = {sid: str(uuid.uuid4()) for sid in mapping}
            local = 'local_'+str(uuid.uuid4())
        if (account/(local+'.json')).exists():
            raise BackendError('store_busy')
        if json.loads(read(path)) != record:
            raise BackendError('store_busy')
        for sid, mapped in mapping.items():
            files = list((a/'projects').glob('*/'+sid+'.jsonl'))
            if not files:
                raise BackendError('verification_failed')
            for file in files:
                data = read(file)
                has_messages = False
                remapped = []
                for row in transcript_rows(data, file):
                    if row.get('type') in ('assistant', 'user'):
                        has_messages = True
                    if mapped != sid:
                        if row.get('sessionId') in mapping:
                            row['sessionId'] = mapping[row['sessionId']]
                        remapped.append(json.dumps(row, ensure_ascii=False))
                if remapped:
                    data = ('\n'.join(remapped)+'\n').encode()
                if not has_messages:
                    raise BackendError('verification_failed')
                target_file = b/file.parent.relative_to(a)/(mapped+'.jsonl')
                put(target_file, data)
                tree(file.with_suffix(''), target_file.with_suffix(''))
                for f in refs:
                    if f.name.encode() in data:
                        put(b/f.relative_to(a), read(f), True)
            for category in ('file-history', 'tasks'):
                tree(a/category/sid, b/category/mapped)
        tree(store.gui(src)/'side-session-notes'/path.stem, store.gui(dst)/'side-session-notes'/local)
        out = {k: record[k] for k in FIELDS if k in record}
        out.update(sessionId=local, cliSessionId=mapping[cli], priorCliSessionIds=[mapping[v] for v in previous])
        if not option['project']:
            out.pop('spawnedFrom', None)
            out.update(isArchived=False, archived=False, lastActivityAt=int(time.time()*1000))
        if record.get('lastAssistantCliSessionId') in mapping:
            out['lastAssistantCliSessionId'] = mapping[record['lastAssistantCliSessionId']]
        out.update(model=dst['model'], permissionMode='default', remoteControlUserEnabled=False)
        group = group or str(uuid.uuid4())
        state['members'][str(path)] = state['members'][str(account/(local+'.json'))] = group
        meta = record.get('threeAppSync', {})
        out['threeAppSync'] = {'group': group, 'priorMap': meta.get('priorMap', {})}
        if 'allowedTargets' in meta:
            out['threeAppSync']['allowedTargets'] = meta['allowedTargets']
        put(account/(local+'.json'), json.dumps(out, ensure_ascii=False).encode())
        copied += 1
    if option['project'] and copied:
        slug = re.sub('[^a-zA-Z0-9]', '-', option['folder'])
        tree(a/'projects'/slug/'memory', b/'projects'/slug/'memory', True)
    return dict(copied=copied, skipped=skipped, conflicts=conflicts, files=len(tx.changes))
