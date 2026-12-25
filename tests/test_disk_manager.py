import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "setup"))
import disk_manager


class DiskManagerUtilityTests(unittest.TestCase):
    def test_human_bytes_formats_units(self):
        self.assertEqual(disk_manager.human_bytes(12), "12 B")
        self.assertIn("KB", disk_manager.human_bytes(2048))

    def test_directory_size_counts_files_but_not_symlink_targets(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / "data"
            folder.mkdir()
            (folder / "a.bin").write_bytes(b"12345")
            outside = root / "outside.bin"
            outside.write_bytes(b"x" * 100)
            try:
                (folder / "link").symlink_to(outside)
            except OSError:
                self.skipTest("Symlink unavailable")
            size, count = disk_manager.directory_size(folder)
            self.assertEqual((size, count), (5, 1))

    def test_stale_temp_scanner_only_returns_old_whisper_owned_dirs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            old = root / "whisper-render.ABC123"
            recent = root / "whisper-multi.DEF456"
            unrelated = root / "other-work.XYZ"
            for path in (old, recent, unrelated):
                path.mkdir()
            (old / "old.tmp").write_text("old", encoding="utf-8")
            (recent / "new.tmp").write_text("new", encoding="utf-8")
            now = time.time()
            old_time = now - 100 * 3600
            os.utime(old / "old.tmp", (old_time, old_time))
            os.utime(old, (old_time, old_time))
            os.utime(recent, (now - 2 * 3600, now - 2 * 3600))
            with mock.patch.object(disk_manager, "process_uses_path", return_value=False):
                found = disk_manager.stale_temp_candidates(root, older_hours=72, now=now)
            self.assertEqual(found, [old])

    def test_recently_modified_child_protects_old_temp_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            old = root / "whisper-render.ABC123"
            old.mkdir()
            child = old / "recent.tmp"
            child.write_text("recent", encoding="utf-8")
            now = time.time()
            old_time = now - 100 * 3600
            os.utime(old, (old_time, old_time))
            with mock.patch.object(disk_manager, "process_uses_path", return_value=False):
                self.assertEqual(disk_manager.stale_temp_candidates(root, now=now), [])

    def test_active_temp_directory_is_never_candidate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            old = root / "whisper-mode2.ABC123"
            old.mkdir()
            now = time.time()
            os.utime(old, (now - 100 * 3600, now - 100 * 3600))
            with mock.patch.object(disk_manager, "process_uses_path", return_value=True):
                self.assertEqual(disk_manager.stale_temp_candidates(root, now=now), [])

    def test_safe_cleanup_removes_only_exact_owned_direct_child(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            good = root / "whisper-render.ABC123"
            bad = root / "my-important-folder"
            good.mkdir()
            bad.mkdir()
            (good / "temp.dat").write_bytes(b"x")
            (bad / "keep.dat").write_bytes(b"keep")
            old_time = time.time() - 100 * 3600
            os.utime(good / "temp.dat", (old_time, old_time))
            os.utime(good, (old_time, old_time))
            with mock.patch.object(disk_manager, "process_uses_path", return_value=False):
                removed = disk_manager.safe_remove_stale_temp([good, bad], root)
            self.assertEqual(removed, [good])
            self.assertFalse(good.exists())
            self.assertTrue((bad / "keep.dat").exists())

    def test_disk_manager_locations_include_model_caches_and_outputs(self):
        with tempfile.TemporaryDirectory() as temp:
            manager = disk_manager.DiskManager(Path(temp), {})
            labels = [label for label, _, _ in manager.locations()]
            self.assertIn("Whisper model cache", labels)
            self.assertIn("Hugging Face model cache", labels)
            self.assertIn("Video đầu ra", labels)

    def test_merge_capacity_requires_confirmation_when_space_low(self):
        with tempfile.TemporaryDirectory() as temp:
            manager = disk_manager.DiskManager(Path(temp), {"disk_manager": {
                "flac_estimate_gb_per_hour": 1.0, "flac_reserve_gb": 1.0
            }})
            usage = type("Usage", (), {"free": 10, "total": 100, "used": 90})()
            with mock.patch.object(disk_manager.shutil, "disk_usage", return_value=usage), \
                 mock.patch.object(manager, "_ask", return_value=False):
                self.assertEqual(manager.check_merge_capacity(3600, Path(temp)), 1)

    def test_low_disk_environment_override_is_explicit(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.dict(os.environ, {"WHISPER_ALLOW_LOW_DISK": "1"}):
            manager = disk_manager.DiskManager(Path(temp), {"disk_manager": {
                "flac_estimate_gb_per_hour": 1.0, "flac_reserve_gb": 1.0
            }})
            usage = type("Usage", (), {"free": 10, "total": 100, "used": 90})()
            with mock.patch.object(disk_manager.shutil, "disk_usage", return_value=usage):
                self.assertEqual(manager.check_merge_capacity(3600, Path(temp)), 0)


if __name__ == "__main__":
    unittest.main()
