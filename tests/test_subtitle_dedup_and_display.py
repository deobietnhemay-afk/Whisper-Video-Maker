import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import process_subtitle  # noqa: E402
import subtitle_pipeline as pipeline  # noqa: E402


class OverlappingDuplicateCueTests(unittest.TestCase):
    def test_same_text_in_same_time_window_is_removed(self):
        cues = [
            {"start": 10.00, "end": 12.00, "text": "Anh vẫn yêu em."},
            {"start": 10.08, "end": 12.06, "text": "Anh vẫn yêu em"},
        ]
        kept, removed = pipeline.deduplicate_overlapping_cues(cues)
        self.assertEqual(len(kept), 1)
        self.assertEqual(removed, 1)
        self.assertAlmostEqual(kept[0]["start"], 10.00)
        self.assertAlmostEqual(kept[0]["end"], 12.06)

    def test_repeated_lyric_at_later_time_is_preserved(self):
        cues = [
            {"start": 10.00, "end": 12.00, "text": "Anh vẫn yêu em."},
            {"start": 14.00, "end": 16.00, "text": "Anh vẫn yêu em."},
            {"start": 18.00, "end": 20.00, "text": "Anh vẫn yêu em."},
        ]
        kept, removed = pipeline.deduplicate_overlapping_cues(cues)
        self.assertEqual(len(kept), 3)
        self.assertEqual(removed, 0)

    def test_same_text_with_non_overlapping_times_is_preserved(self):
        cues = [
            {"start": 10.00, "end": 11.00, "text": "Em đã về"},
            {"start": 11.10, "end": 12.10, "text": "Em đã về"},
        ]
        kept, removed = pipeline.deduplicate_overlapping_cues(cues)
        self.assertEqual(len(kept), 2)
        self.assertEqual(removed, 0)

    def test_different_text_is_never_removed_even_when_timestamps_overlap(self):
        cues = [
            {"start": 10.00, "end": 12.00, "text": "Anh vẫn yêu em"},
            {"start": 10.05, "end": 12.05, "text": "Em vẫn yêu anh"},
        ]
        kept, removed = pipeline.deduplicate_overlapping_cues(cues)
        self.assertEqual(len(kept), 2)
        self.assertEqual(removed, 0)


class SingleLineSubtitleDisplayTests(unittest.TestCase):
    def test_vtt_multiline_text_is_collapsed_to_one_line(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "input.vtt"
            source.write_text(
                "WEBVTT\n\n"
                "00:00:01.000 --> 00:00:03.000\n"
                "Anh vẫn yêu\n"
                "em\\N dù ngày mai\n",
                encoding="utf-8",
            )
            cues = process_subtitle.read_cues(source)
            self.assertEqual(len(cues), 1)
            self.assertEqual(cues[0][2], "Anh vẫn yêu em dù ngày mai")

    def test_ass_disables_wrapping_and_uses_bold_fit_base_font(self):
        ass_text = process_subtitle.build_ass([
            (1.0, 3.0, "Anh vẫn yêu em")
        ])
        self.assertIn("WrapStyle: 2", ass_text)
        style = next(line for line in ass_text.splitlines() if line.startswith("Style: Default"))
        # AutoFit intentionally uses 48px base size (not the old 52px)
        # and 100% horizontal scale; Bold=-1 keeps the text visually strong.
        self.assertIn(",48,", style)
        self.assertIn(",-1,0,0,0,100,100,", style)
        self.assertIn(",120,120,", style)

    def test_subtitle_filter_removes_timestamp_duplicate_but_keeps_later_repeat(self):
        import subprocess
        import tempfile

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "input.vtt"
            target = root / "output.vtt"
            source.write_text(
                "WEBVTT\n\n"
                "00:00:10.000 --> 00:00:12.000\nAnh vẫn yêu em.\n\n"
                "00:00:10.080 --> 00:00:12.060\nAnh vẫn yêu em\n\n"
                "00:00:15.000 --> 00:00:17.000\nAnh vẫn yêu em.\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, str(ROOT / "subtitle_filter.py"), str(source), str(target)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            filtered = pipeline.parse_vtt(target)
            self.assertEqual(len(filtered), 2)
            self.assertIn("Số đoạn trùng nội dung và thời gian bị bỏ: 1", result.stdout)

    def test_ass_dialogue_contains_no_hard_line_break(self):
        ass_text = process_subtitle.build_ass([
            (1.0, 3.0, "Một câu\\N và câu tiếp theo\ntrên dòng khác")
        ])
        dialogue = next(line for line in ass_text.splitlines() if line.startswith("Dialogue:"))
        displayed_text = dialogue.split(",", 9)[-1]
        self.assertNotIn("\\N", displayed_text)
        self.assertNotIn("\n", displayed_text)
        self.assertEqual(displayed_text, "Một câu và câu tiếp theo trên dòng khác")


if __name__ == "__main__":
    unittest.main(verbosity=2)
