import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "setup"))
import updater


class QuickCheckTests(unittest.TestCase):
    def setUp(self):
        self.config = updater.load_config(ROOT / "setup" / "updater_config.json")

    def test_quick_check_is_read_only(self):
        item = updater.Updater(ROOT, self.config, quick_check=True)
        self.assertTrue(item.check_only)
        self.assertTrue(item.quick_check)

    def test_quick_check_uses_distribution_metadata_not_heavy_imports(self):
        item = updater.Updater(ROOT, self.config, quick_check=True)
        python = Path(sys.executable)
        with mock.patch.object(item, "python_distributions", return_value=True) as metadata, \
             mock.patch.object(item, "python_imports") as imports:
            self.assertTrue(item.packages_present(python, ["torch", "whisperx"]))
            metadata.assert_called_once_with(python, ["torch", "whisperx"])
            imports.assert_not_called()

    def test_asr_cache_check_reads_whisper_model_map_without_importing_torch(self):
        import hashlib
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            package = root / "whisper"
            package.mkdir()
            payload = b"small model cache fixture"
            digest = hashlib.sha256(payload).hexdigest()
            source = (
                "raise RuntimeError('whisper package must not execute during cache check')\n"
                f"_MODELS = {{'small': 'https://host/{digest}/small.pt'}}\n"
            )
            (package / "__init__.py").write_text(source, encoding="utf-8")
            cache_home = root / "cache"
            cache = cache_home / "whisper"
            cache.mkdir(parents=True)
            (cache / "small.pt").write_bytes(payload)

            item = updater.Updater(root, self.config)
            with mock.patch.object(item, "asr_python_path", return_value=Path(sys.executable)), \
                 mock.patch.dict(os.environ, {
                     "PYTHONPATH": str(root),
                     "XDG_CACHE_HOME": str(cache_home),
                 }):
                ok, message = item.check_asr_model("small")
            self.assertTrue(ok, message)
            self.assertIn("OK:", message)

    def test_quick_check_skips_real_model_load_when_cache_is_present(self):
        item = updater.Updater(ROOT, self.config, quick_check=True)
        with mock.patch.object(item, "get_asr_model_name", return_value="small"), \
             mock.patch.object(item, "check_asr_model", return_value=(True, "cached")), \
             mock.patch.object(item, "check_alignment_model", return_value=([], {"cached": "True"})), \
             mock.patch.object(item, "verify_alignment_model_load") as load:
            self.assertTrue(item.prefetch_models())
            load.assert_not_called()

    def test_main_entrypoint_runs_quick_check_before_menu(self):
        script = (ROOT / "video-maker.sh").read_text(encoding="utf-8")
        self.assertIn('"$DIR/updater.sh" --quick-check', script)
        self.assertIn('bash "$DIR/updater.sh"', script)
        self.assertIn("WHISPER_SKIP_AUTO_SETUP", script)

    def test_main_menu_exposes_disk_and_dependency_maintenance(self):
        script = (ROOT / "video-maker.sh").read_text(encoding="utf-8")
        self.assertIn('3) Bảo trì (dung lượng / dependency)', script)
        self.assertIn('setup/disk_manager.py" --report', script)
        self.assertIn('setup/dependency_manager.py" --report', script)
        self.assertIn('setup/dependency_manager.py" --restore', script)

    def test_layer3_diagnostic_matches_foreground_multi_mode(self):
        script = (ROOT / "layer3-check.sh").read_text(encoding="utf-8")
        self.assertIn("mode2-multi-worker.sh", script)
        self.assertIn("--quick-check", script)
        self.assertNotIn("grep -q 'nohup'", script)

    def test_updater_cli_exposes_quick_check(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "setup" / "updater.py"), "--help"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--quick-check", result.stdout)

    def test_quick_check_skips_full_project_test_suite(self):
        item = updater.Updater(ROOT, self.config, quick_check=True)
        with mock.patch.object(item, "detect_platform", return_value=True), \
             mock.patch.object(item, "system_packages_missing", return_value=[]), \
             mock.patch.object(item, "verify_ffmpeg", return_value=True), \
             mock.patch.object(item, "verify_fonts", return_value=True), \
             mock.patch.object(item, "ensure_python_dependencies", return_value=True), \
             mock.patch.object(item, "prefetch_models", return_value=True), \
             mock.patch.object(item, "run_project_checks") as tests:
            self.assertEqual(item.run(), 0)
            tests.assert_not_called()


if __name__ == "__main__":
    unittest.main()
