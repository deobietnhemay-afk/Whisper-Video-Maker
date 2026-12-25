#!/usr/bin/env bash

cd "$HOME/Whisper" || exit 1

FAIL=0
TMP="$(mktemp -d /tmp/whisper-check.XXXXXX)"

cleanup() {
    rm -rf -- "$TMP"
}
trap cleanup EXIT

check() {
    if "$@"; then
        echo "[OK] $1"
    else
        echo "[FAIL] $1"
        FAIL=$((FAIL + 1))
    fi
}

echo "=========================================="
echo "       WHISPER VIDEO MAKER - LAYER 3"
echo "=========================================="

echo
echo "===== 1. KIỂM TRA BASH ====="

for f in ./*.sh; do
    if bash -n "$f"; then
        echo "[OK] $f"
    else
        echo "[FAIL] $f"
        FAIL=$((FAIL + 1))
    fi
done

echo
echo "===== 2. KIỂM TRA PYTHON ====="

if whisperx-venv/bin/python -m py_compile ./*.py setup/*.py tests/*.py; then
    echo "[OK] Tất cả Python source và tests"
else
    echo "[FAIL] Python compile"
    FAIL=$((FAIL + 1))
fi

echo
echo "===== 3. KIỂM TRA WHISPER VÀ WHISPERX ====="

venv/bin/python -c "import whisper; print('Whisper:', whisper.__file__)"
if [ $? -ne 0 ]; then
    FAIL=$((FAIL + 1))
fi

whisperx-venv/bin/python -c "import whisperx, torch; print('WhisperX:', whisperx.__file__); print('Torch:', torch.__version__); print('CUDA:', torch.cuda.is_available())"
if [ $? -ne 0 ]; then
    FAIL=$((FAIL + 1))
fi

echo
echo "===== 4. KIỂM TRA BỘ LỌC ====="

python3 - "$TMP" <<'PY'
import importlib.util
import sys
from pathlib import Path

root = Path.home() / "Whisper"
spec = importlib.util.spec_from_file_location(
    "subtitle_pipeline",
    root / "subtitle_pipeline.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

clean = module.clean_text(
    "Em vẫn nhớ [âm nhạc] những ngày tháng bên nhau"
)

assert "[âm nhạc]" not in clean.lower(), clean
assert "Em vẫn nhớ" in clean, clean

ad = module.clean_text(
    "Đừng quên đăng ký kênh để xem video mới"
)
assert ad == "", repr(ad)

long_text = (
    "Em vẫn nhớ những ngày tháng bên nhau "
    "và những kỷ niệm đẹp không thể phai mờ"
)
cues = [{
    "start": 0.0,
    "end": 5.0,
    "text": long_text
}]
merged = module.merge_cues(cues)

assert len(merged) == 1
assert len(merged[0]["text"].split()) > 8

print("[OK] Xóa nhãn âm thanh")
print("[OK] Nhận diện mẫu quảng cáo")
print("[OK] Không ép chia cứng 8 từ")
print("[OK] Giữ cụm lời dài")
PY

if [ $? -ne 0 ]; then
    echo "[FAIL] Bộ lọc phụ đề"
    FAIL=$((FAIL + 1))
fi

echo
echo "===== 5. KIỂM TRA VTT SANG ASS ====="

cat > "$TMP/test.vtt" <<'VTT'
WEBVTT

00:00:00.000 --> 00:00:06.000
Em vẫn nhớ những ngày tháng bên nhau và những kỷ niệm đẹp

VTT

if python3 process_subtitle.py "$TMP/test.vtt" "$TMP/test.ass"; then
    if grep -q "Em vẫn nhớ những ngày tháng bên nhau và những kỷ niệm đẹp" "$TMP/test.ass"; then
        echo "[OK] ASS giữ nguyên cụm lời dài"
    else
        echo "[FAIL] Nội dung ASS không đúng"
        FAIL=$((FAIL + 1))
    fi
else
    echo "[FAIL] Chuyển VTT sang ASS"
    FAIL=$((FAIL + 1))
fi

echo
echo "===== 6. KIỂM TRA FFmpeg ====="

if ffmpeg -hide_banner -filters 2>/dev/null | grep -q subtitles; then
    echo "[OK] FFmpeg có bộ lọc subtitles"
else
    echo "[FAIL] FFmpeg thiếu subtitles/libass"
    FAIL=$((FAIL + 1))
fi

if ffmpeg -hide_banner -encoders 2>/dev/null | grep -q libx264; then
    echo "[OK] H.264 libx264"
else
    echo "[FAIL] Thiếu libx264"
    FAIL=$((FAIL + 1))
fi

echo
echo "===== 7. KIỂM TRA MENU VÀ AN TOÀN FILE ====="

grep -q 'mode1-worker.sh' video-maker.sh &&
    echo "[OK] Menu gọi worker chế độ 1" ||
    { echo "[FAIL] Worker chế độ 1"; FAIL=$((FAIL + 1)); }

grep -q 'mode2-worker.sh' video-maker.sh &&
    echo "[OK] Menu gọi worker chế độ 2 đơn" ||
    { echo "[FAIL] Worker chế độ 2 đơn"; FAIL=$((FAIL + 1)); }

grep -q 'mode2-multi-worker.sh' video-maker.sh &&
    echo "[OK] Menu gọi worker ghép nhiều cặp" ||
    { echo "[FAIL] Worker ghép nhiều cặp"; FAIL=$((FAIL + 1)); }

grep -q -- '--quick-check' video-maker.sh &&
    echo "[OK] Tự kiểm tra dependency trước khi mở menu" ||
    { echo "[FAIL] Auto setup preflight"; FAIL=$((FAIL + 1)); }

grep -q 'Các MP3/VTT nguồn được giữ nguyên' mode2-multi-worker.sh &&
    echo "[OK] Ghép nhiều không xóa file nguồn" ||
    { echo "[FAIL] Bảo toàn file nguồn khi ghép nhiều"; FAIL=$((FAIL + 1)); }

grep -q 'rm -f -- "$MP3"' mode2-worker.sh &&
    grep -q 'rm -f -- "$VTT"' mode2-worker.sh &&
    echo "[OK] Chỉ xóa MP3/VTT đã chọn sau khi dựng thành công" ||
    { echo "[FAIL] Cơ chế xóa đầu vào"; FAIL=$((FAIL + 1)); }

if grep -Eq 'nohup|setsid' video-maker.sh; then
    echo "[FAIL] Có lệnh chạy tách nền trái với chế độ Konsole hiện tại"
    FAIL=$((FAIL + 1))
else
    echo "[OK] Worker chạy foreground, log hiển thị trong Konsole"
fi

echo
echo "===== 8. FILE MEDIA HIỆN CÓ ====="

for d in "$HOME/Downloads" \
         "$HOME/Videos/bán thành phẩm mp3" \
         "$HOME/Videos/bán thành phẩm vtt"; do
    echo
    echo "$d"
    find "$d" -maxdepth 1 -type f \
        \( -iname '*.mp4' -o -iname '*.mp3' -o -iname '*.vtt' \) \
        -printf '%f (%s bytes)\n' 2>/dev/null
done

echo
echo "=========================================="

if [ "$FAIL" -eq 0 ]; then
    echo "KẾT QUẢ: TẤT CẢ KIỂM TRA TĨNH ĐẠT"
else
    echo "KẾT QUẢ: CÓ $FAIL KIỂM TRA THẤT BẠI"
fi

echo "=========================================="

exit "$FAIL"
