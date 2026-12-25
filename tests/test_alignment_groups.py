import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import subtitle_pipeline as pipeline  # noqa: E402


class AlignmentGroupTests(unittest.TestCase):
    def test_adjacent_cues_group_even_when_display_text_has_punctuation(self):
        cues = [
            {"start": 0.0, "end": 0.55, "text": "Một mình lặng im."},
            {"start": 0.62, "end": 1.25, "text": "Chuyện buồn chưa qua?"},
            {"start": 3.0, "end": 4.0, "text": "Dừng lại."},
        ]
        groups = pipeline.build_alignment_groups(cues)
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[0]["member_indices"], [0, 1])
        self.assertEqual(groups[0]["text"], "một mình lặng im chuyện buồn chưa qua")
        self.assertEqual(groups[1]["member_indices"], [2])

    def test_groups_split_when_time_or_text_limit_is_exceeded(self):
        cues = [
            {"start": 0.0, "end": 4.5, "text": "A" * 20},
            {"start": 4.6, "end": 9.2, "text": "B" * 20},
        ]
        groups = pipeline.build_alignment_groups(cues, max_duration=8.0)
        self.assertEqual(len(groups), 2)

    def test_word_timestamps_are_distributed_back_to_source_cues(self):
        cues = [
            {"start": 0.0, "end": 0.7, "text": "Em hãy"},
            {"start": 0.72, "end": 1.4, "text": "ở lại."},
        ]
        group = pipeline.build_alignment_groups(cues)[0]
        group["_cue_texts"] = [cue["text"] for cue in cues]
        words = [
            {"word": "em", "start": 0.10, "end": 0.25},
            {"word": "hãy", "start": 0.27, "end": 0.48},
            {"word": "ở", "start": 0.75, "end": 0.92},
            {"word": "lại", "start": 0.94, "end": 1.22},
        ]
        mapped = pipeline.distribute_group_word_times(group, words)
        self.assertEqual(mapped[0], (0.10, 0.48))
        self.assertEqual(mapped[1], (0.75, 1.22))

    def test_word_mapping_rejects_unexpected_word_sequence(self):
        cues = [{"start": 0.0, "end": 1.0, "text": "Em hãy ở lại"}]
        group = pipeline.build_alignment_groups(cues)[0]
        group["_cue_texts"] = [cues[0]["text"]]
        words = [
            {"word": "em", "start": 0.1, "end": 0.2},
            {"word": "hãy", "start": 0.2, "end": 0.3},
            {"word": "đi", "start": 0.4, "end": 0.5},
            {"word": "lại", "start": 0.5, "end": 0.6},
        ]
        self.assertIsNone(pipeline.distribute_group_word_times(group, words))


if __name__ == "__main__":
    unittest.main(verbosity=2)
