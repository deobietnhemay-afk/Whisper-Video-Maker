import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "setup"))
sys.path.insert(0, str(ROOT / "tools"))
import project_updater
import build_update


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ProjectUpdaterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "Whisper"
        self.root.mkdir()
        (self.root / "VERSION").write_text("3.1\n", encoding="utf-8")
        (self.root / "video-maker.sh").write_text("old script\n", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def make_patch(self, *, filename="Whisper-v3.2-updater.zip", from_version="3.1",
                   to_version="3.2", changed_script=b"new script\n", mutate_manifest=None):
        downloads = Path(self.temp.name) / "Downloads"
        downloads.mkdir(exist_ok=True)
        archive = downloads / filename
        files = [
            {
                "path": "VERSION",
                "base_sha256": sha((self.root / "VERSION").read_bytes()),
                "sha256": sha((to_version + "\n").encode()),
                "mode": "0644",
            },
            {
                "path": "video-maker.sh",
                "base_sha256": sha((self.root / "video-maker.sh").read_bytes()),
                "sha256": sha(changed_script),
                "mode": "0755",
            },
        ]
        manifest = {
            "format_version": 1,
            "project": project_updater.PROJECT_NAME,
            "from_version": from_version,
            "to_version": to_version,
            "notes": "test patch",
            "files": files,
        }
        if mutate_manifest:
            mutate_manifest(manifest)
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(project_updater.MANIFEST_NAME, json.dumps(manifest))
            zf.writestr("payload/VERSION", (to_version + "\n").encode())
            zf.writestr("payload/video-maker.sh", changed_script)
        return archive

    def test_valid_incremental_patch_applies_and_updates_version(self):
        archive = self.make_patch()
        self.assertTrue(project_updater.apply_update(archive, self.root, confirm=False))
        self.assertEqual(project_updater.read_version(self.root), "3.2")
        self.assertEqual((self.root / "video-maker.sh").read_text(), "new script\n")

    def test_successful_update_can_be_rolled_back(self):
        archive = self.make_patch()
        self.assertTrue(project_updater.apply_update(archive, self.root, confirm=False))
        self.assertTrue(project_updater.rollback_latest(self.root, confirm=False))
        self.assertEqual(project_updater.read_version(self.root), "3.1")
        self.assertEqual((self.root / "video-maker.sh").read_text(), "old script\n")

    def test_downgrade_patch_is_allowed_and_can_be_rolled_back(self):
        (self.root / "VERSION").write_text("3.8\n", encoding="utf-8")
        archive = self.make_patch(
            filename="Whisper-v1.0-updater.zip",
            from_version="3.8",
            to_version="1.0",
            changed_script=b"release v1.0\\n",
        )
        self.assertTrue(project_updater.apply_update(archive, self.root, confirm=False))
        self.assertEqual(project_updater.read_version(self.root), "1.0")
        self.assertTrue(project_updater.rollback_latest(self.root, confirm=False))
        self.assertEqual(project_updater.read_version(self.root), "3.8")

    def test_wrong_base_version_is_rejected(self):
        archive = self.make_patch(from_version="3.0")
        with self.assertRaises(project_updater.UpdateError):
            project_updater.inspect_archive(archive, self.root)
        self.assertEqual((self.root / "video-maker.sh").read_text(), "old script\n")

    def test_locally_modified_file_is_not_overwritten(self):
        archive = self.make_patch()
        (self.root / "video-maker.sh").write_text("my local edit\n")
        with self.assertRaises(project_updater.UpdateError):
            project_updater.inspect_archive(archive, self.root)
        self.assertEqual((self.root / "video-maker.sh").read_text(), "my local edit\n")

    def test_payload_hash_mismatch_is_rejected(self):
        def corrupt(manifest):
            manifest["files"][1]["sha256"] = "0" * 64
        archive = self.make_patch(mutate_manifest=corrupt)
        with self.assertRaises(project_updater.UpdateError):
            project_updater.inspect_archive(archive, self.root)

    def test_protected_model_media_and_state_paths_are_rejected(self):
        for name in (".state/user.json", "whisperx-venv/bin/python", "media/song.mp3", "models/model.bin"):
            with self.subTest(name=name), self.assertRaises(project_updater.UpdateError):
                project_updater.safe_relative_path(name)

    def test_zip_path_traversal_is_rejected(self):
        archive = self.make_patch()
        with zipfile.ZipFile(archive, "a") as zf:
            zf.writestr("payload/../outside.txt", b"bad")
        with self.assertRaises(project_updater.UpdateError):
            project_updater.inspect_archive(archive, self.root)

    def test_archive_filename_must_match_manifest_target_version(self):
        archive = self.make_patch(filename="Whisper-v3.3-updater.zip")
        with self.assertRaises(project_updater.UpdateError):
            project_updater.inspect_archive(archive, self.root)

    def test_update_archive_finder_uses_release_naming(self):
        downloads = Path(self.temp.name) / "Downloads"
        downloads.mkdir()
        good = [
            downloads / "Whisper-v3.2-updater.zip",
            downloads / "Whisper-v12.17-updater.zip",
        ]
        legacy = downloads / "Whisper-v3.1-update.zip"
        bad = downloads / "Whisper-v3.2.zip"
        for item in [*good, legacy, bad]:
            item.touch()
        self.assertEqual(
            project_updater.update_archives(downloads),
            sorted([*good, legacy], key=lambda item: item.name.casefold()),
        )

    def test_cli_deletes_selected_zip_even_when_validation_fails(self):
        archive = Path(self.temp.name) / "Downloads" / "Whisper-v3.2-updater.zip"
        archive.parent.mkdir(exist_ok=True)
        archive.write_bytes(b"not a zip")
        result = project_updater.main(["apply", str(archive), "--project", str(self.root), "--no-confirm"])
        self.assertEqual(result, 2)
        self.assertFalse(archive.exists())

    def test_cli_deletes_zip_after_successful_application(self):
        archive = self.make_patch()
        result = project_updater.main(["apply", str(archive), "--project", str(self.root), "--no-confirm"])
        self.assertEqual(result, 0)
        self.assertFalse(archive.exists())
        self.assertEqual(project_updater.read_version(self.root), "3.2")

    def test_release_builder_creates_small_incremental_archive(self):
        from_dir = Path(self.temp.name) / "release-3.1"
        to_dir = Path(self.temp.name) / "release-3.2"
        from_dir.mkdir()
        to_dir.mkdir()
        (from_dir / "VERSION").write_text("3.1\n")
        (from_dir / "video-maker.sh").write_text("old script\n")
        (to_dir / "VERSION").write_text("3.2\n")
        (to_dir / "video-maker.sh").write_text("new script\n")
        output = Path(self.temp.name) / "Downloads"
        archive = build_update.build(from_dir, to_dir, ["VERSION", "video-maker.sh"], output)
        self.assertEqual(archive.name, "Whisper-v3.2-updater.zip")
        inspected = project_updater.inspect_archive(archive, self.root)
        self.assertEqual(inspected["current_version"], "3.1")

    def test_build_requires_version_file_in_explicit_file_list(self):
        from_dir = Path(self.temp.name) / "base"
        to_dir = Path(self.temp.name) / "target"
        from_dir.mkdir()
        to_dir.mkdir()
        (from_dir / "VERSION").write_text("3.1\n")
        (to_dir / "VERSION").write_text("3.2\n")
        (to_dir / "other.py").write_text("pass\n")
        with self.assertRaises(ValueError):
            build_update.build(from_dir, to_dir, ["other.py"], Path(self.temp.name) / "out")


if __name__ == "__main__":
    unittest.main()
