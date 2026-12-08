# Chao Editor – Giấy phép và phần mềm bên thứ ba

Chao Editor là phần mềm tự do, phát hành theo **GNU Affero General Public License phiên bản 3 (AGPL-3.0)**.
Toàn văn giấy phép nằm trong file `LICENSE`. Mã nguồn đầy đủ: https://github.com/mrletiendunght-ctrl/Chao-Editor

Copyright (C) 2026 Các tác giả Chao Editor.

Chương trình này được phân phối với hy vọng hữu ích nhưng KHÔNG CÓ BẤT KỲ BẢO HÀNH NÀO, kể cả bảo hành
ngầm định về khả năng thương mại hay sự phù hợp cho một mục đích cụ thể. Xem AGPL-3.0 để biết chi tiết.

## Thành phần bên thứ ba đóng gói trong file cài đặt

| Thành phần | Chủ sở hữu | Giấy phép | Mã nguồn |
|---|---|---|---|
| PyMuPDF / MuPDF | Artifex Software, Inc. | AGPL-3.0 (hoặc giấy phép thương mại của Artifex) | https://github.com/pymupdf/PyMuPDF |
| PySide6 / Qt 6 | The Qt Company Ltd. | LGPL-3.0 | https://code.qt.io/cgit/pyside/pyside-setup.git/ , https://download.qt.io/official_releases/qt/ |
| Python | Python Software Foundation | PSF License | https://www.python.org/ |
| pywin32 | Mark Hammond và cộng sự | PSF License | https://github.com/mhammond/pywin32 |
| PyInstaller (bootloader) | PyInstaller Development Team | GPL-2.0 kèm ngoại lệ bootloader | https://github.com/pyinstaller/pyinstaller |

MuPDF tự chứa thêm các thư viện như FreeType (FTL), HarfBuzz (MIT), zlib, libjpeg (IJG), OpenJPEG (BSD),
lcms2 (MIT), jbig2dec (AGPL), Gumbo (Apache-2.0), Tesseract (Apache-2.0), Leptonica (BSD-2). Chi tiết ở
https://mupdf.com/licensing và trong mã nguồn MuPDF.

### Về Qt (LGPL-3.0)
Chao Editor dùng Qt for Python (PySide6) theo LGPL-3.0, không sửa đổi Qt. Bạn có quyền thay thư viện Qt bằng phiên
bản khác: vì toàn bộ mã nguồn Chao Editor được công bố, bạn có thể cài PySide6 phiên bản bạn muốn rồi chạy
`python main.py` hoặc tự đóng gói lại bằng `build_release.ps1`. Toàn văn LGPL-3.0: https://www.gnu.org/licenses/lgpl-3.0.html

## Không đóng gói kèm
- Font chữ (Arial, Times New Roman, Calibri, Segoe UI…) được lấy từ Windows trên máy người dùng.
- Microsoft Office và LibreOffice chỉ được gọi nếu đã cài sẵn trên máy, để chuyển file Office sang PDF.
