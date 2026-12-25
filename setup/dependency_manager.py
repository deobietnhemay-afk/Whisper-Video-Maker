#!/usr/bin/env python3
"""Exact-version snapshots and drift/restore management for Whisper venvs.

Snapshots are machine-local under .state/ and are intentionally git-ignored.
Nothing is upgraded automatically. Restore is always explicit and guarded.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+!_-]*$")
TORCH_PACKAGES = ("torch", "torchvision", "torchaudio")
CPU_TORCH_INDEX = "https://download.pytorch.org/whl/cpu"
PYPI_INDEX = "https://pypi.org/simple"


def canonical_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def compare_packages(expected: dict[str, str], actual: dict[str, str]) -> dict[str, dict[str, str]]:
    expected_norm = {canonical_name(k): (k, v) for k, v in expected.items()}
    actual_norm = {canonical_name(k): (k, v) for k, v in actual.items()}
    missing = {k: expected_norm[k][1] for k in expected_norm.keys() - actual_norm.keys()}
    extra = {k: actual_norm[k][1] for k in actual_norm.keys() - expected_norm.keys()}
    changed = {
        k: {"locked": expected_norm[k][1], "installed": actual_norm[k][1]}
        for k in expected_norm.keys() & actual_norm.keys()
        if expected_norm[k][1] != actual_norm[k][1]
    }
    return {"missing": dict(sorted(missing.items())), "extra": dict(sorted(extra.items())),
            "changed": dict(sorted(changed.items()))}


class DependencyVersionManager:
    def __init__(self, project_dir: Path, config: dict[str, Any]) -> None:
        self.project_dir = project_dir.resolve()
        self.config = config
        cfg = config.get("dependency_manager", {})
        self.state_dir = self.project_dir / cfg.get("state_dir", ".state/dependency-locks")
        self.min_restore_free_gb = float(cfg.get("restore_min_free_gb", 4.0))

    def environments(self) -> list[tuple[str, Path]]:
        align = self.project_dir / self.config.get("environments", {}).get("alignment", "whisperx-venv") / "bin/python"
        asr_root = self.project_dir / self.config.get("environments", {}).get("asr", "venv")
        asr_python = asr_root / "bin/python"
        targets: list[tuple[str, Path]] = []
        if (asr_root / ".shared-python-env").is_file():
            if align.is_file():
                targets.append(("shared", align))
            return targets  # The ASR path is only a shim to the same interpreter.
        if align.is_file():
            targets.append(("whisperx", align))
        if asr_python.is_file() and asr_python.resolve() != align.resolve():
            targets.append(("asr", asr_python))
        return targets

    @staticmethod
    def collect_snapshot(python: Path) -> dict[str, Any]:
        code = r'''import json, platform, sys, sysconfig
from importlib.metadata import distributions
packages = {}
for dist in distributions():
    name = dist.metadata.get("Name")
    if name:
        packages[name] = dist.version
print(json.dumps({
    "python_version": platform.python_version(),
    "python_implementation": platform.python_implementation(),
    "platform": sys.platform,
    "machine": platform.machine(),
    "platform_tag": sysconfig.get_platform(),
    "packages": packages,
}, sort_keys=True))
'''
        result = subprocess.run([str(python), "-c", code], capture_output=True,
                                text=True, check=False, timeout=60)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "Không đọc được metadata Python packages.")
        data = json.loads(result.stdout)
        data["packages"] = dict(sorted(data["packages"].items(), key=lambda pair: canonical_name(pair[0])))
        return data

    @staticmethod
    def pip_check(python: Path) -> tuple[bool, str]:
        result = subprocess.run([str(python), "-m", "pip", "check"],
                                capture_output=True, text=True, check=False, timeout=120)
        output = (result.stdout + result.stderr).strip()
        return result.returncode == 0, output or ("No broken requirements found." if result.returncode == 0 else "pip check failed")

    @staticmethod
    def import_smoke(python: Path, label: str) -> tuple[bool, str]:
        imports = ["torch", "torchaudio", "torchvision", "whisperx", "transformers", "huggingface_hub"]
        if label == "asr":
            imports = ["torch", "whisper"]
        elif label == "shared":
            imports.append("whisper")
        code = "import importlib; " + "; ".join(f"importlib.import_module({item!r})" for item in imports)
        result = subprocess.run([str(python), "-c", code], capture_output=True,
                                text=True, check=False, timeout=180)
        return result.returncode == 0, (result.stderr or result.stdout).strip()

    def lock_path(self, label: str) -> Path:
        return self.state_dir / f"{label}.json"

    def capture(self, *, refresh: bool = False, confirm: bool = True) -> bool:
        targets = self.environments()
        if not targets:
            print("[ERROR] Không tìm thấy môi trường WhisperX/ASR hợp lệ.")
            return False
        pending: list[tuple[str, Path, dict[str, Any]]] = []
        for label, python in targets:
            ok, message = self.pip_check(python)
            if not ok:
                print(f"[FAIL] pip check ({label}): {message}")
                print("Không tạo khóa từ môi trường đang có dependency conflict.")
                return False
            ok, message = self.import_smoke(python, label)
            if not ok:
                print(f"[FAIL] Import smoke ({label}): {message}")
                print("Không tạo khóa từ môi trường không import được thành phần cốt lõi.")
                return False
            snapshot = self.collect_snapshot(python)
            pending.append((label, python, snapshot))

        existing = [self.lock_path(label) for label, _, _ in pending if self.lock_path(label).exists()]
        if existing and not refresh:
            print("[ERROR] Đã có dependency lock. Dùng --refresh để cập nhật snapshot sau khi xác minh.")
            return False
        if confirm:
            try:
                answer = input("Tạo/cập nhật snapshot từ môi trường hiện tại đã qua pip check và import? [y/N] ").strip().lower()
            except EOFError:
                answer = ""
            if answer not in {"y", "yes", "c", "co", "có"}:
                print("Đã hủy; không thay đổi dependency lock.")
                return False

        self.state_dir.mkdir(parents=True, exist_ok=True)
        for label, python, snapshot in pending:
            record = {
                "schema_version": 1,
                "created_utc": datetime.now(timezone.utc).isoformat(),
                "environment": label,
                "python_path": str(python),
                **snapshot,
            }
            destination = self.lock_path(label)
            temp = destination.with_suffix(destination.suffix + ".tmp")
            temp.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(temp, destination)
            print(f"[OK] Đã lưu {len(snapshot['packages'])} package versions: {destination}")
        print("[OK] Snapshot lưu local trong .state; không tự đẩy lên GitHub.")
        return True

    def verify(self) -> bool:
        targets = self.environments()
        if not targets:
            print("[ERROR] Không tìm thấy môi trường Python của dự án.")
            return False
        all_ok = True
        for label, python in targets:
            lock = self.lock_path(label)
            if not lock.is_file():
                print(f"[UNLOCKED] {label}: chưa có snapshot. Dùng --capture sau khi môi trường chạy ổn.")
                continue
            try:
                expected = json.loads(lock.read_text(encoding="utf-8"))
                actual = self.collect_snapshot(python)
            except (OSError, json.JSONDecodeError, RuntimeError) as error:
                print(f"[FAIL] Không đọc được lock {label}: {error}")
                all_ok = False
                continue
            expected_py = str(expected.get("python_version", "")).split(".")[:2]
            actual_py = str(actual.get("python_version", "")).split(".")[:2]
            if expected_py != actual_py:
                print(f"[INCOMPATIBLE] {label}: Python major/minor: lock={expected.get('python_version')} hiện tại={actual.get('python_version')}")
                all_ok = False
            elif expected.get("python_version") != actual.get("python_version"):
                print(f"[INFO] {label}: Python patch thay đổi ({expected.get('python_version')} → {actual.get('python_version')}); ABI major/minor vẫn tương thích.")
            for field in ("python_implementation", "platform", "machine", "platform_tag"):
                if expected.get(field) != actual.get(field):
                    print(f"[INCOMPATIBLE] {label}: {field}: lock={expected.get(field)} hiện tại={actual.get(field)}")
                    all_ok = False
            diff = compare_packages(expected.get("packages", {}), actual.get("packages", {}))
            if not any(diff.values()):
                print(f"[OK] {label}: {len(actual['packages'])} package versions khớp snapshot.")
                continue
            all_ok = False
            print(f"[DRIFT] {label}: phiên bản dependency đã thay đổi.")
            for kind, values in diff.items():
                if not values:
                    continue
                print(f"  {kind.upper()} ({len(values)}):")
                for name, value in list(values.items())[:20]:
                    if kind == "changed":
                        print(f"    {name}: lock={value['locked']} / đang cài={value['installed']}")
                    else:
                        print(f"    {name}: {value}")
        return all_ok

    @staticmethod
    def install_package_snapshot(python: Path, packages: dict[str, str]) -> bool:
        """Install exact pins without dependency resolution changing other pins."""
        for name, version in packages.items():
            if not NAME_RE.fullmatch(name) or not VERSION_RE.fullmatch(version):
                print(f"[BLOCKED] Lock chứa package pin không an toàn: {name}={version}")
                return False
        torch_pins = [f"{name}=={version}" for name, version in packages.items()
                      if canonical_name(name) in TORCH_PACKAGES]
        other_pins = [f"{name}=={version}" for name, version in packages.items()
                      if canonical_name(name) not in TORCH_PACKAGES]
        if torch_pins:
            command = [str(python), "-m", "pip", "install", "--no-cache-dir",
                       "--retries", "3", "--timeout", "30", "--no-deps",
                       "--index-url", CPU_TORCH_INDEX] + torch_pins
            if subprocess.run(command, check=False).returncode != 0:
                return False
        if other_pins:
            command = [str(python), "-m", "pip", "install", "--no-cache-dir",
                       "--retries", "3", "--timeout", "30", "--no-deps",
                       "--index-url", PYPI_INDEX] + other_pins
            if subprocess.run(command, check=False).returncode != 0:
                return False
        return True

    def restore(self, *, confirm: bool = True, force_low_space: bool = False) -> bool:
        targets = self.environments()
        if not targets:
            print("[ERROR] Không tìm thấy môi trường Python của dự án.")
            return False
        for label, python in targets:
            lock_path = self.lock_path(label)
            if not lock_path.is_file():
                print(f"[ERROR] Chưa có lock cho {label}. Hãy capture trước.")
                return False
            try:
                lock = json.loads(lock_path.read_text(encoding="utf-8"))
                current = self.collect_snapshot(python)
            except (OSError, json.JSONDecodeError, RuntimeError) as error:
                print(f"[ERROR] Không đọc được lock: {error}")
                return False
            locked_py = str(lock.get("python_version", "")).split(".")[:2]
            current_py = str(current.get("python_version", "")).split(".")[:2]
            if locked_py != current_py:
                print(f"[BLOCKED] Không thể restore {label}: Python major/minor khác nhau.")
                return False
            for field in ("python_implementation", "platform", "machine", "platform_tag"):
                if lock.get(field) != current.get(field):
                    print(f"[BLOCKED] Không thể restore {label}: {field} không tương thích.")
                    return False
            packages = lock.get("packages", {})
            if not isinstance(packages, dict) or not packages:
                print(f"[ERROR] Lock {label} không có danh sách package hợp lệ.")
                return False
            for name, version in packages.items():
                if not NAME_RE.fullmatch(name) or not VERSION_RE.fullmatch(version):
                    print(f"[BLOCKED] Lock chứa tên/phiên bản package không an toàn: {name}={version}")
                    return False

            free = shutil.disk_usage(self.project_dir).free / (1024 ** 3)
            if free < self.min_restore_free_gb and not force_low_space:
                print(f"[BLOCKED] Còn {free:.2f} GB; restore cần tối thiểu {self.min_restore_free_gb:.2f} GB trống.")
                print("Giải phóng dung lượng trước. Không có chế độ ép bỏ qua trong menu.")
                return False
            print(f"\n===== RESTORE DEPENDENCIES: {label} =====")
            print(f"Tổng package trong lock: {len(packages)}")
            print("Chỉ khôi phục phiên bản; không gỡ package thừa và không đụng model/media.")
            if confirm:
                try:
                    answer = input("Tiến hành cài lại các phiên bản đã khóa? [y/N] ").strip().lower()
                except EOFError:
                    answer = ""
                if answer not in {"y", "yes", "c", "co", "có"}:
                    print("Đã hủy restore.")
                    return False

            previous_packages = current.get("packages", {})
            if not self.install_package_snapshot(python, packages):
                print("[FAIL] Restore thất bại. Đang thử khôi phục phiên bản trước thao tác...")
                rollback_ok = self.install_package_snapshot(python, previous_packages)
                if rollback_ok:
                    rollback_ok, rollback_message = self.pip_check(python)
                    if rollback_ok:
                        print("[ROLLBACK OK] Môi trường đã quay về phiên bản trước thao tác.")
                    else:
                        print(f"[ROLLBACK WARN] pip check sau rollback: {rollback_message}")
                else:
                    print("[ROLLBACK FAILED] Cần chạy pip check và xem lại môi trường thủ công.")
                return False

            ok, message = self.pip_check(python)
            smoke_ok, smoke_message = self.import_smoke(python, label)
            if not ok or not smoke_ok:
                print(f"[FAIL] Restore không qua xác minh: {message} {smoke_message}")
                print("Đang thử khôi phục phiên bản trước thao tác...")
                rollback_ok = self.install_package_snapshot(python, previous_packages)
                if rollback_ok:
                    rollback_ok, rollback_message = self.pip_check(python)
                    if rollback_ok:
                        print("[ROLLBACK OK] Môi trường đã quay về phiên bản trước thao tác.")
                    else:
                        print(f"[ROLLBACK WARN] pip check sau rollback: {rollback_message}")
                else:
                    print("[ROLLBACK FAILED] Cần kiểm tra thủ công.")
                return False
            print(f"[OK] Đã restore phiên bản đã khóa cho {label}.")
        # Extra distributions are deliberately retained; they are reported as drift,
        # but do not mean the locked packages failed to restore.
        all_ok = True
        for label, python in targets:
            lock = json.loads(self.lock_path(label).read_text(encoding="utf-8"))
            actual = self.collect_snapshot(python)
            diff = compare_packages(lock.get("packages", {}), actual.get("packages", {}))
            if diff["missing"] or diff["changed"]:
                all_ok = False
            if diff["extra"]:
                print(f"[INFO] {label}: giữ lại {len(diff['extra'])} package ngoài lock; không tự gỡ chúng.")
        return all_ok


def main(argv: list[str] | None = None) -> int:
    project_dir = Path(__file__).resolve().parents[1]
    config_path = project_dir / "setup" / "updater_config.json"
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        print(f"[ERROR] Không đọc được config: {error}")
        return 2
    parser = argparse.ArgumentParser(description="Whisper dependency version manager")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--report", action="store_true", help="So sánh phiên bản hiện tại với snapshot")
    group.add_argument("--capture", action="store_true", help="Tạo snapshot nếu chưa có")
    group.add_argument("--refresh", action="store_true", help="Cập nhật snapshot hiện tại")
    group.add_argument("--restore", action="store_true", help="Khôi phục phiên bản đã khóa (cần xác nhận)")
    args = parser.parse_args(argv)
    manager = DependencyVersionManager(project_dir, config)
    if args.report:
        return 0 if manager.verify() else 1
    if args.capture:
        return 0 if manager.capture() else 1
    if args.refresh:
        return 0 if manager.capture(refresh=True) else 1
    return 0 if manager.restore() else 1


if __name__ == "__main__":
    raise SystemExit(main())
