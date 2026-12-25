import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import merge_media  # noqa: E402


class MultiPairMergeTests(unittest.TestCase):
    def test_vtt_timestamps_are_offset_by_audio_duration(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            vtt1 = root / "1.vtt"
            vtt2 = root / "2.vtt"
            vtt1.write_text(
                "WEBVTT\n\n00:00:00.200 --> 00:00:00.800\nMột\n",
                encoding="utf-8",
            )
            vtt2.write_text(
                "WEBVTT\n\n00:00:00.500 --> 00:00:01.500\nHai\n",
                encoding="utf-8",
            )

            cues = merge_media.build_merged_cues(
                [root / "1.mp3", root / "2.mp3"],
                [vtt1, vtt2],
                [1.3, 2.2],
            )

            self.assertEqual(len(cues), 2)
            self.assertAlmostEqual(float(cues[0]["start"]), 0.2)
            self.assertAlmostEqual(float(cues[1]["start"]), 1.8)
            self.assertAlmostEqual(float(cues[1]["end"]), 2.8)

    def test_mismatched_pair_counts_are_rejected(self):
        with self.assertRaises(ValueError):
            merge_media.build_merged_cues(
                [Path("1.mp3"), Path("2.mp3")],
                [Path("1.vtt")],
                [1.0, 2.0],
            )


class EmptySubtitleFilterTests(unittest.TestCase):
    def test_filter_writes_valid_empty_vtt_and_succeeds(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "input.vtt"
            target = root / "output.vtt"
            source.write_text(
                "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\n[âm nhạc]\n",
                encoding="utf-8",
            )

            result = subprocess.run(
                [sys.executable, str(ROOT / "subtitle_filter.py"), str(source), str(target)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )

            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue(target.is_file())
            self.assertTrue(target.read_text(encoding="utf-8").startswith("WEBVTT"))
            self.assertIn("Số đoạn phụ đề được giữ: 0", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
