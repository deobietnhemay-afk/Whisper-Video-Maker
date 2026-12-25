#!/usr/bin/env python3
import re
import shutil
import subprocess
import sys
import unicodedata
from functools import lru_cache
from pathlib import Path


TIME_RE = re.compile(
    r"^\s*((?:\d+:)?\d{2}:\d{2}[.,]\d{3})\s+-->\s+"
    r"((?:\d+:)?\d{2}:\d{2}[.,]\d{3})(?:\s+.*)?$"
)

# 1920x1080 ASS canvas. Leave a safe area at both sides so subtitles do not
# touch or get clipped by the video frame/player overscan.
PLAY_RES_X = 1920
PLAY_RES_Y = 1080
SAFE_MARGIN_L = 120
SAFE_MARGIN_R = 120
MAX_TEXT_WIDTH = PLAY_RES_X - SAFE_MARGIN_L - SAFE_MARGIN_R
BASE_FONT_SIZE = 48       # slightly smaller than the previous 52 px
MIN_FONT_SIZE = 36        # never shrink below this; use ... for extreme lines
BASE_SCALE_X = 100        # previous 108% made long lines overflow sooner
ELLIPSIS = "..."


def parse_time(value):
    value = value.replace(",", ".")
    parts = value.split(":")

    if len(parts) == 3:
        hours, minutes, seconds = parts
    else:
        hours = 0
        minutes, seconds = parts

    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def ass_time(seconds):
    centiseconds = round(max(0, seconds) * 100)
    hours = centiseconds // 360000
    centiseconds %= 360000
    minutes = centiseconds // 6000
    centiseconds %= 6000
    secs = centiseconds // 100
    return f"{hours}:{minutes:02}:{secs:02}.{centiseconds % 100:02}"


