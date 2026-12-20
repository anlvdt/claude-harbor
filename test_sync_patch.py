"""Regression tests for empty histories and repeated explicit imports."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch
import test_desktop_sync as fixture
import verify_coverage

sync = fixture.sync

class PatchTests(unittest.TestCase):
    setUp = fixture.SyncTests.setUp
    tearDown = fixture.SyncTests.tearDown
    turn = fixture.SyncTests.turn
    write = fixture.SyncTests.write
    member = fixture.SyncTests.member

    def test_empty_managed_transcript_is_audited_without_fanout(self):
        self.file.write_bytes(b'')
        original = self.record.read_bytes()
        result = sync.sync_all()
        self.assertGreater(result['warnings'], 0)
        self.assertEqual(result['sessions'], 0)
        self.assertEqual(len(sync.records()), 1)
        self.assertEqual(self.record.read_bytes(), original)
        self.assertTrue(verify_coverage.verify(sync)['missingTranscripts'])

    def test_empty_main_with_nonempty_prior_chain_remains_valid(self):
        prior = self.file.with_name('3a392e5a-62f9-42bf-9564-1424de07b9a8.jsonl')
        prior.write_bytes(self.file.read_bytes())
        self.file.write_bytes(b'')
        self.d['priorCliSessionIds'] = [prior.stem]
        self.record.write_text(json.dumps(self.d))
        self.assertEqual(sync.sync_all()['sessions'], 1)
        self.assertEqual(len(sync.records()), 3)

    def import_to(self, external, *targets):
        sync.NAMES = {p:p for p in targets}
        sync.HISTORY_ROOTS = [external]
        sync.EXTERNAL_TARGETS = {str(external):list(targets)}
        return sync.sync_all()

    def test_explicit_import_adds_target_without_revoking_old_or_widening(self):
        names = dict(sync.NAMES)
        with patch.object(sync, 'NAMES', dict(names)), patch.object(sync, 'PREFLIGHT_NAMES', names):
            external = sync.ROOT/'external'
            source = external/'projects/-test'/self.file.name
            source.parent.mkdir(parents=True)
            self.file.rename(source)
            self.record.unlink()
            self.import_to(external, 'magpie')
            first = next(iter((sync.gui('magpie')/'claude-code-sessions').rglob('local_*.json')))
            self.import_to(external, 'pro1')
            state = json.loads((sync.ROOT/'sync-state.json').read_text())
            self.assertEqual(list(state['targets'].values()), [['magpie','pro1']])
            self.assertEqual(json.loads(first.read_text())['threeAppSync']['allowedTargets'], ['magpie','pro1'])
            self.assertEqual(self.import_to(external, 'pro1')['filesChanged'], 0)
            sync.NAMES = names
            sync.HISTORY_ROOTS = []
            sync.EXTERNAL_TARGETS = {}
            sync.sync_all()
            self.assertEqual({p for p,_,_ in sync.records()}, {'magpie','pro1'})
            self.assertEqual(sync.sync_all()['filesChanged'], 0)
            self.assertFalse(verify_coverage.verify(sync)['incompleteGroups'])

    def test_import_addition_preserves_narrower_record_permissions(self):
        names = dict(sync.NAMES)
        with patch.object(sync, 'NAMES', dict(names)), patch.object(sync, 'PREFLIGHT_NAMES', names):
            external = sync.ROOT/'external'; source = external/'projects/-test'/self.file.name
            source.parent.mkdir(parents=True); self.file.rename(source); self.record.unlink()
            self.import_to(external, 'magpie', 'pro1')
            record = next((sync.gui('magpie')/'claude-code-sessions').rglob('local_*.json'))
            data = json.loads(record.read_text())
            data['threeAppSync']['allowedTargets'] = ['magpie']
            record.write_text(json.dumps(data))
            self.import_to(external, 'pro2')
            state = json.loads((sync.ROOT/'sync-state.json').read_text())
            self.assertEqual(list(state['targets'].values()), [['magpie', 'pro2']])

    def test_import_does_not_restrict_an_existing_unrestricted_group(self):
        names = dict(sync.NAMES)
        with patch.object(sync, 'NAMES', dict(names)), patch.object(sync, 'PREFLIGHT_NAMES', names):
            sync.sync_all()
            external = sync.ROOT/'external'; source = external/'projects/-test'/self.file.name
            source.parent.mkdir(parents=True); source.write_bytes(self.file.read_bytes())
            self.import_to(external, 'magpie')
            self.assertEqual(json.loads((sync.ROOT/'sync-state.json').read_text())['targets'], {})
            sync.NAMES = names; sync.HISTORY_ROOTS = []; sync.EXTERNAL_TARGETS = {}
            sync.sync_all()
            self.assertEqual({p for p,_,_ in sync.records()}, set(names))
            self.assertFalse(verify_coverage.verify(sync)['incompleteGroups'])

    def test_import_permission_expansion_never_writes_a_blocked_profile(self):
        names = dict(sync.NAMES)
        with patch.object(sync, 'NAMES', dict(names)), patch.object(sync, 'PREFLIGHT_NAMES', names):
            external = sync.ROOT/'external'; source = external/'projects/-test'/self.file.name
            source.parent.mkdir(parents=True); self.file.rename(source); self.record.unlink()
            self.import_to(external, 'magpie')
            record = next((sync.gui('magpie')/'claude-code-sessions').rglob('local_*.json'))
            before = record.read_bytes()
            bad = record.with_name('local_57da8988-0656-4b40-b933-cc2360272e55.json')
            bad.write_text('{')
            for targets in (('magpie', 'pro1'), ('pro1',)):
                with self.subTest(targets=targets), self.assertRaisesRegex(ValueError, 'blocked profile'):
                    self.import_to(external, *targets)
            self.assertEqual(record.read_bytes(), before)
            self.assertEqual(bad.read_text(), '{')
            self.assertFalse(list((sync.gui('pro1')/'claude-code-sessions').rglob('local_*.json')))

    def test_import_permissions_respect_blocking_discovered_by_tombstones(self):
        names = dict(sync.NAMES)
        with patch.object(sync, 'NAMES', dict(names)), patch.object(sync, 'PREFLIGHT_NAMES', names):
            external = sync.ROOT/'external'; source = external/'projects/-test'/self.file.name
            source.parent.mkdir(parents=True); self.file.rename(source); self.record.unlink()
            self.import_to(external, 'magpie')
            record = next((sync.gui('magpie')/'claude-code-sessions').rglob('local_*.json'))
            before = record.read_bytes()
            record.with_name('deleted_57da8988-0656-4b40-b933-cc2360272e55').touch()
            with self.assertRaisesRegex(ValueError, 'blocked profile'):
                self.import_to(external, 'magpie', 'pro1')
            self.assertEqual(record.read_bytes(), before)
            self.assertFalse(list((sync.gui('pro1')/'claude-code-sessions').rglob('local_*.json')))

    def test_failed_expansion_rolls_back_old_permissions_and_new_history(self):
        names = dict(sync.NAMES)
        with patch.object(sync, 'NAMES', dict(names)), patch.object(sync, 'PREFLIGHT_NAMES', names):
            external = sync.ROOT/'external'; source = external/'projects/-test'/self.file.name
            source.parent.mkdir(parents=True); self.file.rename(source); self.record.unlink()
            self.import_to(external, 'magpie')
            record = next((sync.gui('magpie')/'claude-code-sessions').rglob('local_*.json'))
            before = record.read_bytes()
            state = (sync.ROOT/'sync-state.json').read_bytes()
            with patch.object(sync, 'BINDING_VALIDATOR', side_effect=[None, ValueError('identity changed')]):
                with self.assertRaisesRegex(ValueError, 'identity changed'):
                    self.import_to(external, 'pro1')
            self.assertEqual(record.read_bytes(), before)
            self.assertEqual((sync.ROOT/'sync-state.json').read_bytes(), state)
            self.assertFalse(list((sync.gui('pro1')/'claude-code-sessions').rglob('local_*.json')))

    def test_import_expansion_preserves_tombstones(self):
        names = dict(sync.NAMES)
        with patch.object(sync,'NAMES',dict(names)), patch.object(sync,'PREFLIGHT_NAMES',names):
            external=sync.ROOT/'external'; source=external/'projects/-test'/self.file.name
            source.parent.mkdir(parents=True); self.file.rename(source); self.record.unlink()
            self.import_to(external,'magpie','pro1')
            record=next((sync.gui('pro1')/'claude-code-sessions').rglob('local_*.json'))
            (record.parent/('deleted_'+record.stem.removeprefix('local_'))).touch()
            self.import_to(external,'pro1')
            sync.NAMES=names; sync.HISTORY_ROOTS=[]; sync.EXTERNAL_TARGETS={}
            sync.sync_all()
            self.assertEqual({p for p,_,_ in sync.records()}, {'magpie'})

if __name__ == '__main__': unittest.main()
