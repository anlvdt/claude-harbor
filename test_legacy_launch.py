"""Regression: installing health checks must not strand pre-metadata profiles."""
import plistlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import profile_health


class LegacyLaunchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.app, self.source = root/'Clone.app', root/'Source.app'
        mac = self.app/'Contents/MacOS'
        mac.mkdir(parents=True)
        (self.source/'Contents').mkdir(parents=True)
        for name in ('Claude', 'Claude.bin'):
            (mac/name).write_bytes(b'fixture')
        self.info = {'CFBundleName':'Claude', 'CFBundleExecutable':'Claude',
                     'CFBundleIdentifier':'test.profile', 'CFBundleShortVersionString':'2'}
        self.write_info()
        (self.source/'Contents/Info.plist').write_bytes(plistlib.dumps({'CFBundleShortVersionString':'2'}))
        self.profile = {'id':'legacy', 'bundle':str(self.app), 'bundleID':'test.profile'}

    def write_info(self):
        (self.app/'Contents/Info.plist').write_bytes(plistlib.dumps(self.info))

    def inspect(self, signed=True):
        # OS codesign is the external dependency; fixtures exercise real health logic.
        with patch.object(profile_health.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0 if signed else 1)):
            return profile_health.inspect_profile(self.profile, source=self.source)

    def test_valid_legacy_clone_can_launch_before_metadata_repair(self):
        issues = self.inspect()
        self.assertFalse(any(i['blocking'] for i in issues), issues)
        self.assertTrue(any(i['code']=='legacy_metadata_missing' for i in issues))

    def test_invalid_legacy_signature_still_blocks_launch(self):
        issues = self.inspect(signed=False)
        self.assertTrue(any(i['code']=='invalid_signature' and i['blocking'] for i in issues), issues)

    def test_unknown_legacy_version_still_requires_repair(self):
        self.info['CFBundleShortVersionString']='1'; self.write_info()
        self.assertTrue(any(i['blocking'] for i in self.inspect()))

    def test_renamed_internal_bundle_name_blocks_missing_helper_crash(self):
        self.profile['sourceVersion']='2'
        self.info['CFBundleName']='Claude Sample'; self.write_info()
        self.assertTrue(any(i['code']=='clone_layout_changed' and i['blocking'] for i in self.inspect()))

class LaunchDiagnosticsTests(unittest.TestCase):
    def test_preflight_failure_is_saved_in_profile_startup_log(self):
        import json
        import os
        with tempfile.TemporaryDirectory() as temp:
            home=Path(temp); root=home/'Library/Application Support/ClaudeThreeDesktop'
            profile=root/'profiles/ptest'; profile.mkdir(parents=True)
            app=home/'Missing.app'
            (root/'profiles.json').write_text(json.dumps({'version':1,'profiles':[
                {'id':'ptest','bundle':str(app),'bundleID':'test.profile','kind':'claude'}]}))
            result=subprocess.run([sys.executable, str(Path(__file__).with_name('desktop_launcher.py')), 'ptest', str(app)],
                                  env={**os.environ,'HOME':temp},capture_output=True,text=True,timeout=10)
            self.assertNotEqual(result.returncode,0)
            log=profile/'startup.log'
            self.assertTrue(log.exists(), 'Preflight failure was lost before logging started')
            self.assertIn('Missing.app',log.read_text())
