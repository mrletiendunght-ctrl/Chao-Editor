# Chao Editor

Ứng dụng đọc và chỉnh sửa PDF cho Windows. Giao diện menu và thanh công cụ, mở nhiều file cùng lúc, mỗi file một tab.

## Giao diện

- **Thanh menu**: Tệp, Sửa, Trang, Xem, Trợ giúp. Menu chứa đầy đủ mọi chức năng.
- **Thanh công cụ**: Mở, Lưu, Xuất sang PDF, Nối PDF | Hoàn tác | Chọn vùng, Sao chép, Cắt, Dán vùng | Chèn PDF, Xóa, Xoay, Đưa trang lên / xuống.
- **Danh sách thumbnail** bên trái: nhấp để chuyển trang, kéo thả để đổi thứ tự trang.
- **Thanh điều hướng** dưới cùng: trang đầu / trước / sau / cuối, ô trang (chọn trong danh sách hoặc gõ số rồi nhấn Enter), thu phóng, toàn màn hình.
- **Tab Bắt đầu**:
  - Bên trái là danh sách **Gần đây** (tối đa 30 file): nhấp để mở; nút ✕ hoặc chuột phải để xóa một mục; **Xóa tất cả** để làm trống. Chỉ xóa khỏi danh sách, file trên máy vẫn còn.
  - Bên phải là bốn thẻ: **Mở PDF**, **Đọc file Office**, **Nối file PDF**, **Xuất sang PDF**.

## Chức năng và phím tắt

| Nhóm | Chức năng | Phím tắt |
|---|---|---|
| Tệp | Mở file trong tab mới | Ctrl+O |
| Tệp | Lưu / Lưu thành | Ctrl+S / Ctrl+Shift+S |
| Tệp | In | Ctrl+P |
| Tệp | Thêm máy in mạng | |
| Tệp | Nối nhiều file PDF | Ctrl+M |
| Tệp | Xuất sang PDF hàng loạt | Ctrl+E |
| Tệp | Đóng tab / Thoát | Ctrl+W / Ctrl+Q |
| Sửa | Hoàn tác | Ctrl+Z |
| Sửa | Bật/tắt chế độ Chọn vùng | Ctrl+B |
| Sửa | Sao chép / Cắt / Dán vùng | Ctrl+C / Ctrl+X / Ctrl+V |
| Sửa | Xóa nội dung trong vùng đã chọn | Delete |
| Sửa | Xóa vùng, Chọn chữ, Chèn chữ, Vẽ đường, Ghi chú | |
| Trang | Chèn trang từ PDF khác | Ctrl+I |
| Trang | Xóa một hoặc nhiều trang bất kỳ (tích chọn hoặc gõ 1, 3, 5-8) | Ctrl+Del |
| Trang | Xoay trang 90° | Ctrl+R |
| Trang | Đưa trang lên / xuống | Ctrl+Up / Ctrl+Down |
| Xem | Trang trước / sau | PgUp / PgDown |
| Xem | Phóng to / thu nhỏ | Ctrl+= / Ctrl+- |
| Xem | Tab tiếp theo | Ctrl+Tab |
| Xem | Toàn màn hình | F11 |

## Mở và lưu file

- Mở bằng Ctrl+O hoặc kéo thả file vào cửa sổ.
- Đọc file Office: thẻ **Đọc file Office** hoặc menu **Tệp → Mở file Office…** (chọn được nhiều file).
- Mở được PDF, PowerPoint (`.ppt`, `.pptx`, `.pptm`, `.pps`, `.ppsx`, `.odp`), Word (`.doc`, `.docx`, `.docm`, `.rtf`, `.odt`, `.dot`, `.dotx`) và Excel (`.xls`, `.xlsx`, `.xlsm`, `.xlsb`, `.csv`, `.ods`).
- File Office được chuyển sang PDF tạm rồi mở để đọc; không sửa được nội dung như trong Word / Excel / PowerPoint. Khi lưu, phần mềm hỏi nơi lưu file PDF; file gốc không bị thay đổi.
- PDF có mật khẩu: phần mềm hỏi mật khẩu khi mở. Khi lưu, file giữ mật khẩu đó và các hạn chế quyền (mã hóa AES-256). Nếu mở bằng mật khẩu chủ sở hữu thì file lưu ra dùng mật khẩu này để mở.
- Mỗi file có lịch sử hoàn tác riêng, tối đa 20 bước.
- Đóng tab hoặc thoát khi còn thay đổi chưa lưu thì phần mềm hỏi có lưu không.

