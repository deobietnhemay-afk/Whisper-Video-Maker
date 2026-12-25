#!/usr/bin/env python3
"""Small dependency-free, numbered-page viewer for the Vietnamese user guide."""
from __future__ import annotations

import os
import shutil
import sys
import textwrap
from pathlib import Path
from typing import TextIO


def wrap_guide(text: str, width: int) -> list[str]:
    """Wrap each source line without merging paragraphs or list items."""
    width = max(30, width)
    result: list[str] = []
    for raw in text.splitlines():
        if not raw.strip():
            result.append("")
            continue
        leading = raw[: len(raw) - len(raw.lstrip())]
        wrapped = textwrap.wrap(
            raw,
            width=width,
            expand_tabs=True,
            replace_whitespace=False,
            drop_whitespace=True,
            break_long_words=True,
            break_on_hyphens=False,
            subsequent_indent=leading + "  ",
        )
        result.extend(wrapped or [""])
    return result or ["(Hướng dẫn đang trống)"]


def paginate_guide(text: str, width: int, height: int) -> list[list[str]]:
    """Return pages sized to the current terminal, reserving rows for header/footer."""
    page_height = max(1, height - 8)
    lines = wrap_guide(text, max(30, width - 2))
    return [lines[i : i + page_height] for i in range(0, len(lines), page_height)] or [[]]


def view_guide(
    text: str,
    *,
    width: int = 100,
    height: int = 24,
    input_stream: TextIO | None = None,
    output_stream: TextIO | None = None,
    clear_screen: bool = False,
) -> int:
    """Display numbered pages. 2=next, 1=previous, 0/Q=return to main menu."""
    input_stream = input_stream or sys.stdin
    output_stream = output_stream or sys.stdout
    pages = paginate_guide(text, width, height)
    page_index = 0
    notice = ""

    while True:
        if clear_screen:
            output_stream.write("\033[2J\033[H")
        output_stream.write("=" * min(max(30, width), 72) + "\n")
        output_stream.write("HƯỚNG DẪN SỬ DỤNG WHISPER VIDEO MAKER\n")
        output_stream.write("=" * min(max(30, width), 72) + "\n\n")
        if notice:
            output_stream.write(notice + "\n\n")
            notice = ""
        for line in pages[page_index]:
            output_stream.write(line + "\n")
        output_stream.write("\n" + "-" * min(max(30, width), 72) + "\n")
        output_stream.write(f"TRANG {page_index + 1}/{len(pages)}\n")

        controls: list[str] = []
        if page_index > 0:
            controls.append("1 = Trang trước")
        if page_index < len(pages) - 1:
            controls.append("2 = Trang tiếp")
        controls.append("0/Q = Về menu chính")
        output_stream.write(" | ".join(controls) + "\n")
        output_stream.flush()

        choice = input_stream.readline()
        if choice == "":
            return 0
        choice = choice.strip().lower()
        if choice in {"0", "q", "quit", "menu"}:
            return 0
        if choice == "2":
            if page_index < len(pages) - 1:
                page_index += 1
            else:
                notice = "Bạn đang ở trang cuối. Nhập 1 để quay lại hoặc 0 để về menu."
        elif choice == "1":
            if page_index > 0:
                page_index -= 1
            else:
                notice = "Bạn đang ở trang đầu. Nhập 2 để sang trang tiếp hoặc 0 để về menu."
        else:
            notice = "Lựa chọn không hợp lệ. Nhập 1, 2 hoặc 0."


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 1:
        print("Cách dùng: guide_viewer.py <file-huong-dan>", file=sys.stderr)
        return 2
    guide_path = Path(args[0])
    try:
        text = guide_path.read_text(encoding="utf-8")
    except OSError as error:
        print(f"[ERROR] Không đọc được hướng dẫn: {error}", file=sys.stderr)
        return 1

    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        sys.stdout.write(text)
        return 0

    terminal = shutil.get_terminal_size(fallback=(100, 24))
    return view_guide(
        text,
        width=terminal.columns,
        height=terminal.lines,
        clear_screen=True,
    )


if __name__ == "__main__":
    raise SystemExit(main())
