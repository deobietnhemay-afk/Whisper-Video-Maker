#!/usr/bin/env bash
set -Eeuo pipefail

DIR="$HOME/Whisper"

if (( $# != 2 )); then
    echo "[ERROR] Sai tham số mode2-worker."
    exit 2
fi

MP3="$(realpath -e -- "$1")"
VTT="$(realpath -e -- "$2")"

[[ -f "$MP3" && -f "$VTT" ]] || {
    echo "[ERROR] Không tìm thấy MP3 hoặc VTT."
    exit 1
}

TEMP_ROOT="${WHISPER_TEMP_DIR:-${TMPDIR:-/tmp}}"
mkdir -p -- "$TEMP_ROOT"
WORK="$(mktemp -d "$TEMP_ROOT/whisper-mode2.XXXXXX")"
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

echo "=========================================="
echo "CHẾ ĐỘ 2: MP3 + VTT -> MP4"
echo "=========================================="
echo "MP3: $MP3"
echo "VTT: $VTT"

"$DIR/make-video.sh" "$MP3" "$VTT" "$REPORT"

[[ -s "$REPORT" ]] || {
    echo "[ERROR] Không nhận được đường dẫn MP4 hoàn chỉnh."
    echo "[SAFE] Giữ nguyên MP3 và VTT."
    exit 1
}

OUTPUT="$(cat "$REPORT")"

[[ -s "$OUTPUT" && -f "$OUTPUT" ]] || {
    echo "[ERROR] Không tìm thấy MP4 hoàn chỉnh."
    echo "[SAFE] Giữ nguyên MP3 và VTT."
    exit 1
}

echo
echo "===== KIỂM TRA MP4 LẦN CUỐI ====="

ffprobe -v error -show_entries format=duration \
    -of default=noprint_wrappers=1:nokey=1 "$OUTPUT" |
    awk 'BEGIN { valid=0 } { if ($1+0 > 0) valid=1 } END { exit !valid }'

if [[ "${WHISPER_KEEP_INPUTS:-0}" == "1" ]]; then
    echo
    echo "[KEEP] Batch Queue giữ nguyên MP3/VTT nguồn."
else
    echo
    echo "===== XÓA HAI FILE ĐẦU VÀO ĐÃ CHỌN ====="
    rm -f -- "$MP3" || {
        echo "[ERROR] Không xóa được MP3."
        exit 1
    }
    rm -f -- "$VTT" || {
        echo "[ERROR] Không xóa được VTT."
        exit 1
    }
fi

echo
echo "========== CHẾ ĐỘ 2 HOÀN TẤT =========="
echo "MP4: $OUTPUT"
if [[ "${WHISPER_KEEP_INPUTS:-0}" == "1" ]]; then
    echo "MP3/VTT đầu vào: giữ nguyên"
else
    echo "MP3/VTT đầu vào: đã xóa"
fi