## Xem trang

- Mức thu phóng: 25, 50, 75, 100, 125, 150, 200, 300, 400, 600, 800, 1200, 1600%. Trang được vẽ lại theo đúng mức zoom và độ phân giải màn hình nên luôn nét.
- **Ctrl + lăn chuột** để phóng to, thu nhỏ quanh vị trí con trỏ.
- **Giữ chuột trái và kéo** (khi không bật chế độ chỉnh sửa) hoặc **giữ con lăn và kéo** (mọi chế độ) để di chuyển trang.
- Trang và thumbnail được vẽ song song ở nhiều tiến trình nền (tận dụng các nhân CPU, file `fast_render.py`), vẽ sẵn trang trước/sau, nên giao diện không bị đơ khi mở file nặng.
- Lăn chuột quá đầu hoặc cuối trang để chuyển sang trang trước hoặc sau.

## Chỉnh sửa trên trang

Chọn công cụ trong menu **Sửa** để bật (Chọn vùng có sẵn trên thanh công cụ); chọn lại để tắt.

| Công cụ | Cách dùng | Kết quả |
|---|---|---|
| Chọn vùng | Kéo chuột khoanh vùng | Dùng cho sao chép, cắt, xóa |
| Xóa vùng | Khoanh vùng, nhấn **Xóa** (Delete) | Xóa chữ, hình và đường trong vùng |
| Chọn chữ | Kéo qua chữ cần xóa (được tô vàng), nhấn **Xóa** | Chỉ xóa chữ, giữ nguyên đường và hình |
| Chèn chữ | Nhấp vào vị trí, nhập nội dung (nhiều dòng được) | Chữ Arial 12, màu đen, hỗ trợ tiếng Việt |
| Vẽ đường | Kéo từ điểm đầu đến điểm cuối | Đường thẳng màu đen |
| Ghi chú | Khoanh vùng, nhập ghi chú | Khung đỏ kèm biểu tượng ghi chú |

Vùng đã chọn có thể chỉnh lại: kéo cạnh hoặc góc để co giãn, kéo bên trong để di chuyển.

### Chọn trang áp dụng

Khi xóa, cắt, dán, chèn chữ, vẽ đường hoặc ghi chú, phần mềm hỏi phạm vi: **Trang hiện tại**, **Tất cả các trang** hoặc **Nhập danh sách trang** (ví dụ `1-5, 8, 10-12`). Một lần áp dụng cho nhiều trang được tính là một bước hoàn tác.

### Sao chép / cắt / dán vùng

1. Bật **Chọn vùng** (Ctrl+B), kéo chuột trên trang để khoanh vùng.
2. Nhấn **Ctrl+C** (sao chép) hoặc **Ctrl+X** (cắt).
3. Chuyển sang trang hoặc tab khác, nhấn **Ctrl+V**, chọn phạm vi trang. Vùng được dán đúng tọa độ như lúc sao chép.

Nội dung được sao chép từ trang đang xem. Khi cắt, phạm vi trang chọn ở hộp thoại là các trang sẽ bị xóa vùng đó.

### Lưu ý khi xóa, cắt, dán

- Nội dung bị xóa là xóa hẳn khỏi trang, không phải che đi.
- **Xóa vùng** và **Cắt** xóa toàn bộ một đường kẻ nếu đường đó chạm vào vùng, kể cả phần nằm ngoài vùng.
- **Chọn chữ** xóa nguyên từ, kể cả khi vùng chỉ chạm một phần của từ.
- Vùng dán vào không sửa được như chữ gốc.
- **Dán vùng làm file đích chứa cả trang nguồn.** Phần ngoài vùng không hiển thị nhưng dữ liệu vẫn nằm trong file và có thể bị lấy ra. Không dùng cách này khi trang nguồn có thông tin cần giữ kín.

## Thao tác trang

