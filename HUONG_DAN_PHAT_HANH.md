# Phát hành và tự cập nhật

Người dùng cài bằng `Chao-Editor-Setup.exe`. Mỗi lần mở, phần mềm hỏi GitHub xem có bản mới không và đề nghị cập nhật.

## Chuẩn bị (một lần)

1. Kho GitHub công khai `mrletiendunght-ctrl/Chao-Editor` (tài khoản `mr.letiendung.ht`), có bật **Add README**. Kho này **chỉ chứa file cài đặt**, không đưa mã nguồn lên.
2. Bật **xác minh 2 bước** cho tài khoản GitHub: ai chiếm được tài khoản có thể đẩy phần mềm độc xuống máy người dùng.
3. Cài **Inno Setup 6**.

## Mỗi lần ra bản mới

1. Mở `version.py`, tăng `VERSION` (ví dụ `1.1` thành `1.2`).
2. Chạy `build_release.ps1`. Kết quả: `dist\Chao-Editor-Setup.exe`.
3. Trên GitHub, vào kho trên, chọn **Releases → Draft a new release**:
   - **Choose a tag**: gõ `v1.2` (đúng số phiên bản, có chữ `v`), chọn *Create new tag*.
   - Kéo file `Chao-Editor-Setup.exe` vào ô đính kèm. **Không đổi tên file.** Đợi tải xong.
   - Ô mô tả: ghi những gì thay đổi, người dùng sẽ thấy. Thêm `[bắt buộc]` nếu không cho bỏ qua.
   - Bấm **Publish release**.

## Lưu ý

- Chỉ bản đã có tính năng tự cập nhật (từ 1.1, cài bằng file Setup) mới tự nhận bản mới. Ai đang giữ file `.exe` cũ phải cài lại một lần.
- Phần mềm chỉ cài file khi mã SHA-256 khớp với mã GitHub công bố.
- Mất mạng thì bỏ qua việc kiểm tra cập nhật.
- Đăng nhập và danh sách Gần đây được giữ nguyên khi cập nhật.
- File chưa ký số nên Windows có thể hiện cảnh báo khi cài lần đầu.
