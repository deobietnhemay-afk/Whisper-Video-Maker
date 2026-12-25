import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import process_subtitle  # noqa: E402


class SubtitleFitTests(unittest.TestCase):
    def test_short_text_keeps_full_base_size(self):
        text, size, truncated = process_subtitle.fit_single_line("Anh vẫn yêu em")
        self.assertEqual(text, "Anh vẫn yêu em")
        self.assertEqual(size, process_subtitle.BASE_FONT_SIZE)
        self.assertFalse(truncated)

    def test_long_text_shrinks_before_truncating(self):
        original = "Mình vội phán xét nó khiến đối phương đau thêm trăm lần. Mình vội phán xét nó"
        text, size, truncated = process_subtitle.fit_single_line(original)
        self.assertEqual(text, original)
        self.assertGreaterEqual(size, process_subtitle.MIN_FONT_SIZE)
        self.assertLess(size, process_subtitle.BASE_FONT_SIZE)
        self.assertFalse(truncated)
        self.assertLessEqual(
            process_subtitle.measure_text_width(text, size),
            process_subtitle.MAX_TEXT_WIDTH,
        )

    def test_extremely_long_text_ends_with_three_dots_and_fits(self):
        original = "Lời bài hát rất dài và không thể vừa trong một dòng. " * 30
        text, size, truncated = process_subtitle.fit_single_line(original)
        self.assertEqual(size, process_subtitle.MIN_FONT_SIZE)
        self.assertTrue(truncated)
        self.assertTrue(text.endswith("..."))
        self.assertLessEqual(
            process_subtitle.measure_text_width(text, size),
            process_subtitle.MAX_TEXT_WIDTH,
        )

    def test_fallback_measurement_also_keeps_text_inside_safe_width(self):
        original = process_subtitle._pillow_font
        try:
            process_subtitle._pillow_font = lambda size: None
            text = "Mình vội phán xét nó khiến đối phương đau thêm trăm lần. Mình vội phán xét nó"
            shown, size, truncated = process_subtitle.fit_single_line(text)
            self.assertFalse(truncated)
            self.assertEqual(shown, text)
            self.assertLessEqual(
                process_subtitle.measure_text_width(shown, size),
                process_subtitle.MAX_TEXT_WIDTH,
            )
        finally:
            process_subtitle._pillow_font = original

    def test_ass_uses_safe_margins_and_slightly_smaller_base_font(self):
        ass = process_subtitle.build_ass([(1, 3, "Anh vẫn yêu em")])
        style = next(line for line in ass.splitlines() if line.startswith("Style: Default"))
        self.assertIn(",48,", style)
        self.assertIn(",-1,0,0,0,100,100,", style)
        self.assertTrue(style.endswith(",120,120,90,1"))
        self.assertIn("WrapStyle: 2", ass)

    def test_long_ass_dialogue_contains_font_override(self):
        long_text = "Đây là một câu phụ đề khá dài. " * 8
        ass = process_subtitle.build_ass([(1, 5, long_text)])
        dialogue = next(line for line in ass.splitlines() if line.startswith("Dialogue:"))
        shown_text = dialogue.split(",", 9)[-1]
        self.assertRegex(shown_text, r"^\{\\fs\d+\}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
