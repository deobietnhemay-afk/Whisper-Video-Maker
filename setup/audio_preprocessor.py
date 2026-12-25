#!/usr/bin/env python3
"""Optional FFmpeg preprocessing for ASR/alignment only; source audio is untouched."""
from __future__ import annotations
import argparse
import shutil
import subprocess
from pathlib import Path


def build_command(source: Path, target: Path, preset: str = "normalize") -> list[str]:
    if preset not in {"normalize", "denoise"}:
        raise ValueError(f"Preset không hợp lệ: {preset}")
    filters = "loudnorm=I=-18:TP=-1.5:LRA=11"
    if preset == "denoise":
        filters = "highpass=f=70,lowpass=f=12000,afftdn=nf=-22," + filters
    return [
        "ffmpeg", "-hide_banner", "-loglevel", "warning", "-nostdin", "-y",
        "-i", str(source), "-vn", "-af", filters,
        "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(target),
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="Tạo audio tạm 16 kHz mono cho bước căn chỉnh")
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--preset", choices=("normalize", "denoise"), default="normalize")
    args = parser.parse_args()
    if not args.source.is_file():
        print(f"[ERROR] Không tìm thấy audio: {args.source}")
        return 2
    if not shutil.which("ffmpeg"):
        print("[ERROR] Thiếu FFmpeg.")
        return 2
    args.target.parent.mkdir(parents=True, exist_ok=True)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(args.source)],
        capture_output=True, text=True, check=False, timeout=30,
    )
    try:
        duration = float(probe.stdout.strip())
    except ValueError:
        print("[ERROR] Không ước tính được dung lượng audio tạm.")
        return 1
    required = int(duration * 32000 * 1.2 + 64 * 1024 * 1024)
    free = shutil.disk_usage(args.target.parent).free
    print(f"[DISK] Audio tạm 16 kHz mono cần khoảng {required / (1024**2):.1f} MiB; còn {free / (1024**2):.1f} MiB.")
    if free < required:
        print("[BLOCKED] Không đủ dung lượng cho audio đã tiền xử lý. Tắt Audio Preprocessor hoặc đổi WHISPER_TEMP_DIR.")
        return 1
    command = build_command(args.source.resolve(), args.target.resolve(), args.preset)
    print(f"[AUDIO] Preset: {args.preset}; tạo bản mono 16 kHz chỉ dùng cho WhisperX.")
    try:
        subprocess.run(command, check=True)
    except subprocess.CalledProcessError as exc:
        print(f"[ERROR] FFmpeg preprocessing thất bại: {exc.returncode}")
        return exc.returncode or 1
    if not args.target.is_file() or args.target.stat().st_size == 0:
        print("[ERROR] Audio đã xử lý không hợp lệ.")
        return 1
    print(f"[OK] Audio căn chỉnh: {args.target}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