def one_line(text):
    """Collapse actual and ASS-style line breaks to spaces."""
    text = str(text).replace("\r", " ").replace("\n", " ")
    text = re.sub(r"\\[Nn]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


@lru_cache(maxsize=1)
def _font_path():
    """Find the configured DejaVu Sans Bold font without requiring fc-match."""
    fc_match = shutil.which("fc-match")
    if fc_match:
        try:
            result = subprocess.run(
                [fc_match, "-f", "%{file}", "DejaVu Sans:style=Bold"],
                capture_output=True,
                text=True,
                check=False,
                timeout=3,
            )
            candidate = result.stdout.strip()
            if result.returncode == 0 and candidate and Path(candidate).is_file():
                return candidate
        except (OSError, subprocess.SubprocessError):
            pass

    candidates = (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    )
    return next((p for p in candidates if Path(p).is_file()), None)


@lru_cache(maxsize=256)
def _pillow_font(size):
    """Return a Pillow font when available; Pillow is optional at runtime."""
    font_path = _font_path()
    if not font_path:
        return None
    try:
        from PIL import ImageFont
        return ImageFont.truetype(font_path, size=size)
    except (ImportError, OSError, ValueError):
        return None


def _fallback_text_width(text, size):
    """Conservative DejaVu-like width estimate when Pillow is unavailable."""
    units = 0.0
    narrow = set("ilI.,'`:;!|´’‘")
    wide = set("MW@%&ЖШЩЖ")
    for char in text:
        if unicodedata.combining(char):
            continue
        if char.isspace():
            units += 0.34
        elif char in narrow:
            units += 0.30
        elif char in wide:
            units += 0.88
        elif char.isupper():
            units += 0.69
        elif char.isdigit():
            units += 0.57
        else:
            units += 0.59
    return units * size * 1.06


def measure_text_width(text, size):
    """Measure text with the same DejaVu Sans Bold face used by ASS."""
    font = _pillow_font(int(size))
    if font is not None:
        try:
            width = float(font.getlength(text))
        except AttributeError:
            box = font.getbbox(text)
            width = float(box[2] - box[0])
        # Small safety allowance for renderer/measurement differences.
        return width * 1.025
    return _fallback_text_width(text, int(size))


def fit_single_line(text, max_width=None):
    """Fit a subtitle to one safe line; shrink first, then append ... if needed.

    Returns (display_text, font_size, was_truncated).
    The source VTT is never modified; only the ASS display text is shortened
    for extremely long cues that still cannot fit at MIN_FONT_SIZE.
    """
    text = one_line(text)
    limit = MAX_TEXT_WIDTH if max_width is None else int(max_width)
    if not text:
        return "", BASE_FONT_SIZE, False

    for size in range(BASE_FONT_SIZE, MIN_FONT_SIZE - 1, -1):
        if measure_text_width(text, size) <= limit:
            return text, size, False

    # At the minimum readable size, retain the longest whole-word prefix that
    # fits and indicate the hidden tail with three dots.
    low, high = 0, len(text)
    best = ELLIPSIS
    while low <= high:
        mid = (low + high) // 2
        candidate = text[:mid].rstrip() + ELLIPSIS
        if measure_text_width(candidate, MIN_FONT_SIZE) <= limit:
            best = candidate
            low = mid + 1
        else:
            high = mid - 1

    # Prefer ending on a word boundary, provided the ellipsized text still fits.
    if best != ELLIPSIS and not best.endswith(ELLIPSIS):
        best += ELLIPSIS
    if best.endswith(ELLIPSIS):
        prefix = best[:-len(ELLIPSIS)].rstrip()
        boundary = prefix.rfind(" ")
        if boundary > 0:
            word_candidate = prefix[:boundary].rstrip() + ELLIPSIS
            if measure_text_width(word_candidate, MIN_FONT_SIZE) <= limit:
                best = word_candidate

    return best, MIN_FONT_SIZE, best != text


def read_cues(path):
    content = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    cues = []

    for block in re.split(r"\n\s*\n", content):
        lines = block.strip().splitlines()
        for index, line in enumerate(lines):
            match = TIME_RE.match(line.strip())
            if not match:
                continue
            start = parse_time(match.group(1))
            end = parse_time(match.group(2))
            text = one_line(" ".join(lines[index + 1:]))
            text = re.sub(r"<[^>]*>", "", text)
            text = one_line(text)
            if text and end > start:
                cues.append((start, end, text))
            break

    return sorted(cues, key=lambda item: item[0])


def build_ass(cues, width=1920, height=1080):
    global PLAY_RES_X, PLAY_RES_Y, SAFE_MARGIN_L, SAFE_MARGIN_R, MAX_TEXT_WIDTH
    width, height = int(width), int(height)
    if not (320 <= width <= 7680 and 320 <= height <= 7680):
        raise ValueError("Độ phân giải export ngoài giới hạn an toàn.")
    PLAY_RES_X, PLAY_RES_Y = width, height
    SAFE_MARGIN_L = SAFE_MARGIN_R = max(40, round(width * 0.0625))
    MAX_TEXT_WIDTH = width - SAFE_MARGIN_L - SAFE_MARGIN_R
    margin_v = max(50, round(height * 0.0833))
    header = f"""[Script Info]
Title: Whisper Video Maker
ScriptType: v4.00+
WrapStyle: 2
ScaledBorderAndShadow: yes
PlayResX: {width}
PlayResY: {height}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,48,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,1.2,0,2,{SAFE_MARGIN_L},{SAFE_MARGIN_R},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    lines = [header]
    last_end = 0.0
    shrunk_count = 0
    truncated_count = 0

    for start, end, original_text in cues:
        start = max(float(start), last_end)
        end = float(end)
        if end <= start:
            continue

        text, font_size, truncated = fit_single_line(original_text, MAX_TEXT_WIDTH)
        if not text:
            continue
        if font_size < BASE_FONT_SIZE:
            shrunk_count += 1
        if truncated:
            truncated_count += 1

        text = text.replace("{", r"\{").replace("}", r"\}")
        if font_size != BASE_FONT_SIZE:
            text = rf"{{\fs{font_size}}}" + text
        lines.append(
            "Dialogue: 0,"
            + ass_time(start) + ","
            + ass_time(end)
            + ",Default,,0,0,0,,"
            + text
        )
        last_end = end

    # Attach counts for main() without changing the public build_ass return type.
    build_ass.last_shrunk_count = shrunk_count
    build_ass.last_truncated_count = truncated_count
    return "\n".join(lines) + "\n"


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Chuyển VTT sang ASS một dòng, tự fit chiều rộng.")
    parser.add_argument("input_vtt", type=Path)
    parser.add_argument("output_ass", type=Path)
    parser.add_argument("--resolution", default="1920x1080")
    args = parser.parse_args()
    try:
        width_text, height_text = args.resolution.lower().split("x", 1)
        width, height = int(width_text), int(height_text)
    except (ValueError, AttributeError):
        print("[ERROR] Resolution phải có dạng WIDTHxHEIGHT, ví dụ 1080x1920.")
        return 2

    source = args.input_vtt
    target = args.output_ass

    if not source.is_file():
        print("[ERROR] Không tìm thấy VTT:", source)
        return 1

    cues = read_cues(source)
    ass_text = build_ass(cues, width=width, height=height)

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(ass_text, encoding="utf-8")

    print("[OK] Chuyển VTT sang ASS.")
    print("Số cụm phụ đề:", len(cues))
    print(f"Kiểu hiển thị: một dòng, không tràn khung ({width}x{height}).")
    print(f"Font: DejaVu Sans Bold, cỡ cơ bản {BASE_FONT_SIZE}px, tự thu nhỏ đến {MIN_FONT_SIZE}px.")
    print("Số câu được thu nhỏ:", getattr(build_ass, "last_shrunk_count", 0))
    print("Số câu rút gọn bằng ...:", getattr(build_ass, "last_truncated_count", 0))
    return 0


if __name__ == "__main__":
    sys.exit(main())