- **Chèn PDF** (Ctrl+I): tích chọn các trang cần chèn trên thumbnail, rồi chọn vị trí: sau trang N, trước trang N hoặc cuối tài liệu. Không chèn được PDF có mật khẩu.
  - Chèn vào nhiều vị trí một lần: tích trang, chọn vị trí, bấm **Thêm đợt chèn này**; lặp lại cho đợt khác, rồi bấm **Chèn**. Ví dụ: 3 trang vào sau trang 2 và 2 trang vào sau trang 6.
  - Số trang vị trí luôn tính theo file đang mở **trước khi chèn**. Cả lần chèn là một bước hoàn tác.
- **Xóa trang**, **Xoay trang**, **Đưa trang lên / xuống**: áp dụng cho trang đang xem. Không xóa được trang cuối cùng còn lại.

## In

**In** (Ctrl+P) mở hộp thoại in có xem trước.

- **Khổ giấy:** tự lấy theo khổ đang đặt trong Thuộc tính máy in, và đổi theo khi bạn sửa ở đó. Vẫn có thể chọn khổ khác ngay trong hộp thoại.
- **Máy in:** chọn máy, khổ giấy, số bản, in theo bộ, in đen trắng. Nút **Thuộc tính** mở thiết lập in của Windows (thay đổi ở đó được Windows lưu cho máy in này).
- **Phạm vi:** vùng đang xem, trang hiện tại, tất cả, hoặc danh sách như `1,5-9,12`; lọc trang lẻ / chẵn; in ngược.
- **Mặt giấy:** in hai mặt (nếu máy hỗ trợ; mặc định theo Thuộc tính máy in, ô **In hai mặt** trong hộp thoại quyết định khi in), lật cạnh dài / ngắn, tự xoay, tự căn giữa.
- **Xử lý trang:**
  - Tỷ lệ: kích thước thật, vừa lề, chỉ thu nhỏ, tỷ lệ tự chọn; chọn khổ giấy theo kích thước trang (một khổ cho cả lệnh in, lấy theo trang đầu).
  - Chia nhiều tờ: in trang lớn ra nhiều tờ để ghép, có phần chồng mép.
  - Nhiều trang/tờ: 2, 4, 6, 9 hoặc 16 trang, có thể kẻ khung.
  - Đóng sách: 2 trang mỗi mặt, xếp thứ tự để gấp đôi.
- **Hướng giấy** và **nội dung in** (có hoặc không kèm ghi chú).
- Trang được in dưới dạng ảnh, tối đa 300 dpi (khổ rất lớn thì thấp hơn).
- **Thêm máy in mạng** (menu Tệp): mở trình thêm máy in của Windows.

## Nối file PDF (Ctrl+M)

1. Bấm **Thêm file…** và chọn nhiều file PDF cùng lúc (giữ Ctrl hoặc Shift). Có thể thêm nhiều đợt.
2. Sắp xếp bằng kéo thả hoặc nút Lên / Xuống.
3. Đặt tên file, chọn thư mục lưu, nhấn **Nối PDF**.

Cần ít nhất hai file. Nếu có file đặt mật khẩu hoặc không mở được, phần mềm báo tên file và không nối. Muốn nối một file đang mở và đã sửa, hãy lưu nó trước.

## Xuất sang PDF hàng loạt (Ctrl+E)

1. Thêm các file PDF, Word, Excel, PowerPoint. Sắp xếp bằng kéo thả hoặc nút Lên / Xuống.
2. Chọn **xuất riêng** (mỗi file một PDF) hoặc **nối tất cả thành một file** (theo thứ tự trong danh sách, tên mặc định `Tai-lieu-gop.pdf`).
3. Chọn thư mục lưu (mặc định là thư mục của file đầu tiên), nhấn **Xuất PDF**.

File đã có sẵn không bị ghi đè: file mới được thêm số, ví dụ `Ten (1).pdf`. Xong, phần mềm mở thư mục kết quả.

Word, Excel và PowerPoint được chuyển bằng Microsoft Office đã cài trên máy, nên giữ đúng định dạng. Nếu không dùng được Office, phần mềm thử LibreOffice. Nếu không có cả hai thì báo lỗi.

## Cài đặt

