#!/usr/bin/env python3
"""Build a short, low-storage preview input before transcription/alignment."""
from __future__ import annotations
import argparse
import subprocess
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from subtitle_quality import parse_cues


def clip_cues(cues: list[tuple[float, float, str]], seconds: float) -> list[tuple[float, float, str]]:
    clipped = []
    for start, end, text in cues:
        if start >= seconds:
            continue
        clipped_start = max(0.0, start)
        clipped_end = min(float(seconds), end)
        if clipped_end > clipped_start:
            clipped.append((clipped_start, clipped_end, text))
    return clipped


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("audio", type=Path)
    p.add_argument("vtt", type=Path)
    p.add_argument("preview_audio", type=Path)
    p.add_argument("preview_vtt", type=Path)
    p.add_argument("--seconds", type=int, default=30)
    args = p.parse_args()
    if not args.audio.is_file() or not args.vtt.is_file() or not 10 <= args.seconds <= 180:
        print("[ERROR] Preview input hoặc thời lượng không hợp lệ.")
        return 2
    args.preview_audio.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-nostdin", "-y",
           "-i", str(args.audio), "-t", str(args.seconds), "-map", "0:a:0", "-vn",
           "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(args.preview_audio)]
    try:
        subprocess.run(cmd, check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"[ERROR] Không tạo được preview audio: {exc}")
        return 1
    cues, malformed = parse_cues(args.vtt)
    if malformed:
        print(f"[WARN] VTT có {malformed} cue không hợp lệ; bỏ qua trong preview.")
    clipped = clip_cues(cues, args.seconds)
    def stamp(value: float) -> str:
        ms = round(value * 1000)
        h, rem = divmod(ms, 3_600_000)
        m, rem = divmod(rem, 60_000)
        sec, milli = divmod(rem, 1000)
        return f"{h:02}:{m:02}:{sec:02}.{milli:03}"
    rows = ["WEBVTT", ""]
    for start, end, text in clipped:
        if end <= start:
            continue
        rows.extend([f"{stamp(start)} --> {stamp(end)}", text, ""])
    args.preview_vtt.write_text("\n".join(rows), encoding="utf-8")
    if not args.preview_audio.is_file() or args.preview_audio.stat().st_size == 0:
        print("[ERROR] Preview audio rỗng.")
        return 1
    print(f"[OK] Preview input: {len(clipped)} cue, tối đa {args.seconds} giây.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
