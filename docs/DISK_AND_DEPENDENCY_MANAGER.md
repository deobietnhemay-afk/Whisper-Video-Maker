# Disk Manager và Dependency Version Manager

## Mở công cụ

Chạy `bash video-maker.sh`, chọn `3) Bảo trì (dung lượng / dependency)`.

## Disk Manager

- `1) Báo cáo`: xem kích thước source, Python environments, Whisper model cache, Hugging Face repositories, pip cache, temp, MP3/VTT thành phẩm và MP4 đầu ra.
- `2) Dọn`: chỉ đề xuất xóa thư mục tạm Whisper đúng prefix, cũ ít nhất 72 giờ và không bị tiến trình cùng user sử dụng. Mỗi lần dọn đều cần xác nhận.
- Pip cache là cache dùng chung của tài khoản; chỉ xóa khi xác nhận riêng.
- Model cache, venv, MP3/MP4/VTT/ASS và `.whisper-stage` không bị dọn.

Mặc định các job dùng `/tmp`. Có thể chuyển file tạm sang phân vùng khác:

```bash
mkdir -p "$HOME/Videos/whisper-temp"
WHISPER_TEMP_DIR="$HOME/Videos/whisper-temp" bash ~/Whisper/video-maker.sh
```

Trước khi tạo FLAC ghép nhiều hoặc render MP4, chương trình ước lượng dung lượng tạm cần dùng. Nếu còn thiếu, mặc định dừng và hỏi xác nhận. Ước lượng phụ thuộc codec và nội dung âm thanh, không phải kích thước đầu ra được bảo đảm chính xác.

Có thể dùng `WHISPER_ALLOW_LOW_DISK=1` để bỏ qua cảnh báo khi đã tự kiểm tra dung lượng. Chỉ dùng khi hiểu rủi ro đầy ổ.

## Dependency Version Manager

- `3) Kiểm tra`: so sánh phiên bản cài thực tế với snapshot local.
- `4) Tạo snapshot`: chỉ lưu sau khi `pip check` và import thành phần cốt lõi đều đạt.
- `5) Cập nhật snapshot`: ghi nhận bộ phiên bản mới sau khi đã xác minh.
- `6) Khôi phục`: cài lại đúng phiên bản trong snapshot; yêu cầu cùng Python major/minor, cùng nền tảng/kiến trúc, xác nhận thủ công và còn ít nhất 4 GB trống.

Snapshot được lưu trong `.state/dependency-locks/`, bị Git bỏ qua vì phụ thuộc môi trường cụ thể. Nó không tự đẩy lên GitHub và không thay thế lockfile phát hành đa nền tảng.

Khôi phục không tự gỡ package thừa, không xóa model/cache/media và không chạy nâng cấp hàng loạt. PyTorch được lấy từ kho CPU chính thức; các package còn lại lấy từ PyPI. Nếu restore thất bại hoặc kiểm tra import/pip không đạt, chương trình thử đưa môi trường về các phiên bản trước thao tác. Nếu rollback cũng thất bại, cần kiểm tra môi trường thủ công.

Dependency drift chỉ được báo cáo; app không tự nâng cấp hoặc tự hạ phiên bản khi mở chương trình.
