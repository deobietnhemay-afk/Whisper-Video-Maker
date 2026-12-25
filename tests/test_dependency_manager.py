import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "setup"))
import dependency_manager


class DependencyComparisonTests(unittest.TestCase):
    def test_canonical_package_names_ignore_separator_case(self):
        self.assertEqual(dependency_manager.canonical_name("Hugging_Face.Hub"), "hugging-face-hub")

    def test_compare_packages_reports_missing_extra_and_changed(self):
        diff = dependency_manager.compare_packages(
            {"torch": "2.0", "WhisperX": "3.8.6", "oldpkg": "1"},
            {"Torch": "2.1", "whisperx": "3.8.6", "newpkg": "4"},
        )
        self.assertEqual(diff["changed"]["torch"], {"locked": "2.0", "installed": "2.1"})
        self.assertIn("oldpkg", diff["missing"])
        self.assertIn("newpkg", diff["extra"])

    def test_shared_environment_is_snapshotted_only_once(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "whisperx-venv/bin").mkdir(parents=True)
            (root / "whisperx-venv/bin/python").write_text("", encoding="utf-8")
            (root / "venv/bin").mkdir(parents=True)
            (root / "venv/.shared-python-env").write_text("shared", encoding="utf-8")
            config = {"environments": {"alignment": "whisperx-venv", "asr": "venv"}}
            manager = dependency_manager.DependencyVersionManager(root, config)
            self.assertEqual(manager.environments(), [("shared", root / "whisperx-venv/bin/python")])

    def test_separate_environment_is_included_when_not_shim(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for path in (root / "whisperx-venv/bin/python", root / "venv/bin/python"):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("", encoding="utf-8")
            config = {"environments": {"alignment": "whisperx-venv", "asr": "venv"}}
            manager = dependency_manager.DependencyVersionManager(root, config)
            self.assertEqual([name for name, _ in manager.environments()], ["whisperx", "asr"])

    def test_collect_snapshot_reads_current_python_metadata(self):
        snapshot = dependency_manager.DependencyVersionManager.collect_snapshot(Path(sys.executable))
        self.assertIn("python_version", snapshot)
        self.assertIn("platform_tag", snapshot)
        self.assertIn("packages", snapshot)
        self.assertTrue(snapshot["packages"])

    def test_lock_is_machine_local_under_state_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manager = dependency_manager.DependencyVersionManager(root, {"dependency_manager": {
                "state_dir": ".state/dependency-locks"
            }})
            self.assertEqual(manager.lock_path("whisperx"), root / ".state/dependency-locks/whisperx.json")

    def test_capture_writes_snapshot_only_after_pip_and_import_checks(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            python = root / "whisperx-venv/bin/python"
            python.parent.mkdir(parents=True)
            python.write_text("", encoding="utf-8")
            manager = dependency_manager.DependencyVersionManager(root, {"environments": {
                "alignment": "whisperx-venv", "asr": "venv"
            }})
            snapshot = {
                "python_version": "3.12.1", "python_implementation": "CPython",
                "platform": sys.platform, "machine": "x86_64", "platform_tag": "linux-x86_64",
                "packages": {"torch": "2.0+cpu", "whisperx": "3.8.6"},
            }
            with mock.patch.object(manager, "pip_check", return_value=(True, "ok")), \
                 mock.patch.object(manager, "import_smoke", return_value=(True, "ok")), \
                 mock.patch.object(manager, "collect_snapshot", return_value=snapshot):
                self.assertTrue(manager.capture(confirm=False))
            record = json.loads(manager.lock_path("whisperx").read_text(encoding="utf-8"))
            self.assertEqual(record["packages"], snapshot["packages"])

    def test_restore_installs_torch_from_cpu_index_without_dependency_resolution(self):
        python = Path(sys.executable)
        with mock.patch.object(dependency_manager.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
            self.assertTrue(dependency_manager.DependencyVersionManager.install_package_snapshot(
                python, {"torch": "2.0+cpu", "torchvision": "0.15+cpu", "packaging": "23.0"}
            ))
        commands = [call.args[0] for call in run.call_args_list]
        self.assertIn(dependency_manager.CPU_TORCH_INDEX, commands[0])
        self.assertIn("--no-deps", commands[0])
        self.assertIn(dependency_manager.PYPI_INDEX, commands[1])
        self.assertIn("--no-deps", commands[1])

    def test_restore_refuses_python_platform_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            python = root / "whisperx-venv/bin/python"
            python.parent.mkdir(parents=True)
            python.write_text("", encoding="utf-8")
            manager = dependency_manager.DependencyVersionManager(root, {"environments": {
                "alignment": "whisperx-venv", "asr": "venv"
            }})
            manager.state_dir.mkdir(parents=True)
            manager.lock_path("whisperx").write_text(json.dumps({
                "schema_version": 1, "python_version": "0.0.0", "python_implementation": "CPython",
                "platform": sys.platform, "machine": "wrong", "platform_tag": "wrong",
                "packages": {"pip": "1"}
            }), encoding="utf-8")
            with mock.patch.object(manager, "collect_snapshot", return_value={
                "python_version": "3.12.1", "python_implementation": "CPython",
                "platform": sys.platform, "machine": "x86_64", "platform_tag": "linux-x86_64",
                "packages": {"pip": "24"}
            }):
                self.assertFalse(manager.restore(confirm=False))

    def test_capture_refuses_broken_pip_environment(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            python = root / "whisperx-venv/bin/python"
            python.parent.mkdir(parents=True)
            python.write_text("", encoding="utf-8")
            manager = dependency_manager.DependencyVersionManager(root, {"environments": {
                "alignment": "whisperx-venv", "asr": "venv"
            }})
            with mock.patch.object(manager, "pip_check", return_value=(False, "conflict")), \
                 mock.patch.object(manager, "import_smoke") as smoke:
                self.assertFalse(manager.capture(confirm=False))
                smoke.assert_not_called()


if __name__ == "__main__":
    unittest.main()
