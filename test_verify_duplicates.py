"""Fresh verification of duplicate transcripts in disposable profile fixtures."""
import json
import unittest

import test_desktop_sync as fixture
import verify_coverage

sync = fixture.sync


class VerifyDuplicateTests(unittest.TestCase):
    setUp = fixture.SyncTests.setUp
    tearDown = fixture.SyncTests.tearDown
    turn = fixture.SyncTests.turn
    write = fixture.SyncTests.write
    member = fixture.SyncTests.member

    def duplicate_companions(self):
        companion = self.file.with_suffix('') / 'subagents' / 'agent.jsonl'
        companion.parent.mkdir(parents=True)
        companion.write_bytes(b'original')
        sync.sync_all()
        member = self.member('pro1')
        transcript = member['files'][member['record']['cliSessionId']][0]
        for name in ('duplicate-one', 'duplicate-two'):
            duplicate = transcript.parent.parent / name / transcript.name
            duplicate.parent.mkdir()
            duplicate.write_bytes(transcript.read_bytes())
            auxiliary = duplicate.with_suffix('') / 'subagents' / 'agent.jsonl'
            auxiliary.parent.mkdir(parents=True)
            auxiliary.write_bytes(b'original')
        # Use discovery order so the regressions exercise candidates after [0]
        # regardless of filesystem directory ordering.
        candidates = list((sync.code('pro1') / 'projects').glob('*/' + transcript.name))
        self.assertEqual(len(candidates), 3)
        return [p.with_suffix('') / 'subagents' / 'agent.jsonl' for p in candidates]

    def test_healthy_duplicate_companions_pass(self):
        self.duplicate_companions()
        result = verify_coverage.verify(sync)
        for key, value in result.items():
            if key not in ('profiles', 'sessionGroups'):
                self.assertFalse(value, key)

    def test_corrupt_companion_is_reported_for_every_duplicate(self):
        companions = self.duplicate_companions()
        for index, companion in enumerate(companions):
            with self.subTest(candidate=index):
                companion.write_bytes(b'damaged')
                try:
                    result = verify_coverage.verify(sync)
                    self.assertEqual(result['auxiliaryMismatches'], [str(companion)])
                    self.assertEqual(result['missingTranscripts'], [])
                finally:
                    companion.write_bytes(b'original')

    def test_missing_companions_are_all_reported(self):
        companions = self.duplicate_companions()
        for companion in companions[1:]:
            companion.unlink()
        result = verify_coverage.verify(sync)
        self.assertCountEqual(result['auxiliaryMismatches'], list(map(str, companions[1:])))
        self.assertEqual(result['missingTranscripts'], [])

    def test_existing_group_with_every_transcript_emptied_is_rejected(self):
        sync.sync_all()
        records = sync.records()
        for profile, _, record in records:
            ids = [*record.get('priorCliSessionIds', []), record['cliSessionId']]
            for sid in ids:
                for transcript in (sync.code(profile) / 'projects').glob('*/' + sid + '.jsonl'):
                    transcript.write_bytes(b'')
        result = verify_coverage.verify(sync)
        self.assertEqual(len(result['missingTranscripts']), len(records))
        for _, path, _ in records:
            self.assertTrue(any(str(path) in error for error in result['missingTranscripts']))
        self.assertEqual(result['sessionGroups'], 0)
        self.assertEqual(result['incompleteGroups'], 1)

    def test_nonempty_prior_with_empty_main_is_accepted(self):
        prior = self.file.with_name('3a392e5a-62f9-42bf-9564-1424de07b9a8.jsonl')
        prior.write_bytes(self.file.read_bytes())
        self.file.write_bytes(b'')
        self.d['priorCliSessionIds'] = [prior.stem]
        self.record.write_text(json.dumps(self.d))
        sync.sync_all()
        result = verify_coverage.verify(sync)
        self.assertEqual(result['sessionGroups'], 1)
        for key, value in result.items():
            if key not in ('profiles', 'sessionGroups'):
                self.assertFalse(value, key)


if __name__ == '__main__':
    unittest.main()
