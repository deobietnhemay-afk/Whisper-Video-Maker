import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MenuNavigationUiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        self.project = self.home / "Whisper"
        self.project.mkdir()
        shutil.copy2(ROOT / "video-maker.sh", self.project / "video-maker.sh")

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

    def test_mode2_zero_returns_to_main_menu(self):
        result = self.run_menu("2\n0\n0\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("CHẾ ĐỘ GHÉP VIDEO"), 1)
        self.assertEqual(result.stdout.count("WHISPER VIDEO MAKER"), 2)
        self.assertIn("Đã thoát.", result.stdout)

    def test_mode2_returns_to_submenu_after_operation_cannot_start(self):
        # No MP3 is present: choosing single mode reports it, then stays in Mode 2.
        result = self.run_menu("2\n1\n0\n0\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Không tìm thấy file: *.mp3", result.stdout)
        self.assertEqual(result.stdout.count("CHẾ ĐỘ GHÉP VIDEO"), 2)
        self.assertEqual(result.stdout.count("WHISPER VIDEO MAKER"), 2)

    def test_menu_clear_is_interactive_only(self):
        source = (ROOT / "video-maker.sh").read_text(encoding="utf-8")
        self.assertIn("if [[ -t 1 ]]; then", source)
        self.assertIn("printf '\\033[2J\\033[H'", source)
        result = self.run_menu("0\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("\x1b[2J", result.stdout)

    def test_main_and_submenus_use_same_screen_renderer(self):
        source = (ROOT / "video-maker.sh").read_text(encoding="utf-8")
        self.assertGreaterEqual(source.count("clear_menu_screen"), 6)
        self.assertIn('pause_before_menu "Nhấn Enter để quay lại Chế độ ghép video..."', source)
        self.assertIn('pause_before_menu "Nhấn Enter để quay lại Bảo trì..."', source)

    def test_maintenance_exposes_project_updater_option_8(self):
        result = self.run_menu("3\n8\n1\n\n0\n0\n0\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("8) Updater", result.stdout)
        self.assertIn("WHISPER PROJECT UPDATER", result.stdout)
        self.assertIn("Chưa tìm thấy gói cập nhật hợp lệ", result.stdout)
        self.assertIn("Đã thoát.", result.stdout)

    def test_current_release_version_is_shown_in_main_menu(self):
        (self.project / "VERSION").write_text("3.1\n", encoding="utf-8")
        result = self.run_menu("0\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Phiên bản: v3.1", result.stdout)


if __name__ == "__main__":
    unittest.main()
