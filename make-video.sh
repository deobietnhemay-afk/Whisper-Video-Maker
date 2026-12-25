#!/usr/bin/env bash
set -Eeuo pipefail

DIR="$HOME/Whisper"
OUTDIR="$HOME/Videos/vidieo chữ"
OFFLINE_STATE="$DIR/.state/offline.enabled"
if [[ -f "$OFFLINE_STATE" ]] && [[ "$(<"$OFFLINE_STATE")" == "1" ]]; then
    export WHISPER_OFFLINE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PIP_NO_INDEX=1
fi

if (( $# < 2 || $# > 3 )); then
    echo "Cách dùng: make-video.sh audio.mp3 subtitles.vtt [report]"
    exit 2
fi

AUDIO="$(realpath -e -- "$1")"
SUB="$(realpath -e -- "$2")"
REPORT="${3:-}"

[[ -f "$AUDIO" && -f "$SUB" ]] || {
    echo "[ERROR] Không tìm thấy MP3 hoặc VTT."
    exit 1
}

mkdir -p "$OUTDIR"

exec 9>"$DIR/.video-render.lock"
flock 9

TEMP_ROOT="${WHISPER_TEMP_DIR:-${TMPDIR:-/tmp}}"
mkdir -p -- "$TEMP_ROOT"
WORK="$(mktemp -d "$TEMP_ROOT/whisper-render.XXXXXX")"

cleanup() {
    local rc=$?
    trap - EXIT INT TERM HUP
    rm -rf -- "$WORK"
    exit "$rc"
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

FILTER1="$WORK/pre-whisperx.vtt"
ALIGNED="$WORK/aligned.vtt"
FILTER2="$WORK/final-filtered.vtt"
ASS="$WORK/subtitles.ass"
TEMP_MP4="$WORK/render.mp4"
PY="$DIR/whisperx-venv/bin/python"
read -r WIDTH HEIGHT FPS PRESET CRF AUDIO_BITRATE < <("$PY" "$DIR/setup/feature_manager.py" get-export | tr '\t' ' ')
PREVIEW_ENABLED="$("$PY" "$DIR/setup/feature_manager.py" get preview-enabled)"
PREVIEW_SECONDS="$("$PY" "$DIR/setup/feature_manager.py" get preview-seconds)"
QUALITY_ENABLED="$("$PY" "$DIR/setup/feature_manager.py" get quality-gate)"
AUDIO_ENABLED="$("$PY" "$DIR/setup/feature_manager.py" get audio-enabled)"
AUDIO_PRESET="$("$PY" "$DIR/setup/feature_manager.py" get audio-preset)"
ALIGNMENT_AUDIO="$AUDIO"
PIPE_AUDIO="$AUDIO"
PIPE_SUB="$SUB"

if [[ "${WHISPER_OFFLINE:-0}" == "1" ]]; then
    export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PIP_NO_INDEX=1
fi

if [[ "$PREVIEW_ENABLED" == "1" ]]; then
    echo "===== TẠO PREVIEW INPUT ====="
    PIPE_AUDIO="$WORK/preview-audio.wav"
    PIPE_SUB="$WORK/preview.vtt"
    "$PY" "$DIR/setup/preview_builder.py" "$AUDIO" "$SUB" "$PIPE_AUDIO" "$PIPE_SUB" --seconds "$PREVIEW_SECONDS" || exit $?
fi

echo "===== KIỂM TRA DUNG LƯỢNG TRƯỚC KHI DỰNG ====="
# In Preview Mode, estimate using the clipped audio duration rather than the
# full source file; final render is also limited to the same preview duration.
"$DIR/whisperx-venv/bin/python" "$DIR/setup/disk_manager.py" \
    --check-render "$PIPE_AUDIO" "$WORK" "$OUTDIR" || exit $?

echo "===== 1. LỌC VTT LẦN 1: TRƯỚC WHISPERX ====="

python3 -u "$DIR/subtitle_filter.py" "$PIPE_SUB" "$FILTER1"

if [[ "$AUDIO_ENABLED" == "1" ]]; then
    echo
echo "===== TIỀN XỬ LÝ AUDIO CHO CĂN CHỈNH ====="
    ALIGNMENT_AUDIO="$WORK/alignment-audio.wav"
    "$PY" "$DIR/setup/audio_preprocessor.py" "$PIPE_AUDIO" "$ALIGNMENT_AUDIO" --preset "$AUDIO_PRESET"
else
    ALIGNMENT_AUDIO="$PIPE_AUDIO"
fi

echo
echo "===== 2. WHISPERX CĂN CHỈNH ====="

OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 \
"$DIR/whisperx-venv/bin/python" -u \
    "$DIR/subtitle_pipeline.py" "$ALIGNMENT_AUDIO" "$FILTER1" "$ALIGNED"

echo
echo "===== 3. LỌC VTT LẦN 2: SAU WHISPERX ====="

python3 -u "$DIR/subtitle_filter.py" "$ALIGNED" "$FILTER2"

if [[ "$QUALITY_ENABLED" == "1" ]]; then
    echo
echo "===== 3.5 KIỂM TRA CHẤT LƯỢNG PHỤ ĐỀ ====="
    "$PY" "$DIR/setup/subtitle_quality.py" "$FILTER2" --audio "$PIPE_AUDIO" || exit $?
fi

echo
echo "===== 4. CHUYỂN VTT SANG ASS ====="

"$PY" "$DIR/process_subtitle.py" "$FILTER2" "$ASS" --resolution "${WIDTH}x${HEIGHT}"

[[ -s "$ASS" ]] || {
    echo "[ERROR] Không tạo được ASS."
    exit 1
}

NUM=1
while [[ -e "$OUTDIR/$NUM.mp4" ]]; do
    NUM=$((NUM + 1))
done

FINAL="$OUTDIR/$NUM.mp4"

echo
echo "===== 5. FFMPEG DỰNG VIDEO ====="
echo "Đầu ra: $FINAL"

echo "Export Profile: ${WIDTH}x${HEIGHT} @ ${FPS}fps | preset=${PRESET} | CRF=${CRF}"
FFMPEG_PREVIEW_ARGS=()
if [[ "$PREVIEW_ENABLED" == "1" ]]; then
    FFMPEG_PREVIEW_ARGS=(-t "$PREVIEW_SECONDS")
    echo "[PREVIEW] Chỉ nhận diện, căn chỉnh và render ${PREVIEW_SECONDS} giây đầu; file nguồn được giữ nguyên."
fi

ffmpeg -hide_banner -loglevel warning -nostdin -y \
    -f lavfi -i "color=c=black:s=${WIDTH}x${HEIGHT}:r=${FPS}" \
    -i "$AUDIO" \
    -map 0:v:0 -map 1:a:0 \
    -vf "subtitles=$ASS" \
    -c:v libx264 -preset "$PRESET" -crf "$CRF" \
    -pix_fmt yuv420p \
    -c:a aac -b:a "$AUDIO_BITRATE" \
    -shortest "${FFMPEG_PREVIEW_ARGS[@]}" -movflags +faststart \
    "$TEMP_MP4"

[[ -s "$TEMP_MP4" ]] || {
    echo "[ERROR] FFmpeg không tạo được MP4."
    exit 1
}

ffprobe -v error -select_streams v:0 \
    -show_entries stream=codec_name \
    -of default=noprint_wrappers=1 "$TEMP_MP4" >/dev/null

ffprobe -v error -show_entries format=duration \
    -of default=noprint_wrappers=1:nokey=1 "$TEMP_MP4" |
    awk 'BEGIN {ok=0} {if ($1+0>0) ok=1} END {exit !ok}'

mv -- "$TEMP_MP4" "$FINAL"

if [[ -n "$REPORT" ]]; then
    printf '%s\n' "$FINAL" > "$REPORT.tmp"
    mv -f -- "$REPORT.tmp" "$REPORT"
fi

echo
echo "========== DỰNG VIDEO THÀNH CÔNG =========="
echo "MP4: $FINAL"
