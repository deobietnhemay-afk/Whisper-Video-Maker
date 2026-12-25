#!/usr/bin/env bash
set -Eeuo pipefail

DIR="$HOME/Whisper"
MP3_DIR="$HOME/Videos/bán thành phẩm mp3"
VTT_DIR="$HOME/Videos/bán thành phẩm vtt"

if (( $# != 3 )); then
    echo "[ERROR] Sai tham số mode1-worker."
    exit 2
fi

SOURCE="$(realpath -e -- "$1")"
FINAL_MP3="$2"
FINAL_VTT="$3"

mkdir -p "$MP3_DIR" "$VTT_DIR"

WORK="$(mktemp -d "$MP3_DIR/.whisper-stage.XXXXXX")"

SUCCESS=0
COMMIT_STARTED=0
OLD_MP3=0
OLD_VTT=0

cleanup() {
    local rc=$?
    trap - EXIT INT TERM HUP

    if [[ "$COMMIT_STARTED" == 1 && "$SUCCESS" != 1 ]]; then
        echo "[RECOVERY] Khôi phục bán thành phẩm cũ."

        if [[ "$OLD_MP3" == 1 && -e "$WORK/.previous.mp3" ]]; then
            rm -f -- "$FINAL_MP3"
            mv -- "$WORK/.previous.mp3" "$FINAL_MP3" || true
        elif [[ "$OLD_MP3" == 0 ]]; then
            rm -f -- "$FINAL_MP3"
        fi

        if [[ "$OLD_VTT" == 1 && -e "$WORK/.previous.vtt" ]]; then
            rm -f -- "$FINAL_VTT"
            mv -- "$WORK/.previous.vtt" "$FINAL_VTT" || true
        elif [[ "$OLD_VTT" == 0 ]]; then
            rm -f -- "$FINAL_VTT"
        fi
    fi

    rm -rf -- "$WORK"
    exit "$rc"
}

trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

STEM="$(basename "${SOURCE%.*}")"

RAW_MP3="$WORK/$STEM.mp3"
RAW_VTT="$WORK/$STEM.vtt"
ASR_AUDIO="$RAW_MP3"
ALIGN_AUDIO="$RAW_MP3"
FILTER1="$WORK/pre-whisperx.vtt"
ALIGNED="$WORK/aligned.vtt"
FILTER2="$WORK/final-filtered.vtt"
PY="$DIR/whisperx-venv/bin/python"
ASR_MODEL="$("$PY" "$DIR/setup/feature_manager.py" get asr-model)"
AUDIO_ENABLED="$("$PY" "$DIR/setup/feature_manager.py" get audio-enabled)"
if [[ -f "$DIR/.state/offline.enabled" ]] && [[ "$(<"$DIR/.state/offline.enabled")" == "1" ]]; then
    export WHISPER_OFFLINE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PIP_NO_INDEX=1
    if ! bash "$DIR/updater.sh" --quick-check >/dev/null 2>&1; then
        echo "[ERROR] Offline Mode bật nhưng dependency/model thiếu. Không truy cập mạng."
        exit 2
    fi
fi
AUDIO_PRESET="$("$PY" "$DIR/setup/feature_manager.py" get audio-preset)"

echo "=========================================="
echo "CHẾ ĐỘ 1: MP4 -> MP3 + VTT"
echo "=========================================="
echo "Nguồn: $SOURCE"

echo
echo "===== 1. FFMPEG TÁCH MP3 ====="

ffmpeg -hide_banner -loglevel warning -nostdin -y \
    -i "$SOURCE" -map 0:a:0 -vn \
    -c:a libmp3lame -q:a 2 "$RAW_MP3"

[[ -s "$RAW_MP3" ]] || {
    echo "[ERROR] Không tạo được MP3."
    exit 1
}

echo
if [[ "$AUDIO_ENABLED" == "1" ]]; then
    echo "===== TIỀN XỬ LÝ AUDIO CHO NHẬN DIỆN ====="
    ASR_AUDIO="$WORK/asr-preprocessed.wav"
    "$PY" "$DIR/setup/audio_preprocessor.py" "$RAW_MP3" "$ASR_AUDIO" --preset "$AUDIO_PRESET"
fi

ASR_STEM="$(basename "${ASR_AUDIO%.*}")"
ASR_VTT="$WORK/$ASR_STEM.vtt"
echo "===== 2. WHISPER $ASR_MODEL NHẬN DIỆN ====="

"$DIR/venv/bin/whisper" "$ASR_AUDIO" \
    --model "$ASR_MODEL" \
    --language Vietnamese \
    --task transcribe \
    --condition_on_previous_text False \
    --output_format vtt \
    --output_dir "$WORK"

[[ -s "$ASR_VTT" ]] || {
    echo "[ERROR] Whisper không tạo được VTT."
    exit 1
}
if [[ "$ASR_VTT" != "$RAW_VTT" ]]; then
    cp -- "$ASR_VTT" "$RAW_VTT"
fi

echo

echo "===== 3. LỌC VTT LẦN 1: SAU WHISPER ====="

python3 -u "$DIR/subtitle_filter.py" "$RAW_VTT" "$FILTER1"

[[ -s "$FILTER1" ]] || {
    echo "[ERROR] Lọc lần 1 thất bại."
    exit 1
}

echo
echo "===== 4. WHISPERX CĂN CHỈNH ====="

OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 \
"$DIR/whisperx-venv/bin/python" -u \
    "$DIR/subtitle_pipeline.py" "$ASR_AUDIO" "$FILTER1" "$ALIGNED"

[[ -s "$ALIGNED" ]] || {
    echo "[ERROR] WhisperX không tạo được VTT."
    exit 1
}

echo
echo "===== 5. LỌC VTT LẦN 2: SAU WHISPERX ====="

python3 -u "$DIR/subtitle_filter.py" "$ALIGNED" "$FILTER2"

[[ -s "$FILTER2" ]] || {
    echo "[ERROR] Lọc lần 2 thất bại."
    exit 1
}

echo
echo "===== 6. KIỂM TRA VÀ XUẤT MP3 + VTT ====="

exec 9>"$DIR/.whisper-publish.lock"
flock 9

[[ -e "$FINAL_MP3" ]] && OLD_MP3=1
[[ -e "$FINAL_VTT" ]] && OLD_VTT=1

COMMIT_STARTED=1

if [[ "$OLD_MP3" == 1 ]]; then
    mv -- "$FINAL_MP3" "$WORK/.previous.mp3"
fi

if [[ "$OLD_VTT" == 1 ]]; then
    mv -- "$FINAL_VTT" "$WORK/.previous.vtt"
fi

mv -- "$RAW_MP3" "$FINAL_MP3"
mv -- "$FILTER2" "$FINAL_VTT"

[[ -s "$FINAL_MP3" && -s "$FINAL_VTT" ]] || {
    echo "[ERROR] Kiểm tra đầu ra thất bại."
    exit 1
}

SUCCESS=1

echo
echo "========== CHẾ ĐỘ 1 HOÀN TẤT =========="
echo "MP3: $FINAL_MP3"
echo "VTT: $FINAL_VTT"
echo "MP4 gốc được giữ nguyên."
