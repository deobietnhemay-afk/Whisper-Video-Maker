# HƯỚNG DẪN SỬ DỤNG WHISPER VIDEO MAKER (LINUX)

Mở chương trình bằng:

```bash
cd ~/Whisper && bash video-maker.sh
```


> **Điều khiển màn hình hướng dẫn:** Cuối mỗi trang hiển thị số trang dạng `TRANG 1/4`. Nhập `2` rồi Enter để sang trang tiếp, `1` rồi Enter để quay lại trang trước, hoặc `0` rồi Enter (cũng có thể nhập `Q`) để về menu chính.

## 1. Chọn đúng chế độ: đây là phần quan trọng nhất

### 1) MP4 → MP3 + VTT

Dùng khi bạn có **video MP4** và muốn tách âm thanh, nhận diện lời nói/lời hát để tạo phụ đề.

- Chọn một MP4 trong `~/Downloads`.
- Chương trình tạo một MP3 và một VTT tương ứng.
- MP4 gốc được giữ nguyên.
- MP3 được lưu trong `~/Videos/bán thành phẩm mp3`.
- VTT được lưu trong `~/Videos/bán thành phẩm vtt`.
- Tên MP3/VTT được đánh số tự động; cùng số là cùng một cặp, ví dụ `1.mp3` đi với `1.vtt`.

### 2) MP3 + VTT → MP4

Dùng khi **đã có MP3 và VTT**, muốn dựng video có phụ đề.

Có hai cách:

- **Ghép một cặp:** chọn một MP3 và một VTT. Kết quả là một MP4. Chú ý: sau khi MP4 được tạo và kiểm tra thành công, hai file MP3/VTT đã chọn sẽ bị xóa. Nếu hủy hoặc xử lý thất bại, chúng được giữ lại.
- **Ghép nhiều cặp thành một MP4:** chọn từ hai MP3 trở lên. Chương trình tự tìm VTT trùng tên (ví dụ `1.mp3` ↔ `1.vtt`), theo đúng thứ tự bạn chọn. Kết quả là **một MP4 dài duy nhất**. Tất cả MP3/VTT gốc được giữ nguyên.

### 4) Hàng đợi xử lý (Batch Queue)

Batch Queue dùng khi muốn xử lý nhiều việc tự động lần lượt. Nó **không nối tất cả bài thành một video**.

- **Batch 1 – nhiều MP4 → MP3 + VTT:** mỗi MP4 tạo một cặp MP3/VTT riêng. MP4 nguồn được giữ nguyên.
- **Batch 2 – nhiều cặp MP3/VTT → nhiều MP4 riêng:** mỗi cặp tạo một MP4 riêng. Chương trình tự tìm VTT cùng tên; MP3/VTT nguồn được giữ nguyên.

## 2. Phân biệt hai kiểu “nhiều file”

Ví dụ có ba cặp:

```text
1.mp3 + 1.vtt
2.mp3 + 2.vtt
3.mp3 + 3.vtt
```

- **Mode 2 → Ghép nhiều cặp:** nối cả ba bài thành **một** video `1.mp4`.
- **Batch Queue → Batch 2:** tạo **ba** video riêng: `1.mp4`, `2.mp4`, `3.mp4`.

Nếu muốn một video nhạc dài, chọn **2 → 2**. Nếu muốn mỗi bài một video, chọn **4 → 2**.

## 3. Bảo trì (menu chính → 3)

1. **Báo cáo dung lượng:** chỉ xem dung lượng ổ đĩa, thư mục dự án, model cache, pip cache, file tạm và thư mục đầu ra; không xóa gì.
2. **Dọn thư mục tạm cũ:** tìm thư mục tạm Whisper cũ (mặc định hơn 72 giờ), kiểm tra tiến trình đang dùng và hỏi xác nhận trước khi xóa. Không xóa model, môi trường Python, MP3, MP4, VTT hay ASS. Pip cache là phần riêng và chỉ xóa khi được hỏi xác nhận.
3. **Kiểm tra dependency:** so sánh phiên bản thư viện đang cài với snapshot đã lưu.
4. **Tạo snapshot lần đầu:** lưu danh sách phiên bản thư viện hiện tại làm mốc. Nên làm khi Whisper đang chạy ổn định.
5. **Cập nhật snapshot:** thay mốc cũ bằng các phiên bản hiện tại sau khi bạn chủ động thay đổi và đã kiểm tra chúng hoạt động tốt.
6. **Khôi phục phiên bản đã khóa:** thử cài lại phiên bản trong snapshot. Đây là khôi phục thư viện Python, không phải khôi phục video hoặc mã nguồn. Cần đọc xác nhận trước khi thực hiện.
7. **Auto Checker:** BẬT thì mỗi lần mở app chạy kiểm tra nhanh và có thể mở Auto Setup nếu thiếu thành phần; TẮT thì bỏ qua kiểm tra/cài tự động lúc khởi động. Có thể chạy `bash updater.sh` thủ công.
8. **Updater:** cài gói cập nhật nhỏ đặt trong `~/Downloads`, hoặc rollback bản cập nhật gần nhất. Tên gói phải đúng dạng `Whisper-v3.3-update.zip` và phải được tạo cho đúng phiên bản đang cài. Chỉ tải gói từ nguồn phát hành đáng tin cậy. ZIP được chọn sẽ tự xóa sau khi thử cập nhật, kể cả khi thất bại hoặc bị từ chối.
9. **Auto Setup:** chủ động kiểm tra và cài thành phần còn thiếu. Chức năng này vẫn chạy khi Auto Checker bị tắt. Nếu Offline Mode bật, Auto Setup chỉ kiểm tra tài nguyên local, không tải qua mạng.
10. **Công cụ nâng cao:** mở các cài đặt bên dưới.

