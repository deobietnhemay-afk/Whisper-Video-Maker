import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import subtitle_pipeline as pipeline  # noqa: E402


class AlignmentAudioContextTests(unittest.TestCase):
    def test_context_window_adds_seconds_before_and_after(self):
        self.assertEqual(
            pipeline.build_audio_context_window(10.0, 12.0, 30.0, 1.5),
            (8.5, 13.5),
        )

    def test_context_window_clamps_to_audio_boundaries(self):
        self.assertEqual(
            pipeline.build_audio_context_window(0.5, 2.0, 2.5, 3.0),
            (0.0, 2.5),
        )

    def test_retry_context_is_wider_than_first_attempt(self):
        first = pipeline.build_audio_context_window(10.0, 12.0, 30.0, 1.5)
        retry = pipeline.build_audio_context_window(10.0, 12.0, 30.0, 3.0)
        self.assertLess(retry[0], first[0])
        self.assertGreater(retry[1], first[1])

    def test_alignment_inside_context_and_near_source_cues_is_accepted(self):
        cues = [
            {"start": 10.0, "end": 11.0, "text": "Em hãy"},
            {"start": 11.05, "end": 12.0, "text": "ở lại"},
        ]
        group = {"member_indices": [0, 1]}
        mapped = {0: (9.7, 10.8), 1: (10.9, 12.2)}
        self.assertTrue(
            pipeline.validate_group_alignment(
                mapped, group, cues, 8.5, 13.5, max_cue_drift=1.75
            )
        )

    def test_alignment_that_drifts_to_a_far_repeated_phrase_is_rejected(self):
        cues = [{"start": 10.0, "end": 11.0, "text": "Em hãy ở lại"}]
        group = {"member_indices": [0]}
        mapped = {0: (8.0, 8.8)}
        # The audio window includes this area, but it is too far from the
        # original cue anchor and could be another occurrence of the lyric.
        self.assertFalse(
            pipeline.validate_group_alignment(
                mapped, group, cues, 7.0, 14.0, max_cue_drift=1.75
            )
        )

    def test_alignment_outside_audio_context_is_rejected(self):
        cues = [{"start": 10.0, "end": 11.0, "text": "Em hãy ở lại"}]
        group = {"member_indices": [0]}
        mapped = {0: (13.6, 14.0)}
        self.assertFalse(
            pipeline.validate_group_alignment(
                mapped, group, cues, 8.5, 13.5, max_cue_drift=3.25
            )
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
