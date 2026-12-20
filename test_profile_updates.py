import contextlib
import fcntl
import json
from pathlib import Path
import plistlib
import tempfile
import unittest
from unittest.mock import patch
import subprocess

import manager
import profile_store as store
import profile_updates as u
from backend_protocol import BackendError


class UpdateTests(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.home = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.root = self.home/'data'
        stack.enter_context(patch.object(Path,'home',return_value=self.home))
        for module,key,path in [(manager,'ROOT',self.root),(store,'ROOT',self.root),
                                (store,'REGISTRY',self.root/'profiles.json'),(manager,'SOURCE',self.home/'Claude.app')]:
            stack.enter_context(patch.object(module,key,path))
        self.create = stack.enter_context(patch.object(manager,'create'))
        self.running = stack.enter_context(patch.object(manager,'running',return_value=[]))
        self.latest = stack.enter_context(patch.object(u,'latest',return_value=('19.10.0','URL')))
        self.verify = stack.enter_context(patch.object(u,'verify'))
        self.profiles=[]
        for pid in ('one','two'):
            bundle=self.home/'Applications'/(pid+'.app')
            (bundle/'Contents').mkdir(parents=True)
            (self.root/'profiles'/pid).mkdir(parents=True)
            (bundle/'Contents/Info.plist').write_bytes(plistlib.dumps(dict(CFBundleShortVersionString='19.9.9', CFBundleIdentifier=pid)))
            self.profiles.append(dict(id=pid,name=pid,kind='claude',bundleID=pid,bundle=str(bundle),sourceVersion='19.9.9'))
        store.save(self.profiles)
        (manager.SOURCE/'Contents').mkdir(parents=True)
        (manager.SOURCE/'Contents/Info.plist').write_bytes(plistlib.dumps(dict(CFBundleShortVersionString='19.10.0')))

    def test_pending_then_install_offline_and_only_selected(self):
        self.running.return_value=['one']
        self.assertEqual(manager.dispatch(['auto-update','one'])['state'],'pending')
        self.create.assert_not_called()
        self.running.return_value=[]
        self.latest.side_effect=OSError()
        self.assertEqual(manager.dispatch(['auto-update','one'])['state'],'installed')
        self.create.assert_called_once_with('one','claude',repair_id='one',release=(manager.SOURCE,'19.10.0',True))
        self.assertFalse(u.status(self.profiles[1]))
        self.assertEqual(self.running.call_args.args[0],[self.profiles[0]])

    def test_independent_settings_and_manual_check(self):
        with patch.object(u,'schedule'):
            manager.dispatch(['auto-setting','one','false'])
        self.assertFalse(store.load()[0]['autoUpdate'])
        self.assertTrue(store.load()[1].get('autoUpdate',True))
        self.assertEqual(manager.dispatch(['auto-update','one'])['state'],'disabled')
        self.latest.assert_not_called()
        manager.dispatch(['update','one'])
        self.create.assert_called_once()

    def test_no_downgrade_and_throttle(self):
        manager.SOURCE = self.home/'missing.app'
        self.latest.return_value=('19.2.0','URL')
        for i in range(2):
            self.assertEqual(manager.dispatch(['auto-update','one'])['state'],'current')
        self.latest.assert_called_once()
        self.create.assert_not_called()

    def test_unsigned_release_and_network_failure_leave_app_intact(self):
        self.verify.side_effect=ValueError('wrong signer')
        with self.assertRaises(ValueError): manager.dispatch(['update','one'])
        manager.SOURCE = self.home/'missing.app'
        self.latest.side_effect=OSError()
        with self.assertRaises(OSError): manager.dispatch(['update','one'])
        self.assertEqual(u.status(self.profiles[0])['state'],'failed')
        self.create.assert_not_called()

    def test_local_upgrade_bypasses_throttle_offline(self):
        original = manager.SOURCE
        manager.SOURCE = self.home/'missing.app'
        self.latest.return_value = ('19.9.9','URL')
        self.assertEqual(manager.dispatch(['auto-update','one'])['state'],'current')
        self.latest.side_effect = OSError()
        manager.SOURCE = original
        self.assertEqual(manager.dispatch(['auto-update','one'])['state'],'installed')
        self.verify.assert_called_once_with(original,'19.10.0')

    def test_retry_after_conflict_without_network(self):
        self.create.side_effect = BlockingIOError()
        self.assertEqual(manager.dispatch(['auto-update','one'])['state'],'pending')
        self.latest.side_effect = OSError()
        self.create.side_effect = None
        self.assertEqual(manager.dispatch(['auto-update','one'])['state'],'installed')
        self.latest.assert_called_once()

    def test_confirmed_install_uses_staged_version_or_recognizes_completed_install(self):
        self.running.return_value=['one']
        manager.dispatch(['auto-update','one'])
        self.latest.side_effect=OSError()
        self.running.return_value=[]
        with self.assertRaises(BackendError):
            manager.dispatch(['install-pending','one','19.11.0'])
        self.create.assert_not_called()
        self.assertEqual(manager.dispatch(['install-pending','one','19.10.0'])['state'],'installed')
        self.assertEqual(manager.dispatch(['install-pending','one','19.9.9'])['state'],'installed')
        self.create.assert_called_once()
        self.latest.assert_called_once()

    def test_schedule_points_only_to_profile(self):
        with patch.object(subprocess,'run',return_value=subprocess.CompletedProcess([],0)):
            for item in self.profiles: u.schedule(item)
            files=list((self.home/'Library/LaunchAgents').glob('*.plist'))
            self.assertCountEqual([plistlib.loads(f.read_bytes())['ProgramArguments'][-1] for f in files], ['one','two'])
            u.schedule(dict(self.profiles[0], autoUpdate=False))
            self.assertEqual(len(list(files[0].parent.glob('*.plist'))),1)

    def test_running_target_lease_blocks_replacement(self):
        with (self.root/'profiles/one/transfer.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            self.create.side_effect=BlockingIOError()
            self.assertEqual(manager.dispatch(['update','one'])['state'],'pending')


class FeedTests(unittest.TestCase):
    def test_reject_unknown_host_and_path(self):
        for url in ('http://downloads.claude.ai/file','https://example.org/Claude-dead.zip',u.BASE+'1.0.0/../bad'):
            feed={'currentRelease':'1.0.0','releases':[dict(version='1.0.0', updateTo=dict(version='1.0.0',url=url))]}
            with patch.object(u,'fetch',return_value=json.dumps(feed)):
                with self.assertRaises(ValueError): u.latest()
