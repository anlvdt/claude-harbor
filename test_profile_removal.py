import fcntl
import json
import plistlib
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import manager
import profile_store as store
import profile_removal as removal
from backend_protocol import BackendError


class RemovalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home/'data'
        for obj, key, value in [(Path,'home',classmethod(lambda cls:self.home)),
                                (store,'ROOT', self.root), (manager,'ROOT',self.root),
                                (store,'REGISTRY',self.root/'profiles.json')]:
            mock = patch.object(obj,key,value)
            mock.start()
            self.addCleanup(mock.stop)
        for obj, key in [(manager,'running'),(manager.profile_updates,'schedule')]:
            mock = patch.object(obj,key,return_value=[])
            setattr(self,key,mock.start())
            self.addCleanup(mock.stop)
        self.app = self.home/'Applications/Claude Work.app'
        self.base = self.root/'profiles/work'
        self.base.mkdir(parents=True)
        (self.base/'login').write_bytes(b'example')
        self.other = self.root/'profiles/other'
        self.other.mkdir()
        (self.base/'link').symlink_to(self.other)
        self.p = dict(id='work', name='Claude Work',bundle=str(self.app),kind='claude',bundleID='local.anle.claude.desktop.work')
        store.save([self.p,dict(self.p,id='other',name='Claude Other',bundle=str(self.app.parent/'Claude Other.app'),bundleID='local.anle.claude.desktop.other')])
        binary = self.app/'Contents/MacOS/Claude.bin'
        binary.parent.mkdir(parents=True)
        binary.touch()
        (self.app/'Contents/Info.plist').write_bytes(plistlib.dumps(dict(CFBundleIdentifier=self.p['bundleID'],CFBundleExecutable='Claude')))
        self.backup = self.app.with_name(self.app.name+'.harbor-backup-'+'a'*32)
        shutil.copytree(self.app,self.backup)
        self.key = removal.prepare('work')['key']

    def remove(self,mode='purge',name='Claude Work'):
        return manager.dispatch(['remove-profile','work',mode,self.key,name])

    def test_keep_then_delete(self):
        cache = self.home/'Library/Caches'/self.p['bundleID']
        cache.mkdir(parents=True)
        self.remove('keep')
        self.assertTrue(store.load()[0]['uninstalled'])
        self.assertEqual((self.base/'login').read_bytes(),b'example')
        self.assertFalse(self.app.exists() or self.backup.exists())
        self.assertFalse(self.schedule.call_args.args[0]['autoUpdate'])
        self.assertTrue(cache.exists())
        self.key = removal.prepare('work')['key']
        self.remove()
        self.assertTrue(self.other.exists())
        self.assertFalse(self.base.exists() or cache.exists())
        self.assertEqual([p['id'] for p in store.load()],['other'])
        self.assertNotIn('Claude Work',(self.root/'profiles.previous.json').read_text())

    def test_wrong_name_running_busy_stale(self):
        with self.assertRaises(BackendError): self.remove(name='Claude Other')
        self.running.return_value=['work']
        with self.assertRaises(BackendError): self.remove()
        self.running.return_value=[]
        with (self.base/'transfer.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError): self.remove()
        shutil.rmtree(self.backup)
        with self.assertRaises(BackendError): self.remove()
        self.assertTrue(self.app.exists() and self.base.exists())
        self.schedule.assert_not_called()

    def test_symlink_and_wrong_identity(self):
        shutil.rmtree(self.app)
        self.app.symlink_to(self.backup)
        with self.assertRaises(ValueError): self.remove()
        self.app.unlink()
        self.backup.rename(self.app)
        (self.app/'Contents/Info.plist').write_bytes(plistlib.dumps(dict(CFBundleIdentifier='original')))
        with self.assertRaises(BackendError): removal.prepare('work')
        self.assertTrue(self.base.exists())

    def test_interruption(self):
        with patch.object(removal,'erase',side_effect=OSError()):
            with self.assertRaises(BackendError): self.remove('keep')
        self.assertEqual(store.load()[0]['removalPending'],'keep')
        self.key=removal.prepare('work')['key']
        self.remove('keep')
        self.assertTrue(store.load()[0]['uninstalled'])
        self.assertFalse((self.root/'uninstall-work').exists())

    def test_purge(self):
        index=self.root/'history-index.json'
        index.write_text(json.dumps(dict(paths={str(self.base/'a'):1,str(self.other/'b'):2})))
        self.remove()
        self.assertFalse(self.base.exists() or self.app.exists() or self.backup.exists())
        self.assertTrue(self.other.exists())
        self.assertEqual(json.loads(index.read_text())['paths'],{str(self.other/'b'):2})
