#!/usr/bin/env python3
"""Safe incremental updater for Whisper Video Maker releases.

Patch archives are intentionally small and only replace/add allow-listed project
files. They never delete files, touch model/media/venv/cache/user-state data, or
run code from the archive. Every replaced file is backed up for rollback.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

PROJECT_NAME = "Whisper Video Maker"
MANIFEST_NAME = "update-manifest.json"
VERSION_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)$")
ARCHIVE_RE = re.compile(r"^Whisper-v(0|[1-9]\d*)\.(0|[1-9]\d*)-(?:updater|update)\.zip$", re.IGNORECASE)
MAX_ARCHIVE_BYTES = 50 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED = 100 * 1024 * 1024
MAX_SINGLE_FILE = 25 * 1024 * 1024
RESERVE_BYTES = 16 * 1024 * 1024

PROTECTED_PARTS = {
    ".git", ".state", ".cache", "cache", "models", "venv", "whisperx-venv",
    "qwen-venv", "logs", "tmp", "temp", "downloads", "videos", "recovery",
}
PROTECTED_SUFFIXES = {
    ".mp3", ".mp4", ".m4a", ".wav", ".flac", ".ogg", ".vtt", ".srt", ".ass",
    ".pt", ".pth", ".bin", ".safetensors", ".onnx", ".zip", ".7z", ".gz",
}


class UpdateError(RuntimeError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_version(value: str) -> tuple[int, int]:
    if not isinstance(value, str) or not VERSION_RE.fullmatch(value):
        raise UpdateError(f"Phiên bản không hợp lệ: {value!r}; định dạng yêu cầu: MAJOR.MINOR")
    major, minor = value.split(".")
    return int(major), int(minor)


def read_version(project_dir: Path) -> str:
    version_file = project_dir / "VERSION"
    try:
        version = version_file.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise UpdateError(f"Không đọc được VERSION: {error}") from error
    parse_version(version)
    return version


def safe_relative_path(value: str) -> PurePosixPath:
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        raise UpdateError(f"Đường dẫn payload không an toàn: {value!r}")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise UpdateError(f"Đường dẫn payload không an toàn: {value!r}")
    if ":" in path.parts[0]:
        raise UpdateError(f"Đường dẫn payload không an toàn: {value!r}")
    lowered = {part.casefold() for part in path.parts}
    if lowered & PROTECTED_PARTS or path.name.casefold() == ".env":
        raise UpdateError(f"Bản cập nhật không được phép sửa vùng dữ liệu được bảo vệ: {value}")
    if path.suffix.casefold() in PROTECTED_SUFFIXES:
        raise UpdateError(f"Bản cập nhật không được phép chứa loại file dữ liệu: {value}")
    return path


def update_archives(downloads_dir: Path) -> list[Path]:
    if not downloads_dir.is_dir():
        return []
    files = [p for p in downloads_dir.iterdir() if p.is_file() and ARCHIVE_RE.fullmatch(p.name)]
    return sorted(files, key=lambda p: p.name.casefold())


def _zip_regular_file(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0xFFFF
    file_type = stat.S_IFMT(mode)
    return file_type in (0, stat.S_IFREG) and not stat.S_ISLNK(mode)


def inspect_archive(archive: Path, project_dir: Path) -> dict[str, Any]:
    if archive.is_symlink():
        raise UpdateError("Từ chối gói cập nhật là symlink; hãy tải ZIP thật vào Downloads.")
    if not archive.is_file():
        raise UpdateError(f"Không tìm thấy gói cập nhật: {archive}")
    if archive.stat().st_size > MAX_ARCHIVE_BYTES:
        raise UpdateError("Gói cập nhật lớn hơn giới hạn 50 MB.")

    try:
        with zipfile.ZipFile(archive, "r") as zf:
            infos = zf.infolist()
            names = [info.filename for info in infos]
            if len(names) != len(set(names)):
                raise UpdateError("ZIP chứa tên file trùng lặp.")
            if MANIFEST_NAME not in names:
                raise UpdateError(f"Thiếu {MANIFEST_NAME}.")
            total = 0
            for info in infos:
                if info.is_dir():
                    continue
                if not _zip_regular_file(info):
                    raise UpdateError(f"ZIP chứa loại file không được hỗ trợ: {info.filename}")
                if info.flag_bits & 0x1:
                    raise UpdateError("ZIP mã hóa không được hỗ trợ.")
                total += info.file_size
                if info.file_size > MAX_SINGLE_FILE:
                    raise UpdateError(f"File trong gói vượt quá 25 MB: {info.filename}")
            if total > MAX_TOTAL_UNCOMPRESSED:
                raise UpdateError("Tổng dữ liệu giải nén vượt quá 100 MB.")

            try:
                manifest = json.loads(zf.read(MANIFEST_NAME).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError, KeyError) as error:
                raise UpdateError(f"Manifest không hợp lệ: {error}") from error

            if not isinstance(manifest, dict) or manifest.get("format_version") != 1:
                raise UpdateError("Định dạng manifest không được hỗ trợ.")
            if manifest.get("project") != PROJECT_NAME:
                raise UpdateError("Gói cập nhật không dành cho Whisper Video Maker.")
            from_version = manifest.get("from_version")
            to_version = manifest.get("to_version")
            old_tuple = parse_version(from_version)
            new_tuple = parse_version(to_version)
            # Downgrades are valid releases too. Compatibility is still strict:
            # the manifest source must match the installed VERSION and every changed
            # file must match its recorded base SHA-256 before any write occurs.
            expected_names = {
                f"Whisper-v{to_version}-updater.zip",
                f"Whisper-v{to_version}-update.zip",  # legacy filename compatibility
            }
            if archive.name not in expected_names:
                raise UpdateError(
                    "Tên gói không khớp phiên bản đích trong manifest; "
                    f"tên hợp lệ: Whisper-v{to_version}-updater.zip"
                )

            entries = manifest.get("files")
            if not isinstance(entries, list) or not entries:
                raise UpdateError("Manifest không có danh sách file cập nhật.")

            listed_payloads: set[str] = set()
            clean_entries: list[dict[str, Any]] = []
            total_payload = 0
            for item in entries:
                if not isinstance(item, dict):
                    raise UpdateError("Mục file trong manifest không hợp lệ.")
                rel = safe_relative_path(item.get("path"))
                rel_text = rel.as_posix()
                payload_name = f"payload/{rel_text}"
                if payload_name in listed_payloads:
                    raise UpdateError(f"Manifest liệt kê file trùng: {rel_text}")
                listed_payloads.add(payload_name)
                if payload_name not in names:
                    raise UpdateError(f"Thiếu payload: {rel_text}")
                data = zf.read(payload_name)
                actual_hash = sha256_bytes(data)
                expected_hash = item.get("sha256")
                if not isinstance(expected_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
                    raise UpdateError(f"SHA-256 trong manifest không hợp lệ: {rel_text}")
                if actual_hash != expected_hash:
                    raise UpdateError(f"SHA-256 không khớp: {rel_text}")
                base_hash = item.get("base_sha256")
                if base_hash is not None and (not isinstance(base_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", base_hash)):
                    raise UpdateError(f"base_sha256 không hợp lệ: {rel_text}")
                mode = item.get("mode", "0644")
                if mode not in {"0644", "0755"}:
                    raise UpdateError(f"Quyền file không được hỗ trợ: {rel_text}")
                total_payload += len(data)
                clean_entries.append({
                    "path": rel_text,
                    "sha256": actual_hash,
                    "base_sha256": base_hash,
                    "mode": mode,
                    "size": len(data),
                })

            expected_names = {MANIFEST_NAME} | listed_payloads
            actual_names = {name for name in names if not name.endswith("/")}
            if actual_names != expected_names:
                extra = sorted(actual_names - expected_names)
                missing = sorted(expected_names - actual_names)
                raise UpdateError(f"ZIP có file ngoài manifest (extra={extra}, missing={missing}).")

            if "payload/VERSION" not in listed_payloads:
                raise UpdateError("Gói cập nhật bắt buộc phải chứa VERSION.")
            version_data = zf.read("payload/VERSION").decode("utf-8").strip()
            if version_data != to_version:
                raise UpdateError("Nội dung payload/VERSION không khớp to_version trong manifest.")

            current = read_version(project_dir)
            if current != from_version:
                raise UpdateError(
                    f"Không tương thích phiên bản: máy đang v{current}, gói yêu cầu v{from_version}."
                )

            existing_bytes = 0
            for item in clean_entries:
                target = project_dir.joinpath(*PurePosixPath(item["path"]).parts)
                # Resolve parent only: a leaf symlink must never be followed/replaced silently.
                target.parent.resolve().relative_to(project_dir.resolve())
                if target.is_symlink():
                    raise UpdateError(f"Từ chối ghi đè symlink: {item['path']}")
                if item["base_sha256"] is None:
                    if target.exists():
                        raise UpdateError(f"File mới đã tồn tại, không ghi đè dữ liệu địa phương: {item['path']}")
                else:
                    if not target.is_file():
                        raise UpdateError(f"Thiếu file nền của bản cập nhật: {item['path']}")
                    current_hash = sha256_file(target)
                    if current_hash != item["base_sha256"]:
                        raise UpdateError(
                            f"File đã bị chỉnh sửa so với bản nền; từ chối ghi đè: {item['path']}"
                        )
                    existing_bytes += target.stat().st_size

            required = total_payload + existing_bytes + RESERVE_BYTES
            free = shutil.disk_usage(project_dir).free
            if free < required:
                raise UpdateError(
                    f"Không đủ dung lượng để cập nhật an toàn: cần khoảng {required / 1024**2:.1f} MB, "
                    f"còn {free / 1024**2:.1f} MB."
                )

            return {
                "manifest": manifest,
                "files": clean_entries,
                "payload_bytes": total_payload,
                "current_version": current,
                "required_bytes": required,
            }
    except zipfile.BadZipFile as error:
        raise UpdateError(f"File ZIP bị hỏng: {error}") from error


def _atomic_write(target: Path, data: bytes, mode: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.update-", dir=target.parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        temp_path.chmod(int(mode, 8))
        os.replace(temp_path, target)
    finally:
        temp_path.unlink(missing_ok=True)


def apply_update(archive: Path, project_dir: Path, *, confirm: bool = True) -> bool:
    project_dir = project_dir.resolve()
    inspected = inspect_archive(archive, project_dir)
    manifest = inspected["manifest"]
    print("===== GÓI CẬP NHẬT =====")
    print(f"Phiên bản hiện tại: v{inspected['current_version']}")
    print(f"Phiên bản đích:     v{manifest['to_version']}")
    print(f"Số file thay đổi:    {len(inspected['files'])}")
    print(f"Dung lượng payload:  {inspected['payload_bytes'] / 1024:.1f} KB")
    print("[OK] Version, file nền và SHA-256 đều hợp lệ.")
    print("[OK] File dữ liệu, model, cache, venv và media được bảo vệ.")

    if confirm:
        try:
            answer = input("Áp dụng bản cập nhật này? [y/N] ").strip().lower()
        except EOFError:
            answer = ""
        if answer not in {"y", "yes", "c", "co", "có"}:
            print("Đã hủy cập nhật. Project không thay đổi.")
            return False

    backup_root = project_dir / ".state" / "updater" / "backups"
    backup_id = f"{manifest['from_version']}_to_{manifest['to_version']}_{uuid.uuid4().hex[:8]}"
    backup_dir = backup_root / backup_id
    staged_dir = project_dir / ".state" / "updater" / "staging" / uuid.uuid4().hex
    backup_dir.mkdir(parents=True, exist_ok=False)
    staged_dir.mkdir(parents=True, exist_ok=False)
    backup_entries: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []

    try:
        # Extract and verify all files before touching the working project.
        with zipfile.ZipFile(archive, "r") as zf:
            for item in inspected["files"]:
                data = zf.read(f"payload/{item['path']}")
                staged = staged_dir.joinpath(*PurePosixPath(item["path"]).parts)
                staged.parent.mkdir(parents=True, exist_ok=True)
                staged.write_bytes(data)
                if sha256_file(staged) != item["sha256"]:
                    raise UpdateError(f"File staging không khớp SHA-256: {item['path']}")

        for item in inspected["files"]:
            rel = PurePosixPath(item["path"])
            target = project_dir.joinpath(*rel.parts)
            backup_path = backup_dir.joinpath(*rel.parts)
            existed = target.is_file()
            if existed:
                backup_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, backup_path)
                if sha256_file(backup_path) != item["base_sha256"]:
                    raise UpdateError(f"File nền đổi trong lúc cập nhật: {item['path']}")
            backup_entries.append({
                "path": item["path"],
                "existed": existed,
                "base_sha256": item["base_sha256"],
                "mode": item["mode"],
            })

        backup_manifest = {
            "format_version": 1,
            "from_version": manifest["from_version"],
            "to_version": manifest["to_version"],
            "files": backup_entries,
        }
        (backup_dir / "rollback.json").write_text(
            json.dumps(backup_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

        for item in inspected["files"]:
            rel = PurePosixPath(item["path"])
            target = project_dir.joinpath(*rel.parts)
            staged = staged_dir.joinpath(*rel.parts)
            # Register before replacement so Ctrl+C in the narrow os.replace window
            # still causes the current file to be restored from its prepared backup.
            changed.append(item)
            _atomic_write(target, staged.read_bytes(), item["mode"])
            if sha256_file(target) != item["sha256"]:
                raise UpdateError(f"Xác minh sau khi ghi thất bại: {item['path']}")

        actual_version = read_version(project_dir)
        if actual_version != manifest["to_version"]:
            raise UpdateError("VERSION sau khi cập nhật không đúng phiên bản đích.")

        record = {
            "format_version": 1,
            "from_version": manifest["from_version"],
            "to_version": manifest["to_version"],
            "backup_dir": str(backup_dir.relative_to(project_dir)),
            "applied": True,
        }
        (project_dir / ".state" / "updater").mkdir(parents=True, exist_ok=True)
        record_path = project_dir / ".state" / "updater" / "last-update.json"
        record_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        print(f"[OK] Đã cập nhật Whisper lên v{actual_version}.")
        print(f"[OK] Bản sao khôi phục: {backup_dir.relative_to(project_dir)}")
        print("Đóng và mở lại Whisper để nạp mã nguồn phiên bản mới.")
        return True
    except BaseException as error:
        if isinstance(error, KeyboardInterrupt):
            error = UpdateError("Người dùng ngắt cập nhật bằng Ctrl+C.")
        print(f"[ERROR] Cập nhật thất bại: {error}", file=sys.stderr)
        rollback_errors: list[str] = []
        for item in reversed(changed):
            rel = PurePosixPath(item["path"])
            target = project_dir.joinpath(*rel.parts)
            backup = backup_dir.joinpath(*rel.parts)
            try:
                if backup.is_file():
                    _atomic_write(target, backup.read_bytes(), "0755" if os.access(backup, os.X_OK) else "0644")
                else:
                    target.unlink(missing_ok=True)
            except OSError as rollback_error:
                rollback_errors.append(f"{item['path']}: {rollback_error}")
        if rollback_errors:
            print("[CRITICAL] Rollback tự động có lỗi: " + "; ".join(rollback_errors), file=sys.stderr)
            print(f"Giữ bản sao tại: {backup_dir}", file=sys.stderr)
        else:
            print("[OK] Đã hoàn tác các file đã thay đổi.")
        return False
    finally:
        shutil.rmtree(staged_dir, ignore_errors=True)


def rollback_latest(project_dir: Path, *, confirm: bool = True) -> bool:
    project_dir = project_dir.resolve()
    state_dir = project_dir / ".state" / "updater"
    record_path = state_dir / "last-update.json"
    if not record_path.is_file():
        print("[INFO] Chưa có bản cập nhật nào để khôi phục.")
        return False
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
        backup_rel = PurePosixPath(str(record["backup_dir"]))
        if backup_rel.is_absolute() or any(part in {"", ".", ".."} for part in backup_rel.parts):
            raise UpdateError("Đường dẫn bản sao khôi phục không an toàn.")
        backup_dir = project_dir.joinpath(*backup_rel.parts).resolve()
        backup_root = (project_dir / ".state" / "updater" / "backups").resolve()
        if not backup_dir.is_relative_to(backup_root):
            raise UpdateError("Bản sao khôi phục nằm ngoài thư mục updater được phép.")
        backup_manifest = json.loads((backup_dir / "rollback.json").read_text(encoding="utf-8"))
        current = read_version(project_dir)
        if current != record.get("to_version"):
            raise UpdateError(
                f"Không thể rollback: project đang ở v{current}, bản ghi yêu cầu v{record.get('to_version')}."
            )
        print(f"Khôi phục v{record['from_version']} từ v{record['to_version']}.")
        if confirm:
            try:
                answer = input("Tiếp tục khôi phục? [y/N] ").strip().lower()
            except EOFError:
                answer = ""
            if answer not in {"y", "yes", "c", "co", "có"}:
                print("Đã hủy rollback.")
                return False

        # Save the current state for emergency recovery if rollback itself fails.
        emergency = state_dir / "rollback-emergency"
        if emergency.exists():
            shutil.rmtree(emergency)
        emergency.mkdir(parents=True)
        entries = backup_manifest["files"]
        try:
            for item in entries:
                rel = safe_relative_path(item["path"])
                current_file = project_dir.joinpath(*rel.parts)
                if current_file.is_file():
                    snap = emergency.joinpath(*rel.parts)
                    snap.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(current_file, snap)
            for item in entries:
                rel = safe_relative_path(item["path"])
                target = project_dir.joinpath(*rel.parts)
                if item["existed"]:
                    source = backup_dir.joinpath(*rel.parts)
                    if not source.is_file() or sha256_file(source) != item["base_sha256"]:
                        raise UpdateError(f"Bản sao khôi phục thiếu/hỏng: {item['path']}")
                    mode = "0755" if os.access(source, os.X_OK) else "0644"
                    _atomic_write(target, source.read_bytes(), mode)
                else:
                    target.unlink(missing_ok=True)
            if read_version(project_dir) != record["from_version"]:
                raise UpdateError("VERSION sau rollback không đúng.")
        except Exception:
            for item in entries:
                rel = safe_relative_path(item["path"])
                target = project_dir.joinpath(*rel.parts)
                snap = emergency.joinpath(*rel.parts)
                if snap.is_file():
                    _atomic_write(target, snap.read_bytes(), "0755" if os.access(snap, os.X_OK) else "0644")
            shutil.rmtree(emergency, ignore_errors=True)
            raise
        shutil.rmtree(emergency, ignore_errors=True)
        record["applied"] = False
        record["rolled_back"] = True
        record_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        print(f"[OK] Đã khôi phục về v{record['from_version']}.")
        print("Đóng và mở lại Whisper để nạp mã nguồn phiên bản đã khôi phục.")
        return True
    except (OSError, KeyError, ValueError, json.JSONDecodeError, UpdateError) as error:
        print(f"[ERROR] Không thể rollback: {error}", file=sys.stderr)
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Whisper Video Maker incremental updater")
    parser.add_argument("action", choices=("list", "apply", "rollback"))
    parser.add_argument("archive", nargs="?", help="Patch ZIP to apply")
    parser.add_argument("--project", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--downloads", type=Path, default=Path.home() / "Downloads")
    parser.add_argument("--no-confirm", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    project_dir = args.project.resolve()

    if args.action == "list":
        current = read_version(project_dir)
        print(f"Phiên bản hiện tại: v{current}")
        candidates = update_archives(args.downloads)
        if not candidates:
            print(f"Không tìm thấy Whisper-vX.Y-update.zip trong {args.downloads}")
            return 0
        for index, path in enumerate(candidates, 1):
            print(f"{index}) {path.name}")
        return 0

    if args.action == "rollback":
        return 0 if rollback_latest(project_dir, confirm=not args.no_confirm) else 1

    if not args.archive:
        parser.error("apply cần đường dẫn patch ZIP")
    archive = Path(args.archive).expanduser()
    if not archive.is_absolute():
        archive = Path.cwd() / archive
    archive = Path(os.path.abspath(archive))
    try:
        return 0 if apply_update(archive, project_dir, confirm=not args.no_confirm) else 1
    except (UpdateError, OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        return 2
    finally:
        # User preference: consume the selected downloaded update archive on every
        # apply attempt, whether it is valid, rejected, cancelled, or successful.
        try:
            archive.unlink(missing_ok=True)
            print(f"[CLEANUP] Đã xóa gói cập nhật đã chọn: {archive.name}")
        except OSError as error:
            print(f"[WARN] Không xóa được ZIP cập nhật: {error}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
