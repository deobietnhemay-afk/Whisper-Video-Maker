#!/usr/bin/env python3
"""Find exact-file or decoded-audio duplicates. Never deletes or changes media."""
from __future__ import annotations
import argparse
import hashlib
import json
import subprocess
from collections import defaultdict
from pathlib import Path

EXTS = {".mp3", ".wav", ".flac", ".m4a", ".ogg", ".opus", ".aac"}
ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / ".state" / "audio-fingerprints.json"


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha_audio(path: Path) -> str:
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-vn",
           "-ac", "1", "-ar", "8000", "-f", "s16le", "pipe:1"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    digest = hashlib.sha256()
    assert proc.stdout is not None
    while True:
        chunk = proc.stdout.read(1024 * 1024)
        if not chunk:
            break
        digest.update(chunk)
    stderr = proc.stderr.read() if proc.stderr else b""
    code = proc.wait()
    if code != 0:
        raise RuntimeError(stderr.decode("utf-8", "replace")[-500:])
    return digest.hexdigest()


def scan(dirs: list[Path], acoustic: bool = False) -> int:
    files = sorted({p.resolve() for d in dirs if d.is_dir() for p in d.iterdir()
                    if p.is_file() and p.suffix.lower() in EXTS})
    if not files:
        print("[INFO] Không tìm thấy file audio trong các thư mục đã chọn.")
        return 0
    print(f"Tìm thấy {len(files)} file audio.")
    groups: dict[str, list[Path]] = defaultdict(list)
    failed = 0
    for index, path in enumerate(files, 1):
        print(f"[{index}/{len(files)}] {path.name}")
        try:
            digest = sha_audio(path) if acoustic else sha_file(path)
            groups[digest].append(path)
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            failed += 1
            print(f"  [WARN] Không fingerprint được: {exc}")
    duplicates = [group for group in groups.values() if len(group) > 1]
    print("\n===== KẾT QUẢ AUDIO FINGERPRINT =====")
    print("Phương pháp:", "decoded PCM (có thể chậm, phát hiện bản audio giống nhau khác container)" if acoustic else "SHA-256 file (nhanh, chỉ phát hiện file giống hệt)")
    print("Nhóm trùng:", len(duplicates), " | File không đọc được:", failed)
    for number, group in enumerate(duplicates, 1):
        print(f"\nNhóm {number}:")
        for path in group:
            print(" -", path)
    print("[SAFE] Chỉ báo cáo; không xóa, đổi tên hoặc di chuyển file.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser()
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--quick", action="store_true", help="SHA-256 file, nhanh")
    mode.add_argument("--acoustic", action="store_true", help="Hash PCM sau giải mã, chậm hơn")
    p.add_argument("--scan", nargs="+", type=Path, required=True)
    args = p.parse_args()
    return scan(args.scan, acoustic=args.acoustic)

if __name__ == "__main__":
    raise SystemExit(main())
