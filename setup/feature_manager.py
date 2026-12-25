#!/usr/bin/env python3
"""Manage local Whisper Video Maker feature settings and reusable project profiles."""
from __future__ import annotations
import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".state"
SETTINGS = STATE / "feature-settings.json"
PROFILE_FILE = ROOT / "config" / "project_profiles.json"
DEFAULTS: dict[str, Any] = {
    "active_project_profile": "balanced",
    "asr_model": "small",
    "export_profile": "youtube_1080p",
    "audio_preprocess": {"enabled": False, "preset": "normalize"},
    "quality_gate": True,
    "preview": {"enabled": False, "seconds": 30},
}
MODEL_PROFILES = {
    "tiny": {"size": "~75 MB", "ram": "~1 GB", "note": "Nhanh, độ chính xác thấp hơn"},
    "base": {"size": "~145 MB", "ram": "~1 GB", "note": "Nhẹ"},
    "small": {"size": "~466 MB", "ram": "~2 GB", "note": "Cân bằng, mặc định hiện tại"},
    "medium": {"size": "~1.5 GB", "ram": "~5 GB", "note": "Nặng hơn, có thể chậm trên i5-4570"},
    "large": {"size": "~2.9 GB", "ram": "~10 GB", "note": "Rất nặng, không khuyến nghị cho máy hiện tại"},
}


def _read_json(path: Path, fallback: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return fallback


def load_settings() -> dict[str, Any]:
    data = _read_json(SETTINGS, {})
    if not isinstance(data, dict):
        data = {}
    merged = json.loads(json.dumps(DEFAULTS))
    for key, value in data.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key].update(value)
        elif key in merged:
            merged[key] = value
    return merged


def save_settings(settings: dict[str, Any]) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS.with_suffix(".tmp")
    tmp.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(SETTINGS)


def load_profiles() -> dict[str, Any]:
    profiles = _read_json(PROFILE_FILE, {})
    return profiles if isinstance(profiles, dict) else {}


def load_custom_profiles() -> dict[str, Any]:
    data = _read_json(STATE / "user-project-profiles.json", {})
    return data if isinstance(data, dict) else {}


def get_value(key: str) -> str:
    s = load_settings()
    mapping = {
        "asr-model": s["asr_model"],
        "export-profile": s["export_profile"],
        "audio-enabled": "1" if s["audio_preprocess"]["enabled"] else "0",
        "audio-preset": s["audio_preprocess"]["preset"],
        "quality-gate": "1" if s["quality_gate"] else "0",
        "preview-enabled": "1" if s["preview"]["enabled"] else "0",
        "preview-seconds": str(s["preview"]["seconds"]),
        "offline": "1" if (STATE / "offline.enabled").exists() and (STATE / "offline.enabled").read_text().strip() == "1" else "0",
    }
    if key not in mapping:
        raise KeyError(key)
    return str(mapping[key])


def _ask(prompt: str, default: bool = False) -> bool:
    suffix = "[Y/n]" if default else "[y/N]"
    try:
        answer = input(f"{prompt} {suffix} ").strip().lower()
    except EOFError:
        return False
    return default if not answer else answer in {"y", "yes", "c", "co", "có"}


def _choose(prompt: str, options: list[str]) -> str | None:
    for i, item in enumerate(options, 1):
        print(f"{i}) {item}")
    try:
        raw = input(prompt).strip()
    except EOFError:
        return None
    if not raw.isdigit() or not 1 <= int(raw) <= len(options):
        return None
    return options[int(raw) - 1]


def _toggle(s: dict[str, Any], key: str, label: str) -> None:
    s[key] = not bool(s[key])
    save_settings(s)
    print(f"[OK] {label}: {'BẬT' if s[key] else 'TẮT'}")


