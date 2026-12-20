"""Installer regression tests use disposable bundles and never build a real app."""
import contextlib
import importlib.util
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='harbor-install-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / 'home'
        self.app = self.root / 'build/Claude Harbor.app'
        self.app.mkdir(parents=True)
        (self.app / 'payload').write_bytes(b'new bundle')
        self.destination = self.home / 'Applications/Claude Harbor.app'
        self.backup = self.destination.with_name('Claude Harbor.previous.app')

    def load_installer(self):
        spec = importlib.util.spec_from_file_location('installer_under_test',
                                                     Path(__file__).with_name('install.py'))
        module = importlib.util.module_from_spec(spec)
        with patch('build.build', return_value=self.app) as build_mock, \
                patch.object(Path, 'home', return_value=self.home), \
                contextlib.redirect_stdout(io.StringIO()):
            spec.loader.exec_module(module)
        build_mock.assert_not_called()
        return module

    def existing_install(self):
        self.destination.mkdir(parents=True)
        (self.destination / 'payload').write_bytes(b'working bundle')
        self.backup.mkdir()
        (self.backup / 'payload').write_bytes(b'older bundle')

    def snapshot(self):
        return {str(p.relative_to(self.home)): p.read_bytes()
                for p in self.home.rglob('*') if p.is_file()}

    def run_installer(self, module, verify=None):
        with patch.object(module, 'build', return_value=self.app), \
                patch.object(Path, 'home', return_value=self.home), \
                patch.object(module, 'verify_release', side_effect=verify), \
                contextlib.redirect_stdout(io.StringIO()):
            return module.main()

    def test_import_has_no_build_or_filesystem_side_effects(self):
        module = self.load_installer()
        self.assertFalse(self.home.exists())
        self.assertTrue(callable(module.main))

    def test_first_install_creates_applications_and_verifies_staged_bundle(self):
        module = self.load_installer()
        def verify(staged, **kwargs):
            self.assertNotEqual(staged, self.app)
            self.assertFalse(self.destination.exists())
            self.assertEqual((staged / 'payload').read_bytes(), b'new bundle')
        self.run_installer(module, verify)
        self.assertEqual(self.snapshot(), {'Applications/Claude Harbor.app/payload': b'new bundle'})

    def test_replacement_keeps_working_app_as_backup(self):
        module = self.load_installer()
        self.existing_install()
        before = self.snapshot()
        def verify(staged, **kwargs):
            self.assertEqual(self.snapshot(), dict(before, **{
                str((staged / 'payload').relative_to(self.home)): b'new bundle'}))
        self.run_installer(module, verify)
        self.assertEqual(self.snapshot(), {
            'Applications/Claude Harbor.app/payload': b'new bundle',
            'Applications/Claude Harbor.previous.app/payload': b'working bundle'})

    def test_failed_copy_and_retry_preserve_working_app_and_older_backup(self):
        module = self.load_installer()
        self.existing_install()
        before = self.snapshot()
        def interrupted_copy(src, dst, **kwargs):
            Path(dst).mkdir()
            (Path(dst) / 'partial').write_bytes(b'incomplete')
            raise OSError('interrupted copy')
        with patch.object(shutil, 'copytree', side_effect=interrupted_copy):
            for attempt in range(2):
                with self.subTest(attempt=attempt), self.assertRaisesRegex(OSError, 'interrupted copy'):
                    self.run_installer(module)
                self.assertEqual(self.snapshot(), before)
        self.run_installer(module)
        self.assertEqual((self.backup / 'payload').read_bytes(), b'working bundle')
        self.assertEqual((self.destination / 'payload').read_bytes(), b'new bundle')

    def test_verification_failure_preserves_existing_install(self):
        module = self.load_installer()
        self.existing_install()
        before = self.snapshot()
        def reject(*args, **kwargs):
            raise ValueError('invalid staged bundle')
        with self.assertRaisesRegex(ValueError, 'invalid staged bundle'):
            self.run_installer(module, reject)
        self.assertEqual(self.snapshot(), before)

    def test_swap_failures_restore_working_app_and_older_backup(self):
        module = self.load_installer()
        self.existing_install()
        before = self.snapshot()
        rename = Path.rename
        for failed_move in (1, 2, 3):
            calls = 0
            def fail_move(path, target):
                nonlocal calls
                calls += 1
                if calls == failed_move:
                    raise OSError('swap failed')
                return rename(path, target)
            with self.subTest(failed_move=failed_move), \
                    patch.object(Path, 'rename', fail_move), \
                    self.assertRaisesRegex(OSError, 'swap failed'):
                self.run_installer(module)
            self.assertEqual(self.snapshot(), before)

    def test_first_install_swap_failure_leaves_no_partial_app(self):
        module = self.load_installer()
        with patch.object(Path, 'rename', side_effect=OSError('swap failed')), \
                self.assertRaisesRegex(OSError, 'swap failed'):
            self.run_installer(module)
        self.assertEqual(self.snapshot(), {})

    def test_swap_failure_without_older_backup_restores_working_app(self):
        module = self.load_installer()
        self.existing_install()
        shutil.rmtree(self.backup)
        before = self.snapshot()
        rename = Path.rename
        def fail_publication(path, target):
            if Path(target) == self.destination and path != self.backup:
                raise OSError('publication failed')
            return rename(path, target)
        with patch.object(Path, 'rename', fail_publication), \
                self.assertRaisesRegex(OSError, 'publication failed'):
            self.run_installer(module)
        self.assertEqual(self.snapshot(), before)

    def test_rollback_failure_retains_both_recovery_bundles(self):
        module = self.load_installer()
        self.existing_install()
        rename = Path.rename
        def fail_publication_and_restore(path, target):
            if Path(target) == self.destination:
                raise OSError('destination unavailable')
            return rename(path, target)
        with patch.object(Path, 'rename', fail_publication_and_restore), \
                self.assertRaisesRegex(RuntimeError, 'recovery bundles retained'):
            self.run_installer(module)
        self.assertEqual((self.backup / 'payload').read_bytes(), b'working bundle')
        recovered = list(self.destination.parent.glob('.harbor-install-*/Claude Harbor.previous.app/payload'))
        self.assertEqual(len(recovered), 1)
        self.assertEqual(recovered[0].read_bytes(), b'older bundle')


if __name__ == '__main__':
    unittest.main()
