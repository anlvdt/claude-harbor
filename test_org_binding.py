"""Transaction bindings use identity configuration, never sync-owned record mtimes."""
import contextlib
import json
import os
import unittest
import uuid
from unittest.mock import patch

import manager
import profile_store as store
import test_desktop_sync as fixture


class OrgBindingTests(unittest.TestCase):
    def setUp(self):
        self.f = fixture.SyncTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.addCleanup(self.f.tearDown)
        self.sync = fixture.sync
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        for name in ('ROOT', 'NAMES', 'PREFLIGHT_NAMES', 'gui', 'account_dir',
                     'PROFILE_MODELS', 'running_profiles', 'HISTORY_ROOTS',
                     'DESKTOP_ROOTS', 'EXTERNAL_TARGETS', 'BINDING_VALIDATOR'):
            self.stack.enter_context(patch.object(self.sync, name, getattr(self.sync, name, None), create=True))
        for obj, name, value in (
            (manager, 'ROOT', self.sync.ROOT), (manager, 'sync', self.sync),
            (store, 'ROOT', self.sync.ROOT),
            (store, 'REGISTRY', self.sync.ROOT/'profiles.json'),
        ):
            self.stack.enter_context(patch.object(obj, name, value))
        self.stack.enter_context(patch.object(manager, 'running', return_value=[]))
        self.stack.enter_context(patch.object(manager.profile_health, 'inspect_profile', return_value=[]))
        self.profiles = []
        self.accounts = {}
        for pid in ('magpie', 'pro1'):
            p = dict(id=pid, name=pid, kind='magpie' if pid == 'magpie' else 'claude',
                     model='sonnet', bundle='/unused/'+pid+'.app', syncEnabled=True)
            self.profiles.append(p)
            gui = store.gui(p)
            gui.mkdir(parents=True, exist_ok=True)
            aid, org = str(uuid.uuid4()), str(uuid.uuid4())
            (gui/'config.json').write_text(json.dumps({'lastKnownAccountUuid': aid}))
            account = gui/'claude-code-sessions'/aid/org
            account.mkdir(parents=True)
            self.accounts[pid] = account
            if pid == 'magpie':
                target = account/self.f.record.name
                self.f.record.rename(target)
                self.f.record = target
        store.save(self.profiles)

    def configure(self):
        _, pending = manager.configure()
        self.assertEqual(pending, [])

    def add_other_org(self):
        other = self.accounts['magpie'].parent/str(uuid.uuid4())/('local_'+str(uuid.uuid4())+'.json')
        other.parent.mkdir()
        sid = str(uuid.uuid4())
        other.write_text(json.dumps(dict(self.f.d, sessionId=other.stem, cliSessionId=sid)))
        self.f.file.with_name(sid+'.jsonl').write_bytes(self.f.file.read_bytes())
        records = list(other.parent.parent.glob('*/local_*.json'))
        # Sync rewrites records in inventory order; select the first so the
        # last rewrite would make the other org win a fresh mtime selection.
        os.utime(records[1], (100, 100))
        os.utime(records[0], (200, 200))
        self.accounts['magpie'] = records[0].parent
        return records[1]

    def test_multi_org_sync_commits_despite_own_mtime_changes(self):
        other = self.add_other_org()
        self.configure()
        report = self.sync.sync_all()
        self.assertEqual(report['sessions'], 2)
        self.assertEqual(len(self.sync.records()), 4)
        self.assertTrue((self.sync.ROOT/'sync-state.json').exists())
        self.assertIn('threeAppSync', json.loads(other.read_text()))
        self.assertEqual(self.sync.account_dir('magpie'), self.accounts['magpie'])
        self.assertEqual(self.sync.sync_all()['filesChanged'], 0)

    def test_binding_ignores_record_recency_but_next_configure_reselects(self):
        other = self.add_other_org()
        self.configure()
        os.utime(other, (300, 300))
        self.assertEqual(store.account(self.profiles[0]), other.parent)
        self.sync.BINDING_VALIDATOR()
        self.assertEqual(self.sync.account_dir('magpie'), self.accounts['magpie'])
        self.configure()
        self.assertEqual(self.sync.account_dir('magpie'), other.parent)

    def test_account_switch_is_rejected(self):
        self.configure()
        p = self.profiles[0]
        (store.gui(p)/'config.json').write_text(json.dumps({'lastKnownAccountUuid': str(uuid.uuid4())}))
        with self.assertRaises(ValueError):
            self.sync.BINDING_VALIDATOR()

    def test_org_configuration_change_is_rejected_even_with_same_account(self):
        self.configure()
        config = store.gui(self.profiles[0])/'config.json'
        data = json.loads(config.read_text())
        data['lastKnownOrganizationUuid'] = str(uuid.uuid4())
        config.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            self.sync.BINDING_VALIDATOR()

    def test_bound_org_removal_is_rejected(self):
        self.configure()
        self.accounts['pro1'].rmdir()
        with self.assertRaises(ValueError):
            self.sync.BINDING_VALIDATOR()

    def test_selection_change_is_rejected(self):
        self.configure()
        self.profiles[0]['syncEnabled'] = False
        store.save(self.profiles)
        with self.assertRaises(ValueError):
            self.sync.BINDING_VALIDATOR()

    def test_legacy_org_switch_is_rejected(self):
        p = self.profiles[0]
        p['legacyAccount'] = 'fixture'
        auth = self.sync.ROOT/'home/.config/magpie/claude-accounts/fixture/.claude.json'
        auth.parent.mkdir(parents=True)
        identity = dict(accountUuid=self.accounts['magpie'].parent.name,
                        organizationUuid=self.accounts['magpie'].name)
        auth.write_text(json.dumps({'oauthAccount': identity}))
        store.save(self.profiles)
        self.configure()
        identity['organizationUuid'] = str(uuid.uuid4())
        auth.write_text(json.dumps({'oauthAccount': identity}))
        with self.assertRaises(ValueError):
            self.sync.BINDING_VALIDATOR()

    def test_configuration_switch_during_sync_rolls_back_writes(self):
        self.configure()
        before = self.f.record.read_bytes()
        original = self.sync.copy_session
        def switch_after_copy(*args):
            result = original(*args)
            config = store.gui(self.profiles[0])/'config.json'
            data = json.loads(config.read_text())
            data['lastKnownOrganizationUuid'] = str(uuid.uuid4())
            config.write_text(json.dumps(data))
            return result
        with patch.object(self.sync, 'copy_session', side_effect=switch_after_copy):
            with self.assertRaises(ValueError):
                self.sync.sync_all()
        self.assertEqual(self.f.record.read_bytes(), before)
        self.assertFalse((self.sync.ROOT/'sync-state.json').exists())
        self.assertEqual(len(self.sync.records()), 1)


if __name__ == '__main__':
    unittest.main()
