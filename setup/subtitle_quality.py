#!/usr/bin/env python3
"""Structural subtitle quality gate; warnings do not rewrite subtitle text."""
from __future__ import annotations
import argparse
import re
import subprocess
from pathlib import Path

TIME = re.compile(r"^\s*((?:\d+:)?\d{2}:\d{2}[.,]\d{3})\s+-->\s+((?:\d+:)?\d{2}:\d{2}[.,]\d{3})")


def parse_time(value: str) -> float:
    parts = value.replace(",", ".").split(":")
    if len(parts) == 3:
        h, m, s = parts
    else:
        h, m, s = 0, parts[0], parts[1]
    return int(h) * 3600 + int(m) * 60 + float(s)


def parse_cues(path: Path) -> tuple[list[tuple[float, float, str]], int]:
    cues = []
    malformed = 0
    lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    i = 0
    while i < len(lines):
        match = TIME.match(lines[i])
        if not match:
            i += 1
            continue
        try:
            start, end = parse_time(match.group(1)), parse_time(match.group(2))
        except (ValueError, IndexError):
            malformed += 1
            i += 1
            continue
        i += 1
        text = []
        while i < len(lines) and lines[i].strip():
            text.append(lines[i].strip())
            i += 1
        clean = re.sub(r"<[^>]*>", "", " ".join(text)).strip()
        if end <= start or not clean:
            malformed += 1
        else:
            cues.append((start, end, clean))
        i += 1
    return cues, malformed


def audio_duration(audio: Path | None) -> float | None:
    if audio is None:
        return None
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(audio)],
        capture_output=True, text=True, check=False, timeout=30,
    )
    try:
        return float(result.stdout.strip()) if result.returncode == 0 else None
    except ValueError:
        return None


def inspect(path: Path, audio: Path | None = None) -> tuple[int, list[str]]:
    cues, malformed = parse_cues(path)
    cues.sort(key=lambda cue: (cue[0], cue[1]))
    issues: list[str] = []
    if malformed:
        issues.append(f"{malformed} cue rỗng hoặc timestamp không hợp lệ")
    if not cues:
        issues.append("Không có cue phụ đề hợp lệ")
    short = sum(1 for a, b, _ in cues if b - a < 0.18)
    long = sum(1 for a, b, _ in cues if b - a > 10.0)
    huge = sum(1 for _, _, text in cues if len(text) > 110)
    overlaps = sum(1 for prev, curr in zip(cues, cues[1:]) if curr[0] < prev[1] - 0.08)
    exact_dupes = sum(1 for prev, curr in zip(cues, cues[1:])
                      if curr[2].casefold() == prev[2].casefold() and curr[0] < prev[1] + 0.05)
    if short:
        issues.append(f"{short} cue ngắn hơn 0,18 giây")
    if long:
        issues.append(f"{long} cue dài hơn 10 giây")
    if huge:
        issues.append(f"{huge} cue dài hơn 110 ký tự")
    if overlaps:
        issues.append(f"{overlaps} cặp cue chồng thời gian")
    if exact_dupes:
        issues.append(f"{exact_dupes} cặp cue trùng chữ ở thời điểm gần nhau")
    duration = audio_duration(audio)
    if duration is not None and cues and max(c[1] for c in cues) > duration + 1.0:
        issues.append(f"Timestamp cuối vượt thời lượng audio ({duration:.2f}s)")
    return (2 if malformed else 0), issues


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("vtt", type=Path)
    p.add_argument("--audio", type=Path)
    args = p.parse_args()
    if not args.vtt.is_file():
        print("[QUALITY:ERROR] Không tìm thấy VTT.")
        return 2
    code, issues = inspect(args.vtt, args.audio)
    if code == 2:
        print("[QUALITY:ERROR] VTT có lỗi cấu trúc; không tiếp tục render.")
        for issue in issues:
            print(" -", issue)
        return 2
    if issues:
        print("[QUALITY:WARN] Cần kiểm tra các điểm sau (không tự sửa nội dung):")
        for issue in issues:
            print(" -", issue)
    else:
        print("[QUALITY:OK] Không phát hiện vấn đề cấu trúc cơ bản.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
