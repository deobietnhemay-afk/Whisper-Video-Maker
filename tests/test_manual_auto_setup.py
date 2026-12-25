import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ManualAutoSetupSourceTests(unittest.TestCase):
    def test_manual_setup_calls_full_updater_when_online(self):
        source = (ROOT / "video-maker.sh").read_text(encoding="utf-8")
        function = source.split("run_manual_auto_setup() {", 1)[1].split("\n}", 1)[0]
        self.assertIn('bash "$DIR/updater.sh" || status=$?', function)
        self.assertNotIn('--quick-check', function)

    def test_manual_setup_uses_check_only_when_offline(self):
        source = (ROOT / "video-maker.sh").read_text(encoding="utf-8")
        function = source.split("run_manual_auto_setup() {", 1)[1].split("\n}", 1)[0]
        self.assertIn('bash "$DIR/updater.sh" --check || status=$?', function)
        self.assertIn('WHISPER_OFFLINE', function)

    def test_manual_setup_does_not_depend_on_auto_checker_flag(self):
        source = (ROOT / "video-maker.sh").read_text(encoding="utf-8")
        function = source.split("run_manual_auto_setup() {", 1)[1].split("\n}", 1)[0]
        self.assertNotIn('auto_checker_is_enabled', function)
        maintenance = source.split("start_maintenance() {", 1)[1].split("\nstart_mode2()", 1)[0]
        self.assertIn("            9)\n                run_manual_auto_setup", maintenance)


if __name__ == "__main__":
    unittest.main()
