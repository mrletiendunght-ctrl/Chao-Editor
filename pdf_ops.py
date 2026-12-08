"""Các thao tác PDF dùng chung (PyMuPDF)."""
import secrets

import pymupdf as fitz  # PyMuPDF (tên module mới)

MAX_PASSWORD = 40  # PyMuPDF không đặt được mật khẩu dài hơn


def keep_password(doc, password, auth):
    """Tham số để lưu lại file với đúng mật khẩu đã dùng khi mở.

    auth là kết quả của doc.authenticate(password): 2 = mật khẩu mở file,
    4 = mật khẩu chủ sở hữu, 6 = hai mật khẩu giống nhau. Gọi ngay sau khi mở.
    """
    options = {"encryption": fitz.PDF_ENCRYPT_AES_256, "user_pw": password, "owner_pw": password}
    if auth == 2:
        # Không biết mật khẩu chủ cũ: đặt mật khẩu ngẫu nhiên để các hạn chế quyền vẫn còn hiệu lực
        options.update(owner_pw=secrets.token_urlsafe(24), permissions=doc.permissions)
    return options


def merge_pdfs(paths, out_path):
    """Nối nhiều file PDF theo đúng thứ tự trong danh sách."""
    out = fitz.open()
    try:
        for p in paths:
            with fitz.open(p) as src:
                out.insert_pdf(src)
        out.save(out_path, garbage=3, deflate=True)
    finally:
        out.close()


def clip_page(src_doc, page_no):
    """Sao chép một trang sang tài liệu riêng để làm bộ nhớ tạm (clipboard).

    Tài liệu tạm giữ nguyên kích thước và tọa độ của trang gốc, nên vùng
    đã chọn có thể dán lại đúng vị trí ngay cả khi file gốc đã đóng.
    """
    clip = fitz.open()
    clip.insert_pdf(src_doc, from_page=page_no, to_page=page_no)
    return clip
