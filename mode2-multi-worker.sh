#!/usr/bin/env bash
set -Eeuo pipefail

DIR="$HOME/Whisper"

if (( $# < 5 )); then
    echo "[ERROR] Cần ít nhất hai cặp MP3 + VTT."
    exit 2
fi

COUNT="$1"
shift
if ! [[ "$COUNT" =~ ^[0-9]+$ ]] || (( COUNT < 2 )); then
    echo "[ERROR] Số lượng cặp không hợp lệ."
    exit 2
fi

if (( $# != COUNT * 2 )); then
    echo "[ERROR] Số lượng MP3/VTT không khớp."
    exit 2
fi

ARGS=("$@")
MP3S=()
VTTS=()
for ((i=0; i<COUNT; i++)); do
    MP3S+=("$(realpath -e -- "${ARGS[$i]}")")
done
for ((i=0; i<COUNT; i++)); do
    VTTS+=("$(realpath -e -- "${ARGS[$((COUNT+i))]}")")
done

# Chống ghép trùng một file và chống một file bị dùng làm cả MP3 lẫn VTT.
declare -A seen_inputs=()
for file in "${MP3S[@]}" "${VTTS[@]}"; do
    [[ -f "$file" ]] || {
        echo "[ERROR] Không tìm thấy file: $file"
        exit 1
    }
    if [[ -n "${seen_inputs[$file]+x}" ]]; then
        echo "[ERROR] File được chọn trùng lặp: $file"
        exit 1
    fi
    seen_inputs[$file]=1
done

TEMP_ROOT="${WHISPER_TEMP_DIR:-${TMPDIR:-/tmp}}"
mkdir -p -- "$TEMP_ROOT"
WORK="$(mktemp -d "$TEMP_ROOT/whisper-multi.XXXXXX")"
REPORT="$WORK/final-path"

cleanup() {
    local rc=$?
    trap - EXIT INT TERM HUP
    rm -rf -- "$WORK"
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

MERGED_AUDIO="$WORK/merged.flac"
MERGED_VTT="$WORK/merged.vtt"

printf '===== GHÉP %d CẶP MP3 + VTT =====\n' "$COUNT"

python3 -u "$DIR/merge_media.py" \
    "$MERGED_AUDIO" "$MERGED_VTT" "$COUNT" \
    "${MP3S[@]}" "${VTTS[@]}"

[[ -s "$MERGED_AUDIO" && -s "$MERGED_VTT" ]] || {
    echo "[ERROR] Không tạo được file trung gian hợp lệ."
    echo "[SAFE] Giữ nguyên toàn bộ file nguồn."
    exit 1
}

printf '\n===== DỰNG MỘT MP4 DUY NHẤT =====\n'
"$DIR/make-video.sh" "$MERGED_AUDIO" "$MERGED_VTT" "$REPORT"

[[ -s "$REPORT" ]] || {
    echo "[ERROR] Không nhận được đường dẫn MP4 hoàn chỉnh."
    echo "[SAFE] Giữ nguyên toàn bộ file nguồn."
    exit 1
}

OUTPUT="$(cat "$REPORT")"
[[ -s "$OUTPUT" && -f "$OUTPUT" ]] || {
    echo "[ERROR] Không tìm thấy MP4 hoàn chỉnh."
    echo "[SAFE] Giữ nguyên toàn bộ file nguồn."
    exit 1
}

ffprobe -v error -show_entries format=duration \
    -of default=noprint_wrappers=1:nokey=1 "$OUTPUT" |
    awk 'BEGIN { valid=0 } { if ($1+0 > 0) valid=1 } END { exit !valid }'

printf '\n========== GHÉP NHIỀU HOÀN TẤT ==========\n'
echo "Số cặp: $COUNT"
echo "MP4: $OUTPUT"
echo "Các MP3/VTT nguồn được giữ nguyên."
