#!/usr/bin/env python3
"""Build a small, base-version-checked update ZIP from two project folders.

Example:
  python3 tools/build_update.py --from-dir ./release-v3.1 --to-dir ./work-v3.2 \
      --files VERSION video-maker.sh setup/project_updater.py --output ~/Downloads

The file list is explicit by design: never package the whole project or user data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "setup"))
from project_updater import (  # noqa: E402
    MANIFEST_NAME, PROJECT_NAME, PROTECTED_PARTS, PROTECTED_SUFFIXES,
    parse_version, safe_relative_path,
)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_version(root: Path) -> str:
    value = (root / "VERSION").read_text(encoding="utf-8").strip()
    parse_version(value)
    return value


def build(from_dir: Path, to_dir: Path, files: list[str], output_dir: Path) -> Path:
    from_dir = from_dir.resolve()
    to_dir = to_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    old_version = read_version(from_dir)
    new_version = read_version(to_dir)
    if parse_version(new_version) == parse_version(old_version):
        raise ValueError("to-version phải khác from-version; có thể nâng cấp hoặc quay về bản cũ.")
    if "VERSION" not in files:
        raise ValueError("Danh sách --files bắt buộc phải chứa VERSION.")
    entries = []
    payload = []
    seen = set()
    for raw in files:
        rel = safe_relative_path(raw)
        key = rel.as_posix()
        if key in seen:
            raise ValueError(f"File được liệt kê trùng: {key}")
        seen.add(key)
        target = to_dir.joinpath(*rel.parts)
        if not target.is_file() or target.is_symlink():
            raise ValueError(f"Thiếu file trong to-dir hoặc là symlink: {key}")
        data = target.read_bytes()
        base = from_dir.joinpath(*rel.parts)
        base_hash = digest(base.read_bytes()) if base.is_file() else None
        if key == "VERSION" and data.decode("utf-8").strip() != new_version:
            raise ValueError("VERSION trong to-dir không khớp phiên bản đích.")
        entries.append({
            "path": key,
            "base_sha256": base_hash,
            "sha256": digest(data),
            "mode": "0755" if target.stat().st_mode & 0o111 else "0644",
        })
        payload.append((f"payload/{key}", data))
    manifest = {
        "format_version": 1,
        "project": PROJECT_NAME,
        "from_version": old_version,
        "to_version": new_version,
        "notes": f"Incremental update v{old_version} -> v{new_version}",
        "files": entries,
    }
    output = output_dir / f"Whisper-v{new_version}-updater.zip"
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zf.writestr(MANIFEST_NAME, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
        for name, data in payload:
            zf.writestr(name, data)
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a version-to-version Whisper update ZIP")
    parser.add_argument("--from-dir", required=True, type=Path, help="Clean source release directory")
    parser.add_argument("--to-dir", required=True, type=Path, help="Updated project directory")
    parser.add_argument("--files", nargs="+", required=True, help="Explicit relative paths to include; include VERSION")
    parser.add_argument("--output", type=Path, default=Path.home() / "Downloads")
    args = parser.parse_args()
    try:
        result = build(args.from_dir, args.to_dir, args.files, args.output)
    except (OSError, ValueError) as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        return 2
    print(f"[OK] Đã tạo gói cập nhật: {result}")
    print("Chỉ chứa các file được liệt kê; không kèm venv, model, cache hoặc media.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