## 4. Auto Setup (Bảo trì → 9)

Dùng để chủ động kiểm tra và bổ sung dependency/model còn thiếu. Auto Setup độc lập với Auto Checker: tắt Auto Checker chỉ bỏ kiểm tra lúc khởi động, không khóa thao tác thiết lập thủ công. Khi Offline Mode bật, chỉ chạy kiểm tra local bằng chế độ `--check`; muốn tải phần còn thiếu, cần tắt Offline Mode trước.

## 5. Công cụ nâng cao (Bảo trì → 10)

1. **Tiền xử lý âm thanh:** bật/tắt chuẩn hóa âm lượng hoặc giảm nhiễu trước bước nhận diện/căn chỉnh. Mặc định TẮT. Đây không phải tách giọng hát; kết quả nhận diện có thể thay đổi.
2. **Cấu hình video xuất:** chọn YouTube ngang 1920×1080, TikTok dọc 1080×1920 hoặc video vuông 1080×1080.
3. **Kiểm tra chất lượng phụ đề:** kiểm tra cue rỗng/lỗi cấu trúc, quá ngắn/dài, chồng thời gian và vượt thời lượng audio. Cảnh báo chất lượng không tự sửa lời; lỗi cấu trúc có thể chặn render.
4. **Chọn model nhận diện:** Tiny/Base/Small/Medium/Large. Model lớn thường tốn thêm dung lượng và RAM, có thể chậm hơn. Small là mặc định hiện tại. Model nhận diện ASR khác với model căn chỉnh WhisperX.
5. **Xem thử (Preview):** chỉ xử lý và dựng 10–180 giây đầu để kiểm tra nhanh trước khi làm toàn bộ. Mặc định TẮT.
6. **Chế độ không mạng (Offline):** chặn truy cập mạng để tải model/thư viện. Chỉ bật khi các dependency và model cần dùng đã có sẵn trong cache.
7. **Tìm âm thanh trùng:** quét thư mục MP3 bán thành phẩm và Downloads. Chế độ nhanh so byte file; chế độ đầy đủ so âm thanh PCM giải mã qua FFmpeg. Chỉ báo cáo, không tự xóa hoặc di chuyển file.
8. **Hồ sơ cấu hình dự án (Project Profiles):** áp dụng cấu hình có sẵn như Balanced/TikTok/YouTube/Square hoặc lưu/xóa cấu hình cá nhân. Hồ sơ kết hợp model nhận diện, cấu hình xuất, tiền xử lý, kiểm tra phụ đề và Preview.

## 6. Một số thuật ngữ dễ nhầm

- **MP3:** file âm thanh.
- **VTT:** file phụ đề có nội dung và mốc thời gian.
- **MP4:** video đầu ra.
- **Một cặp MP3/VTT:** hai file cùng tên, ví dụ `2.mp3` và `2.vtt`.
- **Whisper/ASR:** nhận diện từ âm thanh thành văn bản.
- **WhisperX/Alignment:** căn mốc thời gian cho văn bản đã có; không tự sửa chữ Whisper nhận sai.
- **Snapshot dependency:** bản ghi phiên bản thư viện Python đang cài, không phải bản sao lưu toàn bộ dự án.
- **Updater:** cài bản vá mã nguồn nhỏ; khác với Auto Checker, vốn kiểm tra dependency/model khi mở ứng dụng.

## 7. An toàn dữ liệu và dung lượng

- Disk Manager không tự xóa model, venv hoặc file media. Lệnh dọn chỉ xử lý thư mục tạm Whisper cũ và có xác nhận.
- Batch Queue giữ file nguồn.
- Ghép nhiều cặp thành một MP4 giữ file nguồn.
- Ghép một cặp Mode 2 xóa MP3/VTT đã chọn chỉ sau khi MP4 hoàn thành và được kiểm tra thành công.
- Nếu thiếu dung lượng khi tạo FLAC/MP4, chương trình có thể dừng và hỏi trước khi tiếp tục. Có thể chuyển vùng tạm sang ổ khác bằng `WHISPER_TEMP_DIR=/duong/dan`.
- ZIP cập nhật không chứa model hoặc môi trường Python; không tải lại model nếu cache hợp lệ.
