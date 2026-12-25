#!/usr/bin/env python3
"""Ghép nhiều MP3 và ghép timestamp của các VTT tương ứng."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Sequence

import subtitle_pipeline as pipeline


def _ffprobe_json(args: list[str], audio: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", *args, "-of", "json", str(audio)],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def probe_duration(audio: Path) -> float:
    """Lấy thời lượng nghe thực, trừ encoder delay/padding của MP3."""
    metadata = _ffprobe_json(
        ["-select_streams", "a:0", "-show_entries", "format=duration:stream=sample_rate"],
        audio,
    )
    try:
        duration = float(metadata["format"]["duration"])
        sample_rate = int(metadata["streams"][0]["sample_rate"])
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise RuntimeError(f"Không đọc được thời lượng/ sample rate: {audio}") from exc

    first = _ffprobe_json(
        [
            "-select_streams", "a:0", "-read_intervals", "%+#1",
            "-show_packets", "-show_entries", "packet=side_data_list",
        ],
        audio,
    )
    last = _ffprobe_json(
        [
            "-select_streams", "a:0", "-read_intervals", "-0.1%",
            "-show_packets", "-show_entries", "packet=side_data_list",
        ],
        audio,
    )

    skip_samples = 0
    discard_padding = 0
    first_packets = first.get("packets", [])
    last_packets = last.get("packets", [])
    if first_packets:
        for side in first_packets[0].get("side_data_list", []):
            skip_samples += int(side.get("skip_samples", 0) or 0)
    if last_packets:
        for side in last_packets[-1].get("side_data_list", []):
            discard_padding += int(side.get("discard_padding", 0) or 0)

    duration -= (skip_samples + discard_padding) / sample_rate
    if duration <= 0:
        raise RuntimeError(f"Thời lượng MP3 không hợp lệ: {audio}")
    return duration


def build_merged_cues(
    audio_paths: Sequence[Path],
    vtt_paths: Sequence[Path],
    durations: Sequence[float],
) -> list[dict[str, float | str]]:
    if not (len(audio_paths) == len(vtt_paths) == len(durations)):
        raise ValueError("Số lượng MP3, VTT và thời lượng không khớp.")
    if len(audio_paths) < 2:
        raise ValueError("Cần ít nhất hai cặp MP3 + VTT.")

    merged: list[dict[str, float | str]] = []
    offset = 0.0

    for vtt, duration in zip(vtt_paths, durations):
        for cue in pipeline.parse_vtt(vtt):
            merged.append(
                {
                    "start": cue["start"] + offset,
                    "end": cue["end"] + offset,
                    "text": cue["text"],
                }
            )
        offset += duration

    return sorted(merged, key=lambda cue: float(cue["start"]))


def build_ffmpeg_command(
    audio_paths: Sequence[Path], output_audio: Path
) -> list[str]:
    if len(audio_paths) < 2:
        raise ValueError("Cần ít nhất hai file MP3.")

    command = ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-nostdin", "-y"]
    for audio in audio_paths:
        command.extend(["-i", str(audio)])

    filters = []
    inputs = []
    for index in range(len(audio_paths)):
        filters.append(
            f"[{index}:a:0]aresample=44100,"
            f"aformat=sample_fmts=fltp:channel_layouts=stereo[a{index}]"
        )
        inputs.append(f"[a{index}]")
    filters.append(
        "".join(inputs)
        + f"concat=n={len(audio_paths)}:v=0:a=1[outa]"
    )

    command.extend(
        [
            "-filter_complex", ";".join(filters),
            "-map", "[outa]",
            # FLAC tránh thêm encoder delay và không làm giảm chất lượng lần nữa.
            "-c:a", "flac", "-sample_fmt", "s16",
            "-ar", "44100", "-ac", "2",
            str(output_audio),
        ]
    )
    return command


def main(argv: list[str]) -> int:
    if len(argv) < 8:
        print(
            "Cách dùng: merge_media.py output.flac output.vtt count "
            "audio1.mp3 ... audioN.mp3 subtitle1.vtt ... subtitleN.vtt"
        )
        return 2

    output_audio = Path(argv[1]).resolve()
    output_vtt = Path(argv[2]).resolve()
    try:
        count = int(argv[3])
    except ValueError:
        print("[ERROR] Số lượng cặp không hợp lệ.")
        return 2

    if count < 2 or len(argv) != 4 + count * 2:
        print("[ERROR] Cần đúng ít nhất hai cặp MP3 + VTT.")
        return 2

    try:
        audio_paths = [Path(item).resolve(strict=True) for item in argv[4:4 + count]]
        vtt_paths = [Path(item).resolve(strict=True) for item in argv[4 + count:]]
    except OSError as exc:
        print(f"[ERROR] Không tìm thấy file đầu vào: {exc}")
        return 1

    if any(not path.is_file() for path in [*audio_paths, *vtt_paths]):
        print("[ERROR] Có đường dẫn không phải file.")
        return 1

    try:
        print("===== KIỂM TRA THỜI LƯỢNG CÁC MP3 =====")
        durations = []
        for index, audio in enumerate(audio_paths, start=1):
            duration = probe_duration(audio)
            durations.append(duration)
            print(f"{index}. {audio.name}: {duration:.3f} giây")

        print("\n===== KIỂM TRA DUNG LƯỢNG TRƯỚC KHI GHÉP =====")
        sys.path.insert(0, str(Path(__file__).resolve().parent / "setup"))
        from disk_manager import DiskManager, load_config
        disk_config = load_config(Path(__file__).resolve().parent)
        disk_manager = DiskManager(Path(__file__).resolve().parent, disk_config)
        if disk_manager.check_merge_capacity(sum(durations), output_audio.parent) != 0:
            return 1

        print("\n===== GHÉP ÂM THANH =====")
        command = build_ffmpeg_command(audio_paths, output_audio)
        subprocess.run(command, check=True)
        if not output_audio.is_file() or output_audio.stat().st_size == 0:
            raise RuntimeError("FFmpeg không tạo được âm thanh ghép.")

        print("\n===== NỐI TIMESTAMP VTT =====")
        merged_cues = build_merged_cues(audio_paths, vtt_paths, durations)
        pipeline.write_vtt(merged_cues, output_vtt)
        print("Số cặp được ghép:", count)
        print("Số đoạn phụ đề:", len(merged_cues))
        print("[OK] Âm thanh trung gian:", output_audio)
        print("[OK] VTT:", output_vtt)
        return 0
    except (OSError, subprocess.CalledProcessError, RuntimeError, ValueError) as exc:
        print(f"[ERROR] Không thể ghép các file: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
