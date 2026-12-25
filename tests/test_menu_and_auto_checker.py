import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MainMenuAndAutoCheckerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        self.project = self.home / "Whisper"
        self.project.mkdir()
        shutil.copy2(ROOT / "video-maker.sh", self.project / "video-maker.sh")

    def tearDown(self):
        self.temp.cleanup()

    def run_menu(self, choices, *, skip_auto_setup=True, extra_files=None):
        if extra_files:
            for relative, content in extra_files.items():
                path = self.project / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
        env = os.environ.copy()
        env["HOME"] = str(self.home)
        if skip_auto_setup:
            env["WHISPER_SKIP_AUTO_SETUP"] = "1"
        else:
            env.pop("WHISPER_SKIP_AUTO_SETUP", None)
        return subprocess.run(
            ["bash", str(self.project / "video-maker.sh")],
            input=choices,
            text=True,
            capture_output=True,
            env=env,
            timeout=10,
            check=False,
        )

    def test_maintenance_zero_returns_to_main_menu_then_zero_exits(self):
        result = self.run_menu("3\n0\n0\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("WHISPER VIDEO MAKER"), 2)
        # The submenu now transitions back by redrawing the main screen;
        # it no longer appends a separate "returned" line below the old menu.
        self.assertNotIn("Đã quay lại menu chính.", result.stdout)
        self.assertIn("Đã thoát.", result.stdout)

    def test_auto_checker_toggle_persists_off_then_on(self):
        first = self.run_menu("3\n7\n0\n0\n")
        self.assertEqual(first.returncode, 0, first.stderr)
        state = self.project / ".state" / "auto-check.enabled"
        self.assertEqual(state.read_text(encoding="utf-8").strip(), "0")
        self.assertIn("Auto Checker đã TẮT", first.stdout)

        second = self.run_menu("3\n7\n0\n0\n")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(state.read_text(encoding="utf-8").strip(), "1")
        self.assertIn("Auto Checker đã BẬT", second.stdout)

    def test_disabled_auto_checker_does_not_call_updater(self):
        state = self.project / ".state" / "auto-check.enabled"
        state.parent.mkdir(parents=True)
        state.write_text("0\n", encoding="utf-8")
        marker = self.home / "updater-called"
        updater = (
            "#!/usr/bin/env bash\n"
            f"printf called >> {str(marker)!r}\n"
            "exit 0\n"
        )
        result = self.run_menu(
            "0\n", skip_auto_setup=False,
            extra_files={"updater.sh": updater},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(marker.exists())
        self.assertIn("Auto Checker đang TẮT", result.stdout)


    def test_manual_auto_setup_runs_even_when_auto_checker_is_disabled(self):
        state = self.project / ".state" / "auto-check.enabled"
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text("0\n", encoding="utf-8")
        marker = self.home / "manual-setup-called"
        updater = (
            "#!/usr/bin/env bash\n"
            f"printf '%s\\n' \"$*\" >> {str(marker)!r}\n"
            "exit 0\n"
        )
        result = self.run_menu(
            "3\n9\n0\n0\n",
            skip_auto_setup=False,
            extra_files={"updater.sh": updater},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(marker.exists(), result.stdout)
        self.assertEqual(marker.read_text(encoding="utf-8").strip(), "")
        self.assertIn("Auto Checker đang TẮT", result.stdout)
        self.assertIn("AUTO SETUP", result.stdout)

    def test_manual_auto_setup_offline_runs_check_only(self):
        state = self.project / ".state"
        state.mkdir(parents=True, exist_ok=True)
        (state / "auto-check.enabled").write_text("0\n", encoding="utf-8")
        (state / "offline.enabled").write_text("1\n", encoding="utf-8")
        marker = self.home / "manual-setup-called"
        updater = (
            "#!/usr/bin/env bash\n"
            f"printf '%s\\n' \"$*\" >> {str(marker)!r}\n"
            "exit 0\n"
        )
        result = self.run_menu(
            "3\n9\n0\n0\n",
            skip_auto_setup=False,
            extra_files={"updater.sh": updater},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(marker.exists(), result.stdout)
        self.assertEqual(marker.read_text(encoding="utf-8").strip(), "--check")
        self.assertIn("Offline Mode đang bật", result.stdout)

    def test_manual_auto_setup_and_advanced_tools_menu_numbers(self):
        script = (self.project / "video-maker.sh").read_text(encoding="utf-8")
        self.assertIn('echo "9) Auto Setup — kiểm tra/cài thành phần còn thiếu (độc lập Auto Checker)"', script)
        self.assertIn('echo "10) Công cụ nâng cao — âm thanh, model, xuất video, offline, profile"', script)
        self.assertIn("            9)\n                run_manual_auto_setup", script)
        self.assertIn("            10)\n                run_feature_manager", script)

    def test_auto_checker_is_on_by_default_and_runs_quick_check(self):
        marker = self.home / "updater-called"
        updater = (
            "#!/usr/bin/env bash\n"
            f"printf '%s\\n' \"$*\" >> {str(marker)!r}\n"
            "exit 0\n"
        )
        result = self.run_menu(
            "0\n", skip_auto_setup=False,
            extra_files={"updater.sh": updater},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(marker.exists())
        self.assertIn("--quick-check", marker.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
