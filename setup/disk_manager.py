#!/usr/bin/env python3
"""Safe disk inventory and cleanup tools for Whisper Video Maker (Linux)."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Iterable

TEMP_PREFIXES = ("whisper-render.", "whisper-multi.", "whisper-mode2.", "whisper-check.")
TEMP_NAME_RE = re.compile(r"^whisper-(?:render|multi|mode2|check)\.[A-Za-z0-9_-]+$")


def human_bytes(value: int) -> str:
    amount = float(max(0, value))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if amount < 1024 or unit == "TB":
            return f"{amount:.1f} {unit}" if unit != "B" else f"{int(amount)} B"
        amount /= 1024
    return f"{amount:.1f} TB"


def directory_size(path: Path) -> tuple[int, int]:
    """Return (bytes, files), never follow symlinks or cross their targets."""
    if not path.exists() or path.is_symlink():
        return 0, 0
    if path.is_file():
        try:
            return path.stat().st_size, 1
        except OSError:
            return 0, 0

    total = 0
    files = 0
    stack = [path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            info = entry.stat(follow_symlinks=False)
                            total += info.st_size
                            files += 1
                    except (FileNotFoundError, PermissionError, OSError):
                        continue
        except (FileNotFoundError, PermissionError, NotADirectoryError, OSError):
            continue
    return total, files


def is_path_inside(candidate: Path, parent: Path) -> bool:
    try:
        candidate.resolve(strict=False).relative_to(parent.resolve(strict=False))
        return True
    except (OSError, ValueError):
        return False


def process_uses_path(target: Path, proc_root: Path = Path("/proc")) -> bool:
    """Conservatively detect current-user processes holding/cwd inside target."""
    if not proc_root.is_dir():
        return True  # Cannot establish safety, so never delete.
    current_uid = os.getuid()
    for proc in proc_root.iterdir():
        if not proc.name.isdigit():
            continue
        try:
            if proc.stat().st_uid != current_uid:
                continue
        except (FileNotFoundError, PermissionError, OSError):
            continue

        for link in (proc / "cwd",):
            try:
                if is_path_inside(Path(os.readlink(link)), target):
                    return True
            except (FileNotFoundError, PermissionError, OSError):
                continue

        fd_dir = proc / "fd"
        try:
            fds = list(fd_dir.iterdir())
        except FileNotFoundError:
            continue
        except PermissionError:
            # Same-user process is not inspectable: avoid deleting on uncertainty.
            return True
        for fd in fds:
            try:
                linked = Path(os.readlink(fd))
                if is_path_inside(linked, target):
                    return True
            except (FileNotFoundError, PermissionError, OSError):
                continue
    return False


def tree_last_modified(path: Path) -> float:
    """Newest mtime in an owned temp tree, without following symlinks."""
    latest = 0.0
    stack = [path]
    while stack:
        current = stack.pop()
        try:
            latest = max(latest, current.lstat().st_mtime)
            if current.is_symlink() or not current.is_dir():
                continue
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            continue
                        child = Path(entry.path)
                        latest = max(latest, entry.stat(follow_symlinks=False).st_mtime)
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(child)
                    except (FileNotFoundError, PermissionError, OSError):
                        continue
        except (FileNotFoundError, PermissionError, OSError):
            continue
    return latest


def stale_temp_candidates(temp_root: Path | None = None, older_hours: float = 72,
                          now: float | None = None, proc_root: Path = Path("/proc")) -> list[Path]:
    root = (temp_root or Path(tempfile.gettempdir())).resolve()
    now = time.time() if now is None else now
    cutoff = now - max(1.0, older_hours) * 3600
    result: list[Path] = []
    try:
        entries = list(root.iterdir())
    except OSError:
        return result

    for item in entries:
        try:
            info = item.lstat()
            if not item.is_dir() or item.is_symlink():
                continue
            if not TEMP_NAME_RE.fullmatch(item.name):
                continue
            if tree_last_modified(item) > cutoff:
                continue
            if process_uses_path(item, proc_root=proc_root):
                continue
            # Require a direct child of the configured system temp directory.
            if item.parent.resolve() != root:
                continue
            result.append(item)
        except (FileNotFoundError, PermissionError, OSError):
            continue
    return sorted(result)


def safe_remove_stale_temp(paths: Iterable[Path], temp_root: Path | None = None,
                           older_hours: float = 72, now: float | None = None,
                           proc_root: Path = Path("/proc")) -> list[Path]:
    root = (temp_root or Path(tempfile.gettempdir())).resolve()
    now = time.time() if now is None else now
    cutoff = now - max(1.0, older_hours) * 3600
    removed: list[Path] = []
    for path in paths:
        try:
            if path.is_symlink() or path.parent.resolve() != root:
                continue
            if not TEMP_NAME_RE.fullmatch(path.name):
                continue
            if tree_last_modified(path) > cutoff:
                continue
            if process_uses_path(path, proc_root=proc_root):
                continue
            shutil.rmtree(path)
            removed.append(path)
        except (FileNotFoundError, PermissionError, OSError):
            continue
    return removed


class DiskManager:
    def __init__(self, project_dir: Path, config: dict | None = None) -> None:
        self.project_dir = project_dir.resolve()
        self.home = Path.home()
        self.config = config or {}
        self.storage = self.config.get("storage", {})
        self.disk_config = self.config.get("disk_manager", {})

    def temp_root(self) -> Path:
        configured = os.environ.get("WHISPER_TEMP_DIR") or os.environ.get("TMPDIR")
        return Path(configured).expanduser().resolve() if configured else Path(tempfile.gettempdir()).resolve()

    def locations(self) -> list[tuple[str, Path, bool]]:
        temp_root = self.temp_root()
        xdg_cache = Path(os.environ.get("XDG_CACHE_HOME", self.home / ".cache")).expanduser()
        if os.environ.get("HF_HUB_CACHE"):
            hf_cache = Path(os.environ["HF_HUB_CACHE"]).expanduser()
        elif os.environ.get("HF_HOME"):
            hf_cache = Path(os.environ["HF_HOME"]).expanduser() / "hub"
        else:
            hf_cache = xdg_cache / "huggingface" / "hub"
        return [
            ("Mã nguồn dự án", self.project_dir, False),
            ("Python env WhisperX", self.project_dir / "whisperx-venv", False),
            ("Python env ASR (nếu tách riêng)", self.project_dir / "venv", False),
            ("Whisper model cache", self.home / ".cache" / "whisper", True),
            ("Hugging Face model cache", hf_cache, True),
            ("Pip cache (có thể dùng chung dự án khác)", Path(os.environ.get("PIP_CACHE_DIR", self.home / ".cache/pip")).expanduser(), True),
            ("Thư mục tạm Whisper", temp_root, False),
            ("MP3 bán thành phẩm", self.home / "Videos" / "bán thành phẩm mp3", False),
            ("VTT bán thành phẩm", self.home / "Videos" / "bán thành phẩm vtt", False),
            ("Video đầu ra", self.home / "Videos" / "vidieo chữ", False),
        ]

    def report(self) -> int:
        print("===== DISK MANAGER – BÁO CÁO DUNG LƯỢNG =====")
        seen_mounts: set[tuple[int, int]] = set()
        for label, path, protected in self.locations():
            if not path.exists():
                print(f"[CHƯA CÓ] {label}: {path}")
                continue
            size, count = directory_size(path)
            try:
                usage = shutil.disk_usage(path)
                st = path.stat()
                mount_key = (st.st_dev, usage.total)
                mount_text = f" | Trống {human_bytes(usage.free)} / {human_bytes(usage.total)}"
                if mount_key in seen_mounts:
                    mount_text += " (cùng phân vùng đã liệt kê)"
                seen_mounts.add(mount_key)
            except OSError:
                mount_text = ""
            flag = " [BẢO VỆ – không tự xóa]" if protected else ""
            print(f"{label}: {human_bytes(size)} ({count:,} file){mount_text}{flag}")
            print(f"  {path}")

        whisper_cache = self.home / ".cache" / "whisper"
        if whisper_cache.is_dir():
            print("\n===== WHISPER MODEL FILES =====")
            for model_file in sorted(whisper_cache.glob("*.pt")):
                if model_file.is_file() and not model_file.is_symlink():
                    print(f"  {model_file.name}: {human_bytes(model_file.stat().st_size)} [cache có thể tải lại]")
        hf_cache = next((path for label, path, _ in self.locations() if label == "Hugging Face model cache"), None)
        if hf_cache and hf_cache.is_dir():
            print("\n===== HUGGING FACE REPOSITORIES =====")
            for repo_dir in sorted(hf_cache.glob("models--*")):
                if repo_dir.is_dir() and not repo_dir.is_symlink():
                    size, files = directory_size(repo_dir)
                    print(f"  {repo_dir.name}: {human_bytes(size)} ({files:,} file) [được bảo vệ]")

        stale_hours = float(self.disk_config.get("stale_temp_hours", 72))
        stale = stale_temp_candidates(self.temp_root(), stale_hours)
        print(f"\nThư mục tạm Whisper cũ hơn {stale_hours:g} giờ, không có tiến trình sử dụng: {len(stale)}")
        for path in stale:
            size, files = directory_size(path)
            print(f"  {path.name}: {human_bytes(size)} ({files:,} file)")
        print("\nModel cache, venv và file MP3/MP4/VTT không bị tự động xóa.")
        return 0

    @staticmethod
    def _ask(prompt: str) -> bool:
        try:
            answer = input(f"{prompt} [y/N] ").strip().lower()
        except EOFError:
            return False
        return answer in {"y", "yes", "c", "co", "có"}

    def clean(self) -> int:
        print("===== DISK MANAGER – DỌN DẸP AN TOÀN =====")
        whisper_cache = self.home / ".cache" / "whisper"
        if whisper_cache.is_dir():
            print("\n===== WHISPER MODEL FILES =====")
            for model_file in sorted(whisper_cache.glob("*.pt")):
                if model_file.is_file() and not model_file.is_symlink():
                    print(f"  {model_file.name}: {human_bytes(model_file.stat().st_size)} [cache có thể tải lại]")
        hf_cache = next((path for label, path, _ in self.locations() if label == "Hugging Face model cache"), None)
        if hf_cache and hf_cache.is_dir():
            print("\n===== HUGGING FACE REPOSITORIES =====")
            for repo_dir in sorted(hf_cache.glob("models--*")):
                if repo_dir.is_dir() and not repo_dir.is_symlink():
                    size, files = directory_size(repo_dir)
                    print(f"  {repo_dir.name}: {human_bytes(size)} ({files:,} file) [được bảo vệ]")

        stale_hours = float(self.disk_config.get("stale_temp_hours", 72))
        stale = stale_temp_candidates(self.temp_root(), stale_hours)
        stale_bytes = sum(directory_size(path)[0] for path in stale)
        print(f"\nFile tạm Whisper cũ hơn {stale_hours:g} giờ: {len(stale)} thư mục, {human_bytes(stale_bytes)}")
        print("Chỉ xóa thư mục tạm có tên Whisper do ứng dụng tạo, không có tiến trình sử dụng.")
        if stale and self._ask("Xóa các thư mục tạm cũ này?"):
            removed = safe_remove_stale_temp(stale, self.temp_root(), older_hours=stale_hours)
            print(f"[OK] Đã xóa {len(removed)}/{len(stale)} thư mục tạm.")
        elif not stale:
            print("[OK] Không có thư mục tạm cũ cần dọn.")

        pip_cache = Path(os.environ.get("PIP_CACHE_DIR", self.home / ".cache/pip")).expanduser()
        pip_size, _ = directory_size(pip_cache)
        print(f"\nPip cache: {human_bytes(pip_size)} tại {pip_cache}")
        print("Lưu ý: pip cache có thể được dùng chung bởi dự án Python khác; xóa chỉ giải phóng cache có thể tải lại.")
        if pip_size and self._ask("Xóa pip cache dùng chung của tài khoản này?"):
            python = self.project_dir / "whisperx-venv" / "bin" / "python"
            if not python.is_file():
                python = Path(sys.executable)
            try:
                result = subprocess.run([str(python), "-m", "pip", "cache", "purge"], check=False)
                if result.returncode != 0:
                    print("[WARN] pip không thể dọn cache.")
                else:
                    print("[OK] Pip cache đã được dọn.")
            except OSError as error:
                print(f"[WARN] Không chạy được pip cache purge: {error}")

        print("\n[GIỮ NGUYÊN] Model cache, venv, MP3, MP4, VTT, ASS và thư mục .whisper-stage.")
        return 0

    def check_merge_capacity(self, duration_seconds: float, temp_path: Path) -> int:
        if duration_seconds <= 0:
            print("[ERROR] Thời lượng ghép không hợp lệ.")
            return 2
        temp_path.mkdir(parents=True, exist_ok=True)
        per_hour = float(self.disk_config.get("flac_estimate_gb_per_hour", 0.55))
        reserve = float(self.disk_config.get("flac_reserve_gb", 0.5))
        required = int((reserve + duration_seconds / 3600 * per_hour) * (1024 ** 3))
        usage = shutil.disk_usage(temp_path)
        print(f"[DISK] Vùng tạm {temp_path}: còn {human_bytes(usage.free)}; "
              f"FLAC trung gian ước tính cần {human_bytes(required)}.")
        if usage.free >= required:
            print("[OK] Dung lượng dự kiến đủ để ghép âm thanh.")
            return 0
        print("[WARN] Dung lượng có thể không đủ; dừng mặc định để tránh đầy ổ.")
        if os.environ.get("WHISPER_ALLOW_LOW_DISK") == "1":
            print("[OVERRIDE] WHISPER_ALLOW_LOW_DISK=1 cho phép tiếp tục dù dung lượng thấp.")
            return 0
        if self._ask("Bạn đã kiểm tra ổ đĩa và vẫn muốn tiếp tục ghép âm thanh?"):
            return 0
        print("Đã hủy trước khi tạo FLAC. Có thể đổi WHISPER_TEMP_DIR sang phân vùng còn trống.")
        return 1

    def check_render_capacity(self, audio: Path, temp_path: Path, output_path: Path) -> int:
        ffprobe = shutil.which("ffprobe")
        if not ffprobe:
            print("[ERROR] Thiếu ffprobe; không thể ước tính dung lượng render.")
            return 2
        result = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(audio)],
            capture_output=True, text=True, check=False,
        )
        try:
            duration = float(result.stdout.strip())
        except ValueError:
            print("[ERROR] Không đọc được thời lượng âm thanh để kiểm tra dung lượng.")
            return 2
        if result.returncode != 0 or duration <= 0:
            print("[ERROR] Thời lượng âm thanh không hợp lệ.")
            return 2

        per_hour = float(self.disk_config.get("render_estimate_gb_per_hour", 0.35))
        reserve = float(self.disk_config.get("render_reserve_gb", 0.5))
        required = int((reserve + duration / 3600 * per_hour) * (1024 ** 3))
        targets = [("thư mục tạm", temp_path), ("thư mục video đầu ra", output_path)]
        checked_devices: set[int] = set()
        low: list[tuple[str, Path, int]] = []
        for label, path in targets:
            path.mkdir(parents=True, exist_ok=True)
            usage = shutil.disk_usage(path)
            device = path.stat().st_dev
            if device in checked_devices:
                continue
            checked_devices.add(device)
            print(f"[DISK] {label}: còn {human_bytes(usage.free)}; ước tính cần {human_bytes(required)}.")
            if usage.free < required:
                low.append((label, path, usage.free))
        if not low:
            print("[OK] Dung lượng dự kiến đủ cho bước dựng video.")
            return 0
        print("[WARN] Dung lượng có thể không đủ; dừng mặc định để tránh đầy ổ giữa lúc render.")
        if os.environ.get("WHISPER_ALLOW_LOW_DISK") == "1":
            print("[OVERRIDE] WHISPER_ALLOW_LOW_DISK=1 cho phép tiếp tục dù dung lượng thấp.")
            return 0
        if self._ask("Bạn đã kiểm tra ổ đĩa và vẫn muốn tiếp tục render?"):
            return 0
        print("Đã hủy trước khi render. Có thể đổi WHISPER_TEMP_DIR sang phân vùng còn trống.")
        return 1


def load_config(project_dir: Path) -> dict:
    try:
        return json.loads((project_dir / "setup" / "updater_config.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def main(argv: list[str] | None = None) -> int:
    project_dir = Path(__file__).resolve().parents[1]
    config = load_config(project_dir)
    parser = argparse.ArgumentParser(description="Whisper Video Maker disk inventory and safe cleanup")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--report", action="store_true", help="Báo cáo dung lượng, chỉ đọc")
    group.add_argument("--clean", action="store_true", help="Dọn file tạm cũ có xác nhận")
    group.add_argument("--check-render", nargs=3, metavar=("AUDIO", "TEMP_DIR", "OUTPUT_DIR"),
                       help="Kiểm tra dung lượng trước khi render")
    group.add_argument("--check-merge", nargs=2, metavar=("DURATION_SECONDS", "TEMP_DIR"),
                       help="Kiểm tra dung lượng trước khi tạo FLAC ghép nhiều file")
    args = parser.parse_args(argv)
    manager = DiskManager(project_dir, config)
    if args.report:
        return manager.report()
    if args.clean:
        return manager.clean()
    if args.check_render:
        audio, temp_path, output_path = map(Path, args.check_render)
        return manager.check_render_capacity(audio, temp_path, output_path)
    duration_text, temp_path = args.check_merge
    try:
        duration = float(duration_text)
    except ValueError:
        print("[ERROR] Thời lượng không hợp lệ.")
        return 2
    return manager.check_merge_capacity(duration, Path(temp_path))


if __name__ == "__main__":
    raise SystemExit(main())
