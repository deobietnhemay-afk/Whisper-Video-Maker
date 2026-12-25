import io
import os
import shutil
import sys
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from guide_viewer import paginate_guide, view_guide


class UserGuideMenuTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        self.project = self.home / "Whisper"
        self.project.mkdir()
        shutil.copy2(ROOT / "video-maker.sh", self.project / "video-maker.sh")
        shutil.copytree(ROOT / "docs", self.project / "docs")
        shutil.copytree(ROOT / "tools", self.project / "tools")

    def tearDown(self):
        self.temp.cleanup()

    def run_menu(self, choices):
        env = os.environ.copy()
        env["HOME"] = str(self.home)
        env["WHISPER_SKIP_AUTO_SETUP"] = "1"
        return subprocess.run(
            ["bash", str(self.project / "video-maker.sh")],
            input=choices,
            text=True,
            capture_output=True,
            env=env,
            timeout=10,
            check=False,
        )

    def test_main_menu_exposes_vietnamese_help(self):
        result = self.run_menu("0\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("5) Hướng dẫn sử dụng", result.stdout)
        self.assertIn("mỗi đầu vào tạo đầu ra riêng", result.stdout)

    def test_help_option_displays_the_actual_usage_guide(self):
        result = self.run_menu("5\n0\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("HƯỚNG DẪN SỬ DỤNG WHISPER VIDEO MAKER", result.stdout)
        self.assertIn("một MP4 dài duy nhất", result.stdout)
        self.assertIn("tạo **ba** video riêng", result.stdout)

    def test_batch_menu_explains_separate_outputs(self):
        result = self.run_menu("4\n0\n0\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("mỗi MP4 tạo 1 cặp riêng", result.stdout)
        self.assertIn("KHÔNG nối các bài thành một video", result.stdout)

    def test_mode2_menu_explains_source_file_rules(self):
        result = self.run_menu("2\n0\n0\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("sẽ bị xóa sau khi MP4 xuất thành công", result.stdout)
        self.assertIn("giữ nguyên toàn bộ MP3/VTT gốc", result.stdout)

    def test_interactive_guide_calls_numbered_page_viewer(self):
        source = (ROOT / "video-maker.sh").read_text(encoding="utf-8")
        self.assertIn('python3 "$viewer" "$guide"', source)
        viewer = (ROOT / "tools" / "guide_viewer.py").read_text(encoding="utf-8")
        self.assertIn("TRANG {page_index + 1}/{len(pages)}", viewer)
        self.assertIn('"2"', viewer)
        self.assertIn('"1"', viewer)
        self.assertIn('"0", "q"', viewer)

    def test_guide_pager_shows_page_count_and_moves_forward(self):
        text = "\n".join(f"Dòng hướng dẫn số {i} có nội dung minh họa dài." for i in range(30))
        output = io.StringIO()
        choices = io.StringIO("2\n0\n")
        view_guide(text, width=48, height=14, input_stream=choices, output_stream=output)
        rendered = output.getvalue()
        self.assertIn("TRANG 1/", rendered)
        self.assertIn("TRANG 2/", rendered)
        self.assertIn("2 = Trang tiếp", rendered)
        self.assertIn("0/Q = Về menu chính", rendered)

    def test_guide_pager_can_return_to_previous_page(self):
        text = "\n".join(f"Dòng {i} có văn bản đủ dài để phân trang." for i in range(30))
        output = io.StringIO()
        choices = io.StringIO("2\n1\n0\n")
        view_guide(text, width=48, height=14, input_stream=choices, output_stream=output)
        rendered = output.getvalue()
        self.assertGreaterEqual(rendered.count("TRANG 1/"), 2)
        self.assertIn("1 = Trang trước", rendered)

    def test_advanced_menu_uses_vietnamese_labels(self):
        source = (ROOT / "setup" / "feature_manager.py").read_text(encoding="utf-8")
        self.assertIn("Tiền xử lý âm thanh", source)
        self.assertIn("Cấu hình video xuất", source)
        self.assertIn("Hồ sơ cấu hình dự án", source)


if __name__ == "__main__":
    unittest.main()
