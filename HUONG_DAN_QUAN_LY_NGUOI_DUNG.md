# Quản lý người dùng Chao Editor bằng Google Sheet

Khi mở phần mềm lần đầu, người dùng nhập email và mã 6 số được gửi vào hộp thư. Email được ghi vào tab **Chao Editor** và họ dùng được ngay. Muốn chặn ai, bạn đổi cột **Trạng thái** của họ thành **Chặn**.

Chưa điền `license_config.py` thì phần mềm vẫn chạy bình thường, **không yêu cầu đăng nhập**.

## 0. Khóa quyền chia sẻ của sheet (làm trước)

Trong Google Sheet, bấm **Chia sẻ** và xem mục **Quyền truy cập chung**. Nếu là "Bất kỳ ai có đường liên kết", người có link sẽ xem được danh sách email; nếu họ được quyền sửa thì tự bỏ chặn được. Nên chọn **Bị hạn chế**.

Nếu công cụ khác của bạn (XBCOPY, MVK, DMEP…) đang đọc sheet này qua link công khai, đổi quyền có thể làm chúng ngừng chạy. Khi đó hãy tạo một sheet riêng, để **Bị hạn chế**, và thay `SHEET_ID` trong `server/Code.gs`.

## 1. Cài máy chủ (Apps Script)

1. Mở <https://script.google.com> bằng tài khoản **sở hữu sheet**, tạo **Dự án mới**. Không dán chung vào script của công cụ khác.
2. Xóa nội dung có sẵn, dán toàn bộ file `server/Code.gs`. Lưu.
3. **Triển khai → Tùy chọn triển khai mới → Ứng dụng web**:
   - Thực thi bằng tên: **Tôi**
   - Người có quyền truy cập: **Bất kỳ ai**
4. Cấp quyền khi Google hỏi: đọc/sửa bảng tính và **gửi email bằng tên bạn** (để gửi mã).
5. Sao chép **URL ứng dụng web** (kết thúc bằng `/exec`).

Khi sửa script về sau: **Triển khai → Quản lý các lần triển khai → sửa → Phiên bản mới**, để giữ nguyên URL.

Giới hạn gửi mã: Google cho tài khoản thường khoảng 100 email/ngày. Script tự giới hạn 60 mã/ngày, 5 mã/ngày cho một email và 1 mã mỗi phút. Sửa các số này ở đầu `Code.gs`.

## 2. Điền vào phần mềm

Mở `license_config.py`:

```python
SERVER_URL = "https://script.google.com/macros/s/xxxx/exec"
```

Mở phần mềm, đăng nhập thử, rồi kiểm tra tab **Chao Editor** có dòng mới.

## 3. Giao cho người khác

Giao bản **.exe** (xem `README.md`), không giao mã nguồn: người có file `.py` có thể xóa đoạn kiểm tra. File `.exe` khó sửa hơn nhưng **không chống được người cố tình bẻ khóa**.

## Cách quản lý trên sheet

| Cột | Ý nghĩa |
|---|---|
| Email | Email đã xác nhận bằng mã |
| Tên máy | Mỗi máy một dòng |
| Ngày đăng ký, Lần mở gần nhất, Phiên bản | Tự cập nhật |
| Trạng thái | **Cho phép** hoặc **Chặn** |

- Ghi **Chặn** ở một dòng là chặn email đó trên **mọi máy**. Muốn mở lại, mọi dòng của email đó phải là **Cho phép**.
- Chặn có hiệu lực ở **lần mở phần mềm kế tiếp**; phiên đang mở vẫn dùng được đến khi đóng.
- Máy không có mạng dùng tiếp được tối đa **7 ngày** kể từ lần kiểm tra cuối.
- Xóa một dòng thì máy đó phải đăng nhập lại (không phải là chặn).
- **Mỗi email dùng tối đa 2 máy** (số `MAX_MACHINES` trong `Code.gs`). Người dùng đổi máy: xóa dòng của máy cũ để trả lại một suất. Máy được nhận biết theo **tên máy tính**, nên hai máy trùng tên bị tính là một.

## Thông tin được thu thập

Email, tên máy tính, phiên bản phần mềm và thời điểm mở. Màn hình đăng nhập có thông báo điều này cho người dùng. Phần mềm không nhận mật khẩu và không gửi nội dung file.
