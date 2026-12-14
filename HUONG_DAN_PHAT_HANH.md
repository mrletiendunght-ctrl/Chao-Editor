# Phát hành và tự cập nhật

Người dùng cài bằng `Chao-Editor-Setup.exe`. Mỗi lần mở, phần mềm hỏi GitHub (ở nền, không làm chậm việc mở file) xem có bản mới không và đề nghị cập nhật.

## Chuẩn bị (một lần)

1. Kho GitHub công khai `mrletiendunght-ctrl/Chao-Editor` (tài khoản `mr.letiendung.ht`), có bật **Add README**. Kho này **chỉ chứa file cài đặt**, không đưa mã nguồn lên.
2. Bật **xác minh 2 bước** cho tài khoản GitHub: ai chiếm được tài khoản có thể đẩy phần mềm độc xuống máy người dùng.
3. Cài **Inno Setup 6**.

## Mỗi lần ra bản mới

1. Mở `version.py`, tăng `VERSION` (ví dụ `1.1` thành `1.2`).
2. Chạy `build_release.ps1`. Kết quả: thư mục chương trình `dist\Chao Editor\` và file cài `dist\Chao-Editor-Setup.exe`.
3. Trên GitHub, vào kho trên, chọn **Releases → Draft a new release**:
   - **Choose a tag**: gõ `v1.2` (đúng số phiên bản, có chữ `v`), chọn *Create new tag*.
   - Kéo file `Chao-Editor-Setup.exe` vào ô đính kèm. **Không đổi tên file.** Đợi tải xong.
   - Ô mô tả: ghi những gì thay đổi, người dùng sẽ thấy. Thêm `[bắt buộc]` nếu không cho bỏ qua.
   - Bấm **Publish release**.

## Lưu ý

- Chỉ bản đã có tính năng tự cập nhật (từ 1.1, cài bằng file Setup) mới tự nhận bản mới. Ai đang giữ file `.exe` cũ phải cài lại một lần.
- Người dùng bỏ lỡ nhiều bản (ví dụ đang dùng 1.2, đã có 1.3, 1.4, 1.5) thì được cài **thẳng bản mới nhất**, không phải cài lần lượt. Họ thấy ghi chú của tất cả các bản đã bỏ lỡ. Nếu một bản bất kỳ trong số đó có `[bắt buộc]` thì việc cập nhật lên bản mới nhất cũng là bắt buộc.
- Vì vậy **không xóa các bản phát hành cũ** trên GitHub (ghi chú của chúng vẫn được dùng), và bản phát hành nào cũng phải là file cài đặt đầy đủ (như hiện nay).
- Bản phát hành chưa đính kèm xong file cài đặt thì bị bỏ qua, người dùng nhận bản cao nhất đã có file.
- Phần mềm chỉ cài file khi mã SHA-256 khớp với mã GitHub công bố.
- Mất mạng thì bỏ qua việc kiểm tra cập nhật.
- Đăng nhập và danh sách Gần đây được giữ nguyên khi cập nhật.
- File chưa ký số nên Windows có thể hiện cảnh báo khi cài lần đầu.
- Từ bản 1.7 chương trình được đóng gói dạng thư mục (`--onedir`) thay vì một file `.exe` duy nhất, để mở nhanh (khoảng 0,5 giây thay vì hơn 10 giây). Bộ cài tự xóa thư mục `_internal` cũ khi cập nhật. Chỉ phát hành file Setup, không phát hành riêng file `Chao Editor.exe` (nó không chạy được nếu thiếu thư mục `_internal`).
- Khi mở phần mềm, nếu đã đăng nhập và còn trong hạn 7 ngày dùng không mạng thì cửa sổ và file mở ngay, việc kiểm tra quyền sử dụng chạy ở nền; tài khoản bị chặn sẽ nhận thông báo và phần mềm đóng lại (vẫn hỏi lưu file đang sửa).