Yêu cầu: Windows 10/11, Python 3.10 trở lên.

```bat
cd "G:\Tool claude\TOOL EDIT PDF\PDF-Editor"
py -m pip install -r requirements.txt
```

`requirements.txt` gồm PySide6, PyMuPDF và pywin32. pywin32 chỉ dùng để điều khiển Microsoft Word / Excel / PowerPoint khi chuyển sang PDF.

## Chạy

- Nhấp đúp `run.bat`, hoặc chạy `python main.py`.
- Nhấp đúp `PDF Editor.vbs` để mở mà không hiện cửa sổ dòng lệnh.
- Kéo file vào `run.bat` để mở ngay file đó.

## Logo

Đặt file `logo.png` (hoặc `logo.ico`) vào thư mục `PDF-Editor`. Phần mềm dùng nó làm biểu tượng cửa sổ, taskbar và hiện ở trang Bắt đầu. Nên dùng ảnh vuông, từ 256 × 256 pixel.

## Tạo file .exe (chạy không cần Python)

```bat
py -m pip install pyinstaller pillow
py -m PyInstaller --noconfirm --noconsole --onefile --name "Chao Editor" --icon logo.png --add-data "logo.png;." --hidden-import win32crypt --hidden-import win32print --hidden-import win32com.client main.py
```

File chạy là `dist\Chao Editor.exe`. Nếu bật quản lý người dùng, điền `license_config.py` **trước** khi tạo.

## Cấu trúc mã nguồn

- `main.py`: giao diện, thao tác chỉnh sửa và hộp thoại xuất hàng loạt.
- `print_dialog.py`: hộp thoại in, tính bố cục và vẽ trang khi in.
- `startpage.py`: trang Bắt đầu và danh sách file gần đây.
- `licensing.py`, `license_config.py`, `server/Code.gs`: đăng nhập và chặn người dùng qua Google Sheet (xem `HUONG_DAN_QUAN_LY_NGUOI_DUNG.md`).
- `updater.py`, `version.py`, `installer.iss`, `build_release.ps1`: đóng gói và tự cập nhật (xem `HUONG_DAN_PHAT_HANH.md`).
- `pdf_ops.py`: nối PDF, tạo bộ nhớ tạm cho sao chép vùng.
- `markup.py`: tô sáng, gạch chữ, hình vẽ, chèn ảnh và biểu tượng thanh công cụ (ghi chú, bố cục trang).
- `theme.py`: giao diện sáng / tối (theo Windows), màu hiệu ứng nút và màu nền thanh công cụ.
- `converter.py`: chuyển Word, Excel, CSV, PowerPoint sang PDF (Office COM hoặc LibreOffice).
- `run.bat`, `PDF Editor.vbs`: khởi động ứng dụng.
- `requirements.txt`: thư viện cần cài.

## Giấy phép

Chao Editor là phần mềm mã nguồn mở theo **GNU AGPL-3.0** (xem `LICENSE`), vì phần mềm dùng thư viện PyMuPDF
(AGPL-3.0) của Artifex. Danh sách thành phần bên thứ ba: `THIRD_PARTY_NOTICES.md`.

- Bạn được dùng, sao chép, sửa đổi và phân phối lại, kể cả thu phí, miễn là giữ nguyên giấy phép AGPL-3.0 và
  cung cấp mã nguồn (kể cả phần đã sửa) cho người nhận.
- Bản cài đặt chính thức có hệ thống tài khoản người dùng; địa chỉ máy chủ (`SERVER_URL` trong `license_config.py`)
  được để trống trong mã nguồn công khai. Để trống thì phần mềm không yêu cầu đăng nhập.

## Mã nguồn các bản cũ

| Bản | Mã nguồn |
|---|---|
| 1.5 trở đi | nhánh `main` (mỗi bản phát hành có thẻ tương ứng) |
| 1.4 | nhánh [`ma-nguon-v1.4`](../../tree/ma-nguon-v1.4) |
| 1.3 | nhánh [`ma-nguon-v1.3`](../../tree/ma-nguon-v1.3) |
| 1.1, 1.2 | đã ngừng hỗ trợ; phần mềm tự cập nhật lên bản mới nhất |