def menu() -> int:
    settings = load_settings()
    profiles = load_profiles()
    while True:
        settings = load_settings()
        offline = get_value("offline") == "1"
        if sys.stdout.isatty():
            print("\033[2J\033[H", end="")
        print("\n========== CẤU HÌNH DỰ ÁN ==========")
        print(f"Hồ sơ dự án: {settings['active_project_profile']}")
        print(f"Model nhận diện: {settings['asr_model']}")
        print(f"Cấu hình xuất: {settings['export_profile']}")
        print(f"Tiền xử lý âm thanh: {'BẬT' if settings['audio_preprocess']['enabled'] else 'TẮT'}")
        print(f"Kiểm tra phụ đề: {'BẬT' if settings['quality_gate'] else 'TẮT'}")
        print(f"Xem thử: {'BẬT' if settings['preview']['enabled'] else 'TẮT'} ({settings['preview']['seconds']} giây)")
        print(f"Chế độ không mạng: {'BẬT' if offline else 'TẮT'}")
        print("\n1) Tiền xử lý âm thanh — cân bằng âm lượng / giảm nhiễu (mặc định TẮT)")
        print("2) Cấu hình video xuất — YouTube ngang / TikTok dọc / vuông")
        print("3) Kiểm tra chất lượng phụ đề — báo cue lỗi trước khi dựng")
        print("4) Chọn model nhận diện — Tiny/Base/Small/Medium/Large")
        print("5) Xem thử — chỉ xử lý 10–180 giây đầu để kiểm tra nhanh")
        print("6) Chế độ không mạng — chặn tải model/thư viện qua Internet")
        print("7) Tìm âm thanh trùng (Audio Fingerprint) — chỉ báo cáo, không xóa file")
        print("8) Hồ sơ cấu hình dự án — lưu/chọn bộ thiết lập theo nhu cầu")
        print("0) Quay lại")
        try:
            choice = input("Chọn: ").strip()
        except EOFError:
            return 0
        if choice == "1":
            settings["audio_preprocess"]["enabled"] = not settings["audio_preprocess"]["enabled"]
            if settings["audio_preprocess"]["enabled"]:
                preset = _choose("Preset: ", ["normalize", "denoise"])
                if preset:
                    settings["audio_preprocess"]["preset"] = preset
            save_settings(settings)
            print("[OK] Audio Preprocessor đã cập nhật.")
        elif choice == "2":
            names = list(load_profiles().get("export_profiles", {}).keys())
            selected = _choose("Chọn Export Profile: ", names)
            if selected:
                settings["export_profile"] = selected
                settings["active_project_profile"] = "custom"
                save_settings(settings)
                print(f"[OK] Export profile: {selected}")
        elif choice == "3":
            _toggle(settings, "quality_gate", "Subtitle Quality Gate")
        elif choice == "4":
            selected = _choose("Chọn Model Profile: ", list(MODEL_PROFILES))
            if selected:
                info = MODEL_PROFILES[selected]
                print(f"Dung lượng tải ước tính: {info['size']} | RAM: {info['ram']} | {info['note']}")
                if selected in {"medium", "large"} and not _ask("Model này có thể rất chậm/thiếu RAM trên CPU hiện tại. Vẫn chọn?", False):
                    continue
                settings["asr_model"] = selected
                settings["active_project_profile"] = "custom"
                save_settings(settings)
                print(f"[OK] Model ASR đã chọn: {selected}.")
                print("Nếu Auto Checker đang bật, model sẽ được tải khi khởi động kế tiếp nếu cache còn thiếu.")
                print("Nếu Auto Checker tắt, chạy bash updater.sh để tải model đã chọn.")
        elif choice == "5":
            settings["preview"]["enabled"] = not settings["preview"]["enabled"]
            if settings["preview"]["enabled"]:
                try:
                    raw = input("Độ dài preview (10–180 giây, mặc định 30): ").strip()
                    seconds = int(raw) if raw else 30
                    if not 10 <= seconds <= 180:
                        raise ValueError
                    settings["preview"]["seconds"] = seconds
                except (EOFError, ValueError):
                    settings["preview"]["enabled"] = False
                    print("[WARN] Giá trị không hợp lệ; Preview vẫn TẮT.")
            save_settings(settings)
            print("[OK] Preview Mode đã cập nhật.")
        elif choice == "6":
            STATE.mkdir(parents=True, exist_ok=True)
            state = STATE / "offline.enabled"
            next_value = "0" if offline else "1"
            state.write_text(next_value + "\n", encoding="utf-8")
            print(f"[OK] Offline Mode {'BẬT' if next_value == '1' else 'TẮT'}.")
        elif choice == "7":
            import subprocess
            method = _choose("Kiểu kiểm tra: ", [
                "Nhanh: SHA-256 file (chỉ bản sao giống hệt)",
                "Đầy đủ: fingerprint PCM qua FFmpeg (chậm hơn, không xóa file)",
            ])
            if method:
                dirs = [Path.home() / "Videos" / "bán thành phẩm mp3", Path.home() / "Downloads"]
                option = "--quick" if method.startswith("Nhanh") else "--acoustic"
                cmd = [sys.executable, str(ROOT / "setup" / "audio_fingerprint.py"), option, "--scan", *map(str, dirs)]
                subprocess.run(cmd, check=False)
        elif choice == "8":
            print("\n===== PROJECT PROFILES =====")
            print("1) Áp dụng profile có sẵn / profile cá nhân")
            print("2) Lưu cấu hình hiện tại thành profile cá nhân")
            print("3) Xóa profile cá nhân")
            print("0) Quay lại")
            action = input("Chọn: ").strip()
            custom = load_custom_profiles()
            builtin = profiles.get("project_profiles", {})
            if action == "1":
                combined = dict(builtin)
                combined.update(custom)
                selected = _choose("Chọn Project Profile: ", list(combined))
                if selected:
                    profile = combined[selected]
                    for key, value in profile.items():
                        if key in settings and isinstance(settings[key], dict) and isinstance(value, dict):
                            settings[key].update(value)
                        else:
                            settings[key] = value
                    settings["active_project_profile"] = selected
                    save_settings(settings)
                    print(f"[OK] Đã áp dụng Project Profile: {selected}")
            elif action == "2":
                try:
                    name = input("Tên profile mới (a-z, 0-9, gạch ngang): ").strip().lower()
                except EOFError:
                    name = ""
                if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,31}", name):
                    print("[WARN] Tên không hợp lệ (2–32 ký tự, a-z/0-9/_/-).")
                elif name in builtin:
                    print("[WARN] Không ghi đè profile có sẵn.")
                else:
                    custom[name] = {
                        "asr_model": settings["asr_model"],
                        "export_profile": settings["export_profile"],
                        "audio_preprocess": dict(settings["audio_preprocess"]),
                        "quality_gate": settings["quality_gate"],
                        "preview": dict(settings["preview"]),
                    }
                    STATE.mkdir(parents=True, exist_ok=True)
                    (STATE / "user-project-profiles.json").write_text(
                        json.dumps(custom, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                    )
                    print(f"[OK] Đã lưu profile cá nhân: {name}")
            elif action == "3":
                if not custom:
                    print("[INFO] Chưa có profile cá nhân.")
                else:
                    selected = _choose("Chọn profile cần xóa: ", list(custom))
                    if selected and _ask(f"Xóa profile '{selected}'?", False):
                        custom.pop(selected, None)
                        STATE.mkdir(parents=True, exist_ok=True)
                        (STATE / "user-project-profiles.json").write_text(
                            json.dumps(custom, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                        )
                        print(f"[OK] Đã xóa profile cá nhân: {selected}")
        elif choice == "0":
            return 0
        else:
            print("[WARN] Lựa chọn không hợp lệ.")


def export_values() -> str:
    settings = load_settings()
    profiles = load_profiles().get("export_profiles", {})
    profile = profiles.get(settings["export_profile"], profiles.get("youtube_1080p", {}))
    values = [profile.get("width", 1920), profile.get("height", 1080),
              profile.get("fps", 30), profile.get("preset", "veryfast"),
              profile.get("crf", 23), profile.get("audio_bitrate", "192k")]
    return "\t".join(map(str, values))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    getp = sub.add_parser("get")
    getp.add_argument("key")
    sub.add_parser("get-export")
    sub.add_parser("menu")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "get":
            print(get_value(args.key))
            return 0
        if args.cmd == "get-export":
            print(export_values())
            return 0
        return menu()
    except (KeyError, OSError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
