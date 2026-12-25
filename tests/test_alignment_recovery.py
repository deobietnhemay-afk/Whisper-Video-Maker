import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import subtitle_pipeline as pipeline  # noqa: E402


class AlignmentRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.cues = [
            {"start": 10.0, "end": 11.0, "text": "Anh vẫn yêu em"},
            {"start": 11.1, "end": 12.0, "text": "Anh vẫn yêu em"},
            {"start": 12.1, "end": 13.0, "text": "Dù ngày mai xa cách"},
            {"start": 13.1, "end": 14.0, "text": "Em vẫn trong tim"},
        ]
        self.group = {
            "start": 10.0,
            "end": 14.0,
            "text": "Anh vẫn yêu em Anh vẫn yêu em Dù ngày mai xa cách Em vẫn trong tim",
            "member_indices": [0, 1, 2, 3],
            "_cue_texts": [cue["text"] for cue in self.cues],
        }

    def test_failed_large_group_is_split_and_recovered(self):
        calls = []

        def fake_attempt(group, pad_seconds):
            indexes = tuple(group["member_indices"])
            calls.append((indexes, pad_seconds))
            if len(indexes) > 1:
                return None
            index = indexes[0]
            cue = self.cues[index]
            return {index: (cue["start"] + 0.1, cue["end"] - 0.1)}

        mapped, failed, stats = pipeline.align_group_with_recovery(
            self.group, self.cues, fake_attempt
        )

        self.assertEqual(set(mapped), {0, 1, 2, 3})
        self.assertEqual(failed, [])
        self.assertEqual(stats["split_attempts"], 3)
        self.assertEqual(stats["split_rescued_cues"], 4)
        self.assertIn(((0, 1, 2, 3), 1.5), calls)
        self.assertIn(((0, 1, 2, 3), 3.0), calls)
        self.assertIn(((0,), 1.5), calls)
        self.assertIn(((3,), 1.5), calls)

    def test_only_irrecoverable_single_cue_keeps_original_timestamp(self):
        def fake_attempt(group, pad_seconds):
            indexes = tuple(group["member_indices"])
            if len(indexes) > 1 or indexes == (1,):
                return None
            index = indexes[0]
            cue = self.cues[index]
            return {index: (cue["start"] + 0.1, cue["end"] - 0.1)}

        mapped, failed, stats = pipeline.align_group_with_recovery(
            self.group, self.cues, fake_attempt
        )

        self.assertEqual(set(mapped), {0, 2, 3})
        self.assertEqual(failed, [1])
        self.assertGreater(stats["split_attempts"], 0)

    def test_repeated_lyrics_at_separate_times_are_not_removed_or_merged(self):
        original = [cue.copy() for cue in self.cues]

        def fake_attempt(group, pad_seconds):
            indexes = tuple(group["member_indices"])
            if len(indexes) > 1:
                return None
            index = indexes[0]
            cue = self.cues[index]
            return {index: (cue["start"] + 0.05, cue["end"] - 0.05)}

        mapped, failed, _ = pipeline.align_group_with_recovery(
            self.group, self.cues, fake_attempt
        )

        self.assertFalse(failed)
        self.assertEqual(self.cues, original)
        self.assertEqual(self.cues[0]["text"], self.cues[1]["text"])
        self.assertNotEqual(mapped[0][0], mapped[1][0])

    def test_subgroup_builder_preserves_source_cue_order_and_text(self):
        halves = pipeline.split_alignment_group(self.group, self.cues)
        self.assertEqual([part["member_indices"] for part in halves], [[0, 1], [2, 3]])
        self.assertEqual(halves[0]["text"], "anh vẫn yêu em anh vẫn yêu em")
        self.assertEqual(halves[1]["text"], "dù ngày mai xa cách em vẫn trong tim")

    def test_backtrack_filter_hides_only_recoverable_alignment_warning(self):
        import logging

        warning_filter = pipeline._SuppressRecoverableBacktrackWarning()
        backtrack = logging.LogRecord(
            "whisperx.alignment", logging.WARNING, __file__, 1,
            'Failed to align segment ("lyrics"): backtrack failed, resorting to original',
            (), None,
        )
        unrelated = logging.LogRecord(
            "whisperx.alignment", logging.WARNING, __file__, 1,
            "Audio sample rate is unusual", (), None,
        )
        self.assertFalse(warning_filter.filter(backtrack))
        self.assertTrue(warning_filter.filter(unrelated))


if __name__ == "__main__":
    unittest.main(verbosity=2)
