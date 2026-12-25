import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "setup"))
import updater


class VersionTests(unittest.TestCase):
    def test_supported_python_range_is_inclusive(self):
        self.assertTrue(updater.python_version_supported((3, 10, 14)))
        self.assertTrue(updater.python_version_supported((3, 13, 1)))
        self.assertFalse(updater.python_version_supported((3, 9, 18)))
        self.assertFalse(updater.python_version_supported((3, 14, 0)))

    def test_version_parser_handles_patch_version(self):
        self.assertEqual(updater.version_tuple("3.12.8"), (3, 12))
        self.assertEqual(updater.version_tuple("3.13"), (3, 13))

    def test_choose_python_skips_unsupported_versions(self):
        with mock.patch.object(updater.shutil, "which", side_effect=lambda name: name):
            with mock.patch.object(updater, "parse_python_version", side_effect=[(3, 14, 0), (3, 12, 4)]):
                self.assertEqual(updater.choose_python(["python3.14", "python3.12"]), "python3.12")


class ConfigAndCacheTests(unittest.TestCase):
    def test_project_config_is_storage_conservative(self):
        config = updater.load_config(ROOT / "setup" / "updater_config.json")
        self.assertTrue(config["storage"]["disable_pip_cache"])
        self.assertEqual(config["models"]["asr_model"], "small")
        self.assertEqual(config["environments"]["alignment"], "whisperx-venv")
        self.assertEqual(config["packages"]["asr_pip"], "openai-whisper==20250625")
        self.assertEqual(config["packages"]["alignment_pip"], "whisperx==3.8.6")
        self.assertIn("torchvision", config["packages"]["cpu_torch_packages"])
        self.assertIn("added_tokens.json", config["models"]["alignment_files"])
        self.assertIn("alphabet.json", config["models"]["alignment_files"])

    def test_alignment_cache_reports_only_missing_required_files(self):
        required = ["model_handling.py", "config.json", "pytorch_model.bin"]
        present = {"model_handling.py": True, "config.json": True, "pytorch_model.bin": False}
        self.assertEqual(updater.alignment_cache_missing(present, required), ["pytorch_model.bin"])

    def test_whisper_cache_hash_is_checked(self):
        payload = b"verified model file"
        digest = hashlib.sha256(payload).hexdigest()
        url = f"https://host/whisper/models/{digest}/small.pt"
        with tempfile.TemporaryDirectory() as temp:
            cache = Path(temp)
            (cache / "small.pt").write_bytes(payload)
            ok, _ = updater.whisper_model_cache_status("small", cache, {"small": url})
            self.assertTrue(ok)
            (cache / "small.pt").write_bytes(b"broken")
            ok, message = updater.whisper_model_cache_status("small", cache, {"small": url})
            self.assertFalse(ok)
            self.assertIn("Corrupt", message)

    def test_whisper_cache_missing_is_detected(self):
        url = "https://host/whisper/models/" + ("a" * 64) + "/small.pt"
        with tempfile.TemporaryDirectory() as temp:
            ok, message = updater.whisper_model_cache_status("small", Path(temp), {"small": url})
            self.assertFalse(ok)
            self.assertIn("small.pt", message)

    def test_cpu_torch_install_uses_official_cpu_index_and_no_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "Whisper"
            root.mkdir()
            config = updater.load_config(ROOT / "setup" / "updater_config.json")
            item = updater.Updater(root, config, yes=True)
            with mock.patch.object(updater, "free_gb", return_value=100.0):
                with mock.patch.object(updater, "run_checked") as run:
                    self.assertTrue(item.pip_install(
                        Path("/fake/python"), ["torch", "torchvision", "torchaudio"], cpu_torch=True
                    ))
            command = run.call_args.args[0]
            self.assertIn("--index-url", command)
            self.assertIn("https://download.pytorch.org/whl/cpu", command)
            self.assertIn("--no-cache-dir", command)

    def test_active_whisper_model_is_read_from_worker_script(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "Whisper"
            root.mkdir()
            (root / "mode1-worker.sh").write_text('whisper "$AUDIO" --model small\n', encoding="utf-8")
            config = updater.load_config(ROOT / "setup" / "updater_config.json")
            item = updater.Updater(root, config, yes=True)
            self.assertEqual(item.get_asr_model_name(), "small")


class PlatformTests(unittest.TestCase):
    def test_os_release_parser(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "os-release"
            path.write_text('ID=ubuntu\nPRETTY_NAME="Ubuntu Test"\nID_LIKE=debian\n', encoding="utf-8")
            values = updater.read_os_release(path)
            self.assertEqual(values["ID"], "ubuntu")
            self.assertEqual(values["PRETTY_NAME"], "Ubuntu Test")


class SharedEnvironmentTests(unittest.TestCase):
    def test_fresh_install_compatibility_shims_target_shared_env(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "Whisper"
            root.mkdir()
            (root / "whisperx-venv").mkdir()
            config = updater.load_config(ROOT / "setup" / "updater_config.json")
            item = updater.Updater(root, config, yes=True)
            self.assertTrue(item.make_shared_compat_shims())
            py_shim = (root / "venv" / "bin" / "python").read_text()
            whisper_shim = (root / "venv" / "bin" / "whisper").read_text()
            self.assertIn("whisperx-venv/bin/python", py_shim)
            self.assertIn("whisperx-venv/bin/whisper", whisper_shim)
            self.assertTrue((root / "venv" / ".shared-python-env").is_file())

    def test_existing_asr_environment_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "Whisper"
            root.mkdir()
            asr = root / "venv"
            asr.mkdir()
            marker = asr / "keep.txt"
            marker.write_text("existing", encoding="utf-8")
            config = updater.load_config(ROOT / "setup" / "updater_config.json")
            item = updater.Updater(root, config, yes=True)
            self.assertFalse(item.make_shared_compat_shims())
            self.assertEqual(marker.read_text(), "existing")


class SafetyAndModelVerificationTests(unittest.TestCase):
    def _updater(self, root: Path, **kwargs):
        config = updater.load_config(ROOT / "setup" / "updater_config.json")
        return updater.Updater(root, config, **kwargs)

    def test_yes_does_not_bypass_low_disk_guard(self):
        with tempfile.TemporaryDirectory() as temp:
            item = self._updater(Path(temp) / "Whisper", yes=True)
            self.assertFalse(item.confirm_low_space("low disk"))

    def test_force_low_space_is_explicit_override(self):
        with tempfile.TemporaryDirectory() as temp:
            item = self._updater(Path(temp) / "Whisper", yes=True, force_low_space=True)
            self.assertTrue(item.confirm_low_space("low disk"))


    def test_yes_does_not_bypass_low_disk_guard_for_asr_model(self):
        with tempfile.TemporaryDirectory() as temp:
            item = self._updater(Path(temp) / "Whisper", yes=True)
            with mock.patch.object(item, "check_asr_model", return_value=(False, "MISSING:/cache/small.pt")), \
                 mock.patch.object(updater, "free_gb", return_value=0.1), \
                 mock.patch.object(item, "download_asr_model") as download:
                self.assertFalse(item.prefetch_models())
                download.assert_not_called()

    def test_low_available_ram_skips_real_model_load(self):
        with tempfile.TemporaryDirectory() as temp:
            item = self._updater(Path(temp) / "Whisper")
            with mock.patch.object(updater, "available_ram_gb", return_value=1.0):
                with mock.patch.object(updater.subprocess, "run") as run:
                    self.assertTrue(item.verify_alignment_model_load())
                    run.assert_not_called()

    def test_sufficient_ram_loads_real_model_in_offline_mode(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "Whisper"
            root.mkdir()
            (root / "whisperx-venv" / "bin").mkdir(parents=True)
            python = root / "whisperx-venv" / "bin" / "python"
            python.write_text("", encoding="utf-8")
            item = self._updater(root)
            completed = updater.subprocess.CompletedProcess(args=[], returncode=0)
            with mock.patch.object(updater, "available_ram_gb", return_value=8.0):
                with mock.patch.object(updater.subprocess, "run", return_value=completed) as run:
                    self.assertTrue(item.verify_alignment_model_load())
            call = run.call_args
            self.assertIn("HF_HUB_OFFLINE", call.kwargs["env"])
            self.assertEqual(call.kwargs["env"]["HF_HUB_OFFLINE"], "1")
            self.assertIn("load_vietnamese_align_model", call.args[0][2])

    def test_shared_environment_checks_real_whisper_cli_target(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "Whisper"
            shared_bin = root / "whisperx-venv" / "bin"
            shim_bin = root / "venv" / "bin"
            shared_bin.mkdir(parents=True)
            shim_bin.mkdir(parents=True)
            (root / "venv" / ".shared-python-env").write_text("shared\n")
            (shim_bin / "python").write_text("#!/bin/sh\nexit 0\n")
            (shim_bin / "python").chmod(0o755)
            target = shared_bin / "whisper"
            target.write_text("#!/bin/sh\nexit 0\n")
            target.chmod(0o755)
            (shim_bin / "whisper").write_text("#!/bin/sh\nexit 0\n")
            (shim_bin / "whisper").chmod(0o755)
            config = updater.load_config(ROOT / "setup" / "updater_config.json")
            item = updater.Updater(root, config, yes=True)
            item.system_python = sys.executable
            with mock.patch.object(item, "create_environment", return_value=True), \
                 mock.patch.object(item, "python_imports", return_value=True), \
                 mock.patch.object(item, "verify_env", return_value=True), \
                 mock.patch.object(item, "run_project_checks", return_value=True):
                self.assertTrue(item.ensure_python_dependencies())


if __name__ == "__main__":
    unittest.main()
