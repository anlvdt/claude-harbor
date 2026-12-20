import fcntl
import json
import unittest
import uuid
from unittest.mock import patch

import manager
import profile_store as store
import sync_transaction
import test_org_binding
from backend_protocol import BackendError


class TransferTests(unittest.TestCase):
    def setUp(self):
        test_org_binding.OrgBindingTests.setUp(self)
        self.f.d['gitAnchors'] = [{'gitRoot': '/test'}]
        self.f.record.write_text(json.dumps(self.f.d))
    source = 'magpie'
    target = 'pro1'

    def options(self):
        return manager.dispatch(['transfer-list', self.source, self.target])['choices']

    def copy(self, option):
        return manager.dispatch(['transfer', self.source, self.target, option['key']])

    def test_project_copy_keeps_children_prior_memory_and_account_boundary(self):
        self.profiles[1]['syncEnabled'] = False
        store.save(self.profiles)
        f = self.f
        previous = str(uuid.uuid4())
        f.file.with_name(previous+'.jsonl').write_text(f.file.read_text().replace(f.cli,previous))
        f.d.update(priorCliSessionIds=[previous], permissionMode='auto', pinCopyId='private',
                   sessionPermissionUpdates=['allow'], remoteControlUserEnabled=True)
        f.record.write_text(json.dumps(f.d))
        child = f.record.with_name('local_'+str(uuid.uuid4())+'.json')
        sid = str(uuid.uuid4())
        child.write_text(json.dumps(dict(f.d, cliSessionId=sid, sessionId=child.stem,
            originCwd='/test', cwd='/test/.claude/worktrees/child', spawnedFrom={'sessionId': f.local})))
        f.file.with_name(sid+'.jsonl').write_text(f.file.read_text().replace(f.cli,sid))
        for sub in ['memory/MEMORY.md', f.cli+'/subagents/note']:
            path = f.file.parent/sub
            path.parent.mkdir(parents=True)
            path.write_text('fixture')
        original = f.record.read_bytes()
        project = next(c for c in self.options() if c['project'])
        self.assertEqual(project['count'],2)
        report = self.copy(project)
        self.assertEqual(report['copied'],2)
        self.assertEqual(f.record.read_bytes(),original)
        dest = self.accounts[self.target]
        out = json.loads((dest/f.record.name).read_text())
        self.assertEqual(out['permissionMode'],'default')
        self.assertFalse(out['remoteControlUserEnabled'])
        self.assertNotIn('pinCopyId',out)
        self.assertNotIn('sessionPermissionUpdates',out)
        self.assertEqual(json.loads((dest/child.name).read_text())['spawnedFrom']['sessionId'],f.local)
        folder = self.sync.code(self.target)/'projects/-test'
        for sub in [previous+'.jsonl','memory/MEMORY.md',f.cli+'/subagents/note']:
            self.assertTrue((folder/sub).exists())
        self.assertEqual(self.copy(project)['skipped'],2)
        self.assertFalse(store.load()[1]['syncEnabled'])
        members = json.loads((store.ROOT/'sync-state.json').read_text())['members']
        self.assertEqual(members[str(f.record)],members[str(dest/f.record.name)])

    def test_single_with_two_worktrees_no_memory(self):
        second = self.f.file.parent.parent/'-other'/self.f.file.name
        second.parent.mkdir()
        second.write_bytes(self.f.file.read_bytes()+b'{}\n')
        memory = self.f.file.parent/'memory'
        memory.mkdir()
        (memory/'note').write_text('private')
        self.copy(next(c for c in self.options() if not c['project']))
        dst = self.sync.code(self.target)/'projects'
        self.assertEqual((dst/'-other'/second.name).read_bytes(),second.read_bytes())
        self.assertFalse((dst/'-test/memory').exists())

    def test_rejects_reversed_stale_and_same(self):
        entry = self.options()[0]
        with self.assertRaises(BackendError):
            manager.dispatch(['transfer-list',self.source,self.source])
        with self.assertRaises(BackendError):
            manager.dispatch(['transfer',self.target,self.source,entry['key']])
        self.f.record.write_text(json.dumps(dict(self.f.d,title='changed')))
        with self.assertRaises(BackendError): self.copy(entry)
        self.assertFalse(list(self.accounts[self.target].glob('local*')))

    def test_target_lock_and_rollback(self):
        entry = self.options()[0]
        with (store.ROOT/'profiles'/self.target/'transfer.lock').open('a') as lease:
            fcntl.flock(lease,fcntl.LOCK_SH)
            with self.assertRaises(BlockingIOError): self.copy(entry)
        with patch.object(sync_transaction.Transaction,'commit',side_effect=RuntimeError):
            with self.assertRaises(RuntimeError): self.copy(entry)
        self.assertFalse(list(self.accounts[self.target].glob('local*')))
        self.assertFalse(list(self.sync.code(self.target).rglob('*.jsonl')))
        self.assertFalse(sync_transaction.pending(store.ROOT))

    def test_tombstone_not_restored(self):
        marker = self.accounts[self.target]/('deleted_'+self.f.local[6:])
        marker.touch()
        self.assertEqual(self.copy(self.options()[0])['skipped'],1)
        self.assertFalse((marker.parent/self.f.record.name).exists())

    def test_no_project_or_generic_folder(self):
        for folder in (None, '/', str(store.Path.home()), str(store.Path.home()/'Downloads'), '/random-cwd'):
            self.f.record.write_text(json.dumps(dict(self.f.d, cwd=folder, gitAnchors=[])))
            self.assertEqual(self.options(), [])
        for cmd in (['sync'], ['import','--source','/test']):
            with self.assertRaises(BackendError): manager.dispatch(cmd)

    def test_updated_handoff_keeps_destination_and_is_idempotent(self):
        entry = next(c for c in self.options() if not c['project'])
        self.copy(entry)
        old = self.sync.code(self.target)/'projects/-test'/self.f.file.name
        before = old.read_bytes()
        f=self.f
        f.turn(f.rows, f.d, 'new step', f.cli)
        f.write(f.file, f.record, f.rows, f.d)
        self.assertEqual(self.copy(entry)['copied'], 1)
        self.assertEqual(old.read_bytes(), before)
        self.assertEqual(self.copy(entry)['skipped'], 1)
        self.assertEqual(len(list(old.parent.glob('*.jsonl'))), 2)
