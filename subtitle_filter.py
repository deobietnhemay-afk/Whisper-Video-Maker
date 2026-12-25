#!/usr/bin/env python3
import sys
from pathlib import Path
import subtitle_pipeline as pipeline

def main():
    if len(sys.argv) != 3:
        print("Cách dùng: subtitle_filter.py input.vtt output.vtt")
        return 2

    source = Path(sys.argv[1])
    target = Path(sys.argv[2])

    if not source.is_file():
        print("[ERROR] Không tìm thấy VTT:", source)
        return 1

    cues = pipeline.parse_vtt(source)
    kept = []
    removed = []

    for cue in cues:
        text = pipeline.clean_text(cue["text"])

        if text:
            item = cue.copy()
            item["text"] = text
            kept.append(item)
        else:
            removed.append(cue["text"])

    # Remove only exact/normalized duplicate text occupying nearly the same
    # timestamp window. Repeated lyrics at later times remain untouched.
    kept, duplicate_removed = pipeline.deduplicate_overlapping_cues(kept)

    # Luôn ghi VTT hợp lệ, kể cả khi mọi đoạn đều bị lọc.
    # Các bước sau đã hỗ trợ VTT rỗng và có thể dựng video không có chữ.
    pipeline.write_vtt(kept, target)

    print("Số đoạn phụ đề ban đầu:", len(cues))
    print("Số đoạn phụ đề bị lọc:", len(removed))
    print("Số đoạn trùng nội dung và thời gian bị bỏ:", duplicate_removed)
    print("Số đoạn phụ đề được giữ:", len(kept))

    if not kept:
        print("[OK] Không còn nội dung phụ đề; đã tạo VTT rỗng.")

    for text in removed[:15]:
        print("[ĐÃ LỌC]", text)

    print("[OK] VTT:", target)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
