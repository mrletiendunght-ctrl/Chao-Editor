"""Chao Editor - ứng dụng đọc và chỉnh sửa PDF cho Windows, mở nhiều file bằng tab.

Chức năng:
  - Mở nhiều file PDF cùng lúc (mỗi file một tab), kéo thả file vào cửa sổ để mở
  - Mở, lưu, lưu thành file khác; hoàn tác (Ctrl+Z) riêng cho từng file
  - Xem trang, thu phóng, danh sách thumbnail bên trái
  - Xóa trang, chèn PDF khác (chọn trang cần chèn và vị trí), xoay trang, đổi thứ tự
  - Trích trang: sao chép / cắt các trang bất kỳ ra một file PDF mới
  - Chọn vùng trên trang, sao chép / cắt / dán đúng vị trí (dán được sang file khác)
  - Xuất Word / Excel / PDF sang PDF hàng loạt, xuất riêng hoặc nối thành một file

Cài đặt: xem README.md
"""
import math
import os
import re
import sys
import shutil
import subprocess
import tempfile
import threading
import time
from collections import OrderedDict
from pathlib import Path

import pymupdf as fitz  # PyMuPDF (tên module mới; giữ alias fitz cho gọn)
from PySide6.QtCore import Qt, QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, QStandardPaths, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QImage, QKeySequence, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QDoubleSpinBox,
    QFileDialog, QGridLayout, QMenu,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMessageBox, QProgressBar, QPushButton, QRadioButton, QScrollArea,
    QSlider, QSpinBox, QSplitter, QStyledItemDelegate, QStyleOptionViewItem,
    QTabBar, QTabWidget, QTextEdit, QToolBar, QToolButton, QVBoxLayout, QWidget,
)


import converter
import fast_render
import licensing
import markup
import theme
import pdf_ops
import updater
import version
from print_dialog import PrintDialog
from startpage import StartPage, add_recent, app_settings, last_view, logo_icon, remember_views

APP_NAME = "Chao Editor"
ZOOMS = [25, 50, 75, 100, 125, 150, 200, 300, 400, 600, 800, 1200, 1600]  # các mức gợi ý trong ô zoom
ZOOM_MIN, ZOOM_MAX = ZOOMS[0], ZOOMS[-1]
ZOOM_STEP = 1          # mỗi lần bấm +/−, Ctrl + lăn chuột: 1%
ZOOM_SLIDER_MAX = 1000  # thanh trượt theo thang logarit (đều tay ở cả mức nhỏ và lớn)


def clamp_zoom(z):
    return max(ZOOM_MIN, min(ZOOM_MAX, int(round(z))))


def zoom_to_slider(z):
    return round(ZOOM_SLIDER_MAX * math.log(z / ZOOM_MIN) / math.log(ZOOM_MAX / ZOOM_MIN))


def slider_to_zoom(v):
    return clamp_zoom(ZOOM_MIN * (ZOOM_MAX / ZOOM_MIN) ** (v / ZOOM_SLIDER_MAX))
BASE_CAP = 3000  # cạnh dài tối đa (điểm ảnh) của ảnh nền cả trang; zoom lớn hơn thì vẽ riêng vùng đang xem
TILE = 512       # cạnh một ô ảnh nét (điểm ảnh thật của màn hình); các ô được vẽ song song ở nhiều nhân CPU
TILE_CACHE = 192  # số ô ảnh nét giữ trong bộ nhớ (~1 MB/ô), kéo qua lại vùng đã xem là hiện ngay
UNDO_LIMIT = 20


def unique_path(folder, name):
    base, ext = os.path.splitext(name)
    path = os.path.join(folder, name)
    n = 1
    while os.path.exists(path):
        path = os.path.join(folder, f"{base} ({n}){ext}")
        n += 1
    return path


def qimage_from_pix(pix):
    img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888)
    return img.copy()  # copy để không phụ thuộc vào bộ nhớ của pixmap


def make_icon(doc, i, scale):
    pix = doc[i].get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
    return QIcon(QPixmap.fromImage(qimage_from_pix(pix)))


FONT_FILE = r"C:\Windows\Fonts\arial.ttf"  # font Arial hỗ trợ tiếng Việt

MODE_HINTS = {
    "copy": "Chọn vùng: kéo chuột khoanh vùng. Ctrl+C để sao chép, Ctrl+X để cắt.",
    "erase": "Xóa vùng: kéo chọn vùng, chỉnh cạnh/góc nếu cần, rồi nhấn Xóa (Delete) để xóa chữ, đường, hình.",
    "tsel": "Xóa chữ: kéo chuột quét qua chữ cần xóa (tô vàng), nhấn Delete, rồi chọn trang áp dụng. "
            "Đường và hình không bị xóa. Esc để hủy.",
    "text": "Chèn chữ: nhấp vào vị trí cần chèn (nhấp vào chỗ vừa xóa chữ để lấy đúng cỡ và vị trí). Esc để hủy.",
    "line": "Vẽ đường: kéo chuột từ điểm đầu đến điểm cuối. Sau đó chọn trang áp dụng.",
    "comment": "Ghi chú: kéo chuột khoanh vùng, nhập ghi chú. Sau đó chọn trang áp dụng.",
    "hl": "Tô sáng: kéo chuột quét qua chữ cần tô. Bấm nút Màu để đổi màu. Esc để tắt.",
    "ul": "Gạch chân: kéo chuột quét qua chữ cần gạch chân. Esc để tắt.",
    "so": "Gạch ngang: kéo chuột quét qua chữ cần gạch bỏ. Esc để tắt.",
    "rect": "Vẽ khung: kéo chuột từ góc này sang góc kia. Esc để tắt.",
    "oval": "Vẽ elip / vòng tròn: kéo chuột khoanh vùng. Esc để tắt.",
    "arrow": "Vẽ mũi tên: kéo chuột từ đuôi tới đầu mũi tên. Esc để tắt.",
    "cloud": "Vẽ đám mây: kéo chuột khoanh vùng cần nhắc chỉnh sửa. Esc để tắt.",
    "image": "Chèn ảnh: nhấp vào trang để đặt ảnh (hoặc kéo khung để chọn kích thước). Esc để tắt.",
}
SHAPE_PREVIEW = ("hl", "ul", "so", "rect", "oval", "arrow", "cloud", "image")


def parse_pages(text, count):
    """Đổi chuỗi như '1-5, 8, 10-12' thành danh sách chỉ số trang (từ 0)."""
    pages = set()
    for part in text.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            if "-" in part:
                a, b = part.split("-", 1)
                lo, hi = int(a), int(b)
                if lo > hi:
                    lo, hi = hi, lo
            else:
                lo = hi = int(part)
        except ValueError:
            continue
        for n in range(max(1, lo), min(count, hi) + 1):
            pages.add(n - 1)
    return sorted(pages)


def format_pages(pages):
    """Đổi chỉ số trang (từ 0) thành chuỗi gọn như '1-3, 8'."""
    runs = []
    for n in (i + 1 for i in pages):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in runs)


def _erase_on(page, rect):
    """Xóa chữ, hình và đường nằm trong vùng. Đường giao với vùng cũng bị xóa."""
    page.add_redact_annot(rect, fill=(1, 1, 1))
    page.apply_redactions(graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED)


def _erase_text_on(page, rect):
    """Chỉ xóa chữ nằm trong vùng (tọa độ hiển thị). Đường và hình giữ nguyên."""
    hit = False
    rect = rect * page.derotation_matrix
    for w in page.get_text("words"):
        wr = fitz.Rect(w[0], w[1], w[2], w[3])
        if wr.intersects(rect):
            page.add_redact_annot(wr, fill=(1, 1, 1))
            hit = True
    if hit:
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE,
                              graphics=fitz.PDF_REDACT_LINE_ART_NONE)


def _text_on(page, point, text, size=12):
    """Chèn chữ tại điểm point (góc trên bên trái). Hỗ trợ nhiều dòng."""
    kw = {"fontsize": size, "color": (0, 0, 0)}
    if os.path.exists(FONT_FILE):
        kw.update(fontname="arial", fontfile=FONT_FILE)
    for k, line in enumerate(text.split("\n")):
        page.insert_text(fitz.Point(point.x, point.y + size + k * size * 1.2), line, **kw)


def _comment_on(page, rect, text):
    """Khoanh vùng bằng khung đỏ và gắn ghi chú (hiện khi di chuột/nhấp vào biểu tượng)."""
    page.draw_rect(rect, color=(1, 0, 0), width=1)
    page.add_text_annot(fitz.Point(rect.x0, rect.y0), text, icon="Note")


# ================= chèn chữ có định dạng / đọc kiểu chữ trên trang =================
WIN_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
FONT_CHOICES = [
    ("Arial", "arial.ttf"), ("Arial Bold", "arialbd.ttf"), ("Arial Italic", "ariali.ttf"),
    ("Arial Narrow", "arialn.ttf"), ("Times New Roman", "times.ttf"),
    ("Times New Roman Bold", "timesbd.ttf"), ("Tahoma", "tahoma.ttf"), ("Tahoma Bold", "tahomabd.ttf"),
    ("Calibri", "calibri.ttf"), ("Calibri Bold", "calibrib.ttf"), ("Verdana", "verdana.ttf"),
    ("Segoe UI", "segoeui.ttf"), ("Courier New", "cour.ttf"),
]
LINE_GAP = 1.2   # khoảng cách dòng = 1,2 × cỡ chữ
_FONT_OBJS = {}
_FONT_LIST = None


def available_fonts():
    """Danh sách (tên hiển thị, đường dẫn file font) có trên máy. None = Helvetica có sẵn trong PDF."""
    global _FONT_LIST
    if _FONT_LIST is None:
        out = [(n, os.path.join(WIN_FONTS, f)) for n, f in FONT_CHOICES
               if os.path.exists(os.path.join(WIN_FONTS, f))]
        if not out:  # máy không có font Windows (chạy thử trên Linux)
            for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                      "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
                if os.path.exists(p):
                    out.append((Path(p).stem, p))
        out.append(("Helvetica (không có dấu tiếng Việt)", None))
        _FONT_LIST = out
    return _FONT_LIST


def get_font(path):
    key = path or "helv"
    if key not in _FONT_OBJS:
        _FONT_OBJS[key] = fitz.Font(fontfile=path) if path else fitz.Font("helv")
    return _FONT_OBJS[key]


def match_font(pdf_name, fonts):
    """Chọn font trên máy gần giống font trong PDF. Trả về chỉ số trong fonts."""
    n = (pdf_name or "").split("+")[-1].lower().replace(" ", "").replace("-", "").replace(",", "")
    bold = "bold" in n or n.endswith("bd") or "black" in n
    ital = "italic" in n or "oblique" in n
    family = "arial"
    for key, fam in (("arialnarrow", "arial narrow"), ("arial", "arial"), ("helvetica", "arial"),
                     ("times", "times new roman"), ("tahoma", "tahoma"), ("calibri", "calibri"),
                     ("verdana", "verdana"), ("segoe", "segoe ui"), ("courier", "courier new")):
        if key in n:
            family = fam
            break
    best, best_score = 0, -1
    for i, (name, _) in enumerate(fonts):
        low = name.lower()
        score = 0
        if low.startswith(family):
            score += 10
            if family == "arial" and low.startswith("arial narrow"):
                score -= 5
        score += 2 if ("bold" in low) == bold else 0
        score += 1 if ("italic" in low) == ital else 0
        if score > best_score:
            best, best_score = i, score
    return best


def _int_color(c):
    return ((c >> 16) & 255) / 255, ((c >> 8) & 255) / 255, (c & 255) / 255


def estimate_size_scale(text, width, size, font_path):
    """Ước lượng (chiều cao chữ pt, độ rộng chữ %) từ bề rộng thực tế trên trang.
    Với chữ bị co/giãn ngang (ví dụ Width factor 0.8 của AutoCAD), PDF báo cỡ chữ = cao × √(độ rộng),
    nên tách lại hai giá trị từ bề rộng đo được."""
    natural = get_font(font_path).text_length(text, size) if text and size else 0
    if natural <= 0 or width <= 0:
        return size, 100
    k = width / natural
    if 0.97 <= k <= 1.03:
        return size, 100
    k = max(0.5, min(1.8, k))
    sx = k * k * 100
    sx = int(round(sx / 5) * 5) if abs(sx - round(sx / 5) * 5) < 2 else int(round(sx))
    return round(size / k, 2), sx


def text_info_in(page, rect):
    """Thông tin chữ nằm trong vùng rect (tọa độ hiển thị): nội dung, khung, chân chữ, cỡ, font, màu.
    None nếu vùng không có chữ."""
    r = rect * page.derotation_matrix
    words = [w for w in page.get_text("words") if fitz.Rect(w[:4]).intersects(r)]
    if not words:
        return None
    box = fitz.Rect(words[0][:4])
    for w in words[1:]:
        box |= fitz.Rect(w[:4])
    best, best_area = None, 0
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", ()):
            for s in ln["spans"]:
                if not s["text"].strip():
                    continue
                inter = fitz.Rect(s["bbox"]) & box
                area = inter.width * inter.height if not inter.is_empty else 0
                if area > best_area:
                    best, best_area = s, area
    if best is None:
        return None
    words.sort(key=lambda w: (w[5], w[6], w[7]))
    text = " ".join(w[4] for w in words)
    disp = box * page.rotation_matrix
    origin = fitz.Point(best["origin"]) * page.rotation_matrix
    return {"text": text, "rect": disp, "origin": fitz.Point(disp.x0, origin.y),
            "size": round(best["size"], 2), "font": best["font"], "color": _int_color(best["color"])}


def nearest_text_info(page, pt):
    """Thông tin của đoạn chữ gần điểm pt nhất (tọa độ hiển thị). None nếu trang không có chữ."""
    best, best_d = None, None
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", ()):
            for s in ln["spans"]:
                if not s["text"].strip():
                    continue
                r = fitz.Rect(s["bbox"]) * page.rotation_matrix
                dx = max(r.x0 - pt.x, 0, pt.x - r.x1)
                dy = max(r.y0 - pt.y, 0, pt.y - r.y1)
                d = dx * dx + dy * dy
                if best_d is None or d < best_d:
                    best, best_d = (s, r), d
    if best is None:
        return None
    s, r = best
    origin = fitz.Point(s["origin"]) * page.rotation_matrix
    return {"text": s["text"].strip(), "rect": r, "origin": fitz.Point(r.x0, origin.y),
            "size": round(s["size"], 2), "font": s["font"], "color": _int_color(s["color"])}


def text_layout(st):
    """Bố trí các dòng chữ. st: text, font (đường dẫn), size, scale (%), align (0/0.5/1),
    anchor (fitz.Point: x là điểm neo theo kiểu căn, y là chân chữ dòng đầu).
    Trả về ([(dòng, điểm bắt đầu chân chữ)], khung bao) theo tọa độ hiển thị."""
    font = get_font(st["font"])
    size, sx = st["size"], st["scale"] / 100
    ax, ay = st["anchor"].x, st["anchor"].y
    lines, x0, x1 = [], None, None
    for k, line in enumerate(st["text"].split("\n")):
        w = font.text_length(line, size) * sx
        x = ax - w * st["align"]
        lines.append((line, fitz.Point(x, ay + k * size * LINE_GAP)))
        x0 = x if x0 is None else min(x0, x)
        x1 = x + w if x1 is None else max(x1, x + w)
    if x1 - x0 < size * 0.5:  # chưa có chữ: giữ một ô nhỏ để thấy vị trí
        x0, x1 = ax - size * 0.25, ax + size * 0.25
    top = ay - font.ascender * size
    bottom = ay + (len(lines) - 1) * size * LINE_GAP - font.descender * size
    return lines, fitz.Rect(x0, top, x1, bottom)


def _styled_text_on(page, st):
    """Chèn chữ theo kiểu st (xem text_layout) lên trang, đúng vị trí hiển thị kể cả trang bị xoay."""
    lines, _ = text_layout(st)
    path = st["font"]
    kw = {"fontsize": st["size"], "color": st["color"], "rotate": page.rotation}
    if path:
        kw.update(fontname="CE" + "".join(ch for ch in Path(path).stem if ch.isalnum()), fontfile=path)
    else:
        kw["fontname"] = "helv"
    sx = st["scale"] / 100
    for line, p in lines:
        if not line.strip():
            continue
        pu = p * page.derotation_matrix
        if abs(sx - 1) > 1e-3:
            m = fitz.Matrix(sx, 1) if page.rotation in (0, 180) else fitz.Matrix(1, sx)
            kw["morph"] = (pu, m)
        page.insert_text(pu, line, **kw)


def render_text_preview(st, scale):
    """Ảnh xem trước (nền trong suốt) của chữ sẽ chèn, và khung của nó so với điểm neo."""
    _, box = text_layout(st)
    box = fitz.Rect(box.x0 - 2, box.y0 - 2, box.x1 + 2, box.y1 + 2)
    d = fitz.open()
    pg = d.new_page(width=box.width, height=box.height)
    _styled_text_on(pg, dict(st, anchor=st["anchor"] - box.tl))
    pix = pg.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=True)
    img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGBA8888).copy()
    d.close()
    a = st["anchor"]
    return QPixmap.fromImage(img), fitz.Rect(box.x0 - a.x, box.y0 - a.y, box.x1 - a.x, box.y1 - a.y)


class PageScope(QWidget):
    """Chọn phạm vi trang: trang hiện tại / tất cả / danh sách trang."""

    def __init__(self, last=None):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.r_cur = QRadioButton("Trang hiện tại")
        self.r_all = QRadioButton("Tất cả các trang")
        self.r_list = QRadioButton("Các trang:")
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("ví dụ: 1-5, 8, 10-12")
        self.edit.textEdited.connect(lambda *_: self.r_list.setChecked(True))
        row = QHBoxLayout()
        row.addWidget(self.r_list)
        row.addWidget(self.edit, 1)
        lay.addWidget(self.r_cur)
        lay.addWidget(self.r_all)
        lay.addLayout(row)
        kind, text = last or ("cur", "")
        {"cur": self.r_cur, "all": self.r_all, "list": self.r_list}.get(kind, self.r_cur).setChecked(True)
        self.edit.setText(text)

    def set_counts(self, count, current):
        self.r_cur.setText(f"Trang hiện tại (trang {current + 1})")
        self.r_all.setText(f"Tất cả các trang ({count} trang)")

    def choice(self):
        kind = "all" if self.r_all.isChecked() else "list" if self.r_list.isChecked() else "cur"
        return kind, self.edit.text()

    def pages(self, count, current):
        """Danh sách chỉ số trang (từ 0), hoặc None nếu danh sách nhập không hợp lệ."""
        kind, text = self.choice()
        if kind == "cur":
            return [current]
        if kind == "all":
            return list(range(count))
        pages = parse_pages(text, count)
        if not pages:
            QMessageBox.warning(self, APP_NAME, "Danh sách trang không hợp lệ. Ví dụ đúng: 1-5, 8, 10-12")
            self.edit.setFocus()
            return None
        return pages


class PageScopeDialog(QDialog):
    def __init__(self, parent, count, current, last=None, offer_insert=False):
        super().__init__(parent)
        self.setWindowTitle("Áp dụng cho")
        self.count, self.current = count, current
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Phạm vi trang:"))
        self.scope = PageScope(last)
        self.scope.set_counts(count, current)
        lay.addWidget(self.scope)
        self.insert_after = QCheckBox("Sau khi xóa, chèn chữ mới vào đúng chỗ này")
        self.insert_after.setVisible(offer_insert)
        lay.addWidget(self.insert_after)
        row = QHBoxLayout()
        row.addStretch(1)
        ok, cancel = QPushButton("OK"), QPushButton("Hủy")
        ok.setDefault(True)
        ok.clicked.connect(self.accept_check)
        cancel.clicked.connect(self.reject)
        row.addWidget(ok)
        row.addWidget(cancel)
        lay.addLayout(row)
        self.result_pages = None

    def accept_check(self):
        self.result_pages = self.scope.pages(self.count, self.current)
        if self.result_pages:
            self.accept()


class InsertTextPanel(QDialog):
    """Bảng chèn chữ (không chặn cửa sổ chính): nhập nội dung, chọn font, chiều cao, độ rộng.
    Chữ hiện xem trước trên trang; kéo chữ (hoặc nhấp chỗ khác) để dịch vị trí, có thể chuyển trang
    để xem thử; rồi chọn trang và bấm Áp dụng."""

    def __init__(self, dv, st, source=None, snapped=False):
        super().__init__(dv.main)
        self.dv = dv
        self.setWindowTitle("Chèn chữ")
        self.setWindowFlag(Qt.WindowType.Tool, True)
        self.setModal(False)
        self.fonts = available_fonts()
        self.anchor = fitz.Point(st["anchor"])
        self.color = tuple(st["color"])
        self.snap_rect = None   # khung chữ đã xóa mà vị trí đang bám theo (đổi kiểu căn thì tính lại)
        self._busy = False

        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Nội dung chữ (Enter để xuống dòng):"))
        self.text = QTextEdit()
        self.text.setAcceptRichText(False)
        self.text.setFixedHeight(70)
        self.text.setPlainText(st["text"])
        lay.addWidget(self.text)

        grid = QVBoxLayout()

        def row(label, *ws):
            h = QHBoxLayout()
            lb = QLabel(label)
            lb.setMinimumWidth(110)
            h.addWidget(lb)
            for w in ws:
                h.addWidget(w)
            h.addStretch(1)
            grid.addLayout(h)

        self.font_combo = QComboBox()
        for name, _ in self.fonts:
            self.font_combo.addItem(name)
        self.font_combo.setCurrentIndex(st.get("font_index", 0))
        row("Font chữ:", self.font_combo)

        self.size = QDoubleSpinBox()
        self.size.setRange(1, 1000)
        self.size.setDecimals(2)
        self.size.setSingleStep(0.5)
        self.size.setSuffix(" pt")
        self.size.setValue(st["size"])
        self.size_mm = QLabel()
        row("Chiều cao chữ:", self.size, self.size_mm)

        self.scale = QSpinBox()
        self.scale.setRange(10, 500)
        self.scale.setSingleStep(5)
        self.scale.setSuffix(" %")
        self.scale.setValue(int(st["scale"]))
        row("Độ rộng chữ:", self.scale, QLabel("(100% = bình thường, nhỏ hơn = chữ hẹp lại)"))

        self.align = QComboBox()
        self.align.addItems(["Trái", "Giữa", "Phải"])
        self.align.setCurrentIndex({0: 0, 0.5: 1, 1: 2}.get(st["align"], 0))
        self.color_btn = QPushButton("Màu chữ")
        self.color_btn.clicked.connect(self.pick_color)
        row("Căn chữ:", self.align, self.color_btn)

        self.x = QDoubleSpinBox()
        self.y = QDoubleSpinBox()
        for sp in (self.x, self.y):
            sp.setRange(-100000, 100000)
            sp.setDecimals(2)
            sp.setSingleStep(0.5)
        row("Vị trí X, Y (pt):", self.x, self.y)
        lay.addLayout(grid)

        self.source_label = QLabel()
        self.source_label.setWordWrap(True)
        self.source_label.setStyleSheet("color:#8a8f98;")
        lay.addWidget(self.source_label)
        self.match_btn = QPushButton("Lấy cỡ chữ theo chữ gần nhất")
        self.match_btn.setToolTip("Lấy font, chiều cao, độ rộng, màu theo chữ đã xóa hoặc chữ gần vị trí chèn nhất")
        self.match_btn.clicked.connect(self.match_nearest)
        lay.addWidget(self.match_btn)

        lay.addWidget(QLabel("Áp dụng cho:"))
        self.scope = PageScope(dv.main.last_scope)
        lay.addWidget(self.scope)
        lay.addWidget(QLabel("Kéo chữ xem trước trên trang để dịch vị trí. Có thể chuyển trang để xem thử."))

        btns = QHBoxLayout()
        btns.addStretch(1)
        self.ok = QPushButton("Áp dụng")
        self.ok.setDefault(True)
        cancel = QPushButton("Hủy (Esc)")
        self.ok.clicked.connect(self.apply)
        cancel.clicked.connect(self.reject)
        btns.addWidget(self.ok)
        btns.addWidget(cancel)
        lay.addLayout(btns)

        if source:
            self.show_source(source, snapped)
        self._sync_xy()
        self._update_mm()
        self._update_color_btn()
        self.text.textChanged.connect(self.changed)
        self.font_combo.currentIndexChanged.connect(self.changed)
        self.size.valueChanged.connect(self.changed)
        self.size.valueChanged.connect(self._update_mm)
        self.scale.valueChanged.connect(self.changed)
        self.align.currentIndexChanged.connect(self.on_align)
        self.x.valueChanged.connect(self.on_xy)
        self.y.valueChanged.connect(self.on_xy)
        self.text.setFocus()
        self.text.moveCursor(self.text.textCursor().MoveOperation.End)

    # ----- trạng thái -----
    def style(self):
        return {"text": self.text.toPlainText(), "font": self.fonts[self.font_combo.currentIndex()][1],
                "size": self.size.value(), "scale": self.scale.value(),
                "align": (0, 0.5, 1)[self.align.currentIndex()], "anchor": fitz.Point(self.anchor),
                "color": self.color, "font_index": self.font_combo.currentIndex()}

    def changed(self, *_):
        if not self._busy:
            self.dv.update_text_preview()

    def _update_mm(self, *_):
        self.size_mm.setText(f"≈ {self.size.value() * 25.4 / 72:.2f} mm")

    def _update_color_btn(self):
        c = QColor.fromRgbF(*self.color)
        self.color_btn.setStyleSheet(f"QPushButton {{ color: {'white' if c.lightness() < 128 else 'black'};"
                                     f" background: {c.name()}; }}")

    def pick_color(self):
        c = QColorDialog.getColor(QColor.fromRgbF(*self.color), self, "Màu chữ")
        if c.isValid():
            self.color = (c.redF(), c.greenF(), c.blueF())
            self._update_color_btn()
            self.changed()

    def _sync_xy(self):
        self._busy = True
        self.x.setValue(self.anchor.x)
        self.y.setValue(self.anchor.y)
        self._busy = False

    def on_xy(self, *_):
        if self._busy:
            return
        self.anchor = fitz.Point(self.x.value(), self.y.value())
        self.snap_rect = None
        self.changed()

    def set_anchor(self, pt, keep_snap=False):
        self.anchor = fitz.Point(pt)
        if not keep_snap:
            self.snap_rect = None
        self._sync_xy()
        self.changed()

    def on_align(self, *_):
        if self.snap_rect is not None:  # đang bám chỗ chữ đã xóa: căn lại trong khung đó
            r = self.snap_rect
            a = (0, 0.5, 1)[self.align.currentIndex()]
            self.anchor = fitz.Point(r.x0 + r.width * a, self.anchor.y)
            self._sync_xy()
        self.changed()

    # ----- lấy kiểu chữ theo chữ có sẵn -----
    def show_source(self, info, snapped):
        what = "chữ đã xóa" if snapped else "chữ gần nhất"
        self.source_label.setText(f"Theo {what}: “{info['text'][:40]}” — {info['font'].split('+')[-1]}, "
                                  f"cao {self.size.value():g} pt, rộng {self.scale.value()}%")

    def apply_source(self, info, snapped):
        """Đặt font, chiều cao, độ rộng, màu theo chữ info (và bám vị trí nếu là chữ vừa xóa)."""
        self._busy = True
        fi = match_font(info["font"], self.fonts)
        self.font_combo.setCurrentIndex(fi)
        h, sx = estimate_size_scale(info["text"], info["rect"].width, info["size"], self.fonts[fi][1])
        self.size.setValue(h)
        self.scale.setValue(sx)
        self.color = info["color"]
        self._update_color_btn()
        self._busy = False
        if snapped:
            self.snap_rect = fitz.Rect(info["rect"])
            a = (0, 0.5, 1)[self.align.currentIndex()]
            self.anchor = fitz.Point(info["rect"].x0 + info["rect"].width * a, info["origin"].y)
            self._sync_xy()
        self.show_source(info, snapped)
        self.changed()

    def match_nearest(self):
        info, snapped = self.dv.text_source_at(self.anchor)
        if info is None:
            self.source_label.setText("Trang này không có chữ để lấy cỡ.")
            return
        self.apply_source(info, snapped and self.snap_rect is not None)

    # ----- áp dụng / hủy -----
    def apply(self):
        st = self.style()
        if not st["text"].strip():
            QMessageBox.information(self, APP_NAME, "Hãy nhập nội dung chữ cần chèn.")
            self.text.setFocus()
            return
        doc = self.dv.doc
        pages = self.scope.pages(doc.page_count, self.dv.page_idx)
        if not pages:
            return
        self.dv.main.last_scope = self.scope.choice()
        self.dv.main.last_text_style = {k: st[k] for k in ("font_index", "size", "scale", "align", "color")}
        self.dv.apply_text(st, pages)
        self.accept()

    def done(self, r):
        super().done(r)
        if self.dv.text_panel is self:
            self.dv.text_panel = None
            self.dv.update_text_preview()


# ================= tìm và thay thế chữ =================
def find_in_page(page, pno, query, case=False, word=False):
    """Tìm chữ trên một trang. Mỗi kết quả: trang, khung (tọa độ gốc chưa xoay), chân chữ ký tự đầu,
    chữ tìm được, cỡ, font, màu, và cả dòng chứa nó."""
    pat = re.escape(query)
    if word:
        pat = r"(?<!\w)" + pat + r"(?!\w)"
    rx = re.compile(pat, 0 if case else re.IGNORECASE)
    out = []
    for b in page.get_text("rawdict")["blocks"]:
        for ln in b.get("lines", ()):
            chars = [(c, s) for s in ln["spans"] for c in s["chars"]]
            text = "".join(c["c"] for c, _ in chars)
            for mt in rx.finditer(text):
                if mt.end() <= mt.start():
                    continue
                cs = chars[mt.start():mt.end()]
                r = fitz.Rect(cs[0][0]["bbox"])
                for c, _ in cs[1:]:
                    r |= fitz.Rect(c["bbox"])
                c0, s0 = cs[0]
                out.append({"page": pno, "rect": r, "origin": fitz.Point(c0["origin"]), "text": mt.group(),
                            "size": s0["size"], "font": s0["font"], "color": _int_color(s0["color"]),
                            "dir": tuple(ln["dir"]), "line": text.strip()})
    out.sort(key=lambda m: (round(m["rect"].y0), m["rect"].x0))
    return out


def replace_on_page(page, matches, new_text, align=0):
    """Thay các kết quả tìm được trên một trang bằng new_text, giữ font, chiều cao, độ rộng, màu
    và vị trí của chữ cũ. Đường và hình giữ nguyên."""
    if not matches:
        return
    fonts = available_fonts()
    for m in matches:
        # Thu nhỏ vùng xóa theo bề dày chữ để không chạm chữ bên cạnh hoặc dòng trên/dưới
        r = m["rect"]
        w, h = r.width, r.height
        if abs(m["dir"][0]) >= abs(m["dir"][1]):
            rr = fitz.Rect(r.x0 + 0.5, r.y0 + h * 0.3, r.x1 - 0.5, r.y1 - h * 0.3)
        else:
            rr = fitz.Rect(r.x0 + w * 0.3, r.y0 + 0.5, r.x1 - w * 0.3, r.y1 - 0.5)
        page.add_redact_annot(rr, fill=False)
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE)
    if not new_text:
        return
    import math
    for m in matches:
        # Làm việc theo tọa độ gốc của trang và theo đúng hướng của chữ cũ (ngang, dọc, trang xoay...)
        dx, dy = m["dir"]
        ang = int(round(math.degrees(math.atan2(-dy, dx)) / 90)) * 90 % 360
        horiz = ang in (0, 180)
        r = m["rect"]
        length = r.width if horiz else r.height
        fi = match_font(m["font"], fonts)
        path = fonts[fi][1]
        size, sx = estimate_size_scale(m["text"], length, m["size"], path)
        w_new = get_font(path).text_length(new_text, size) * sx / 100
        ux, uy = {0: (1, 0), 90: (0, -1), 180: (-1, 0), 270: (0, 1)}[ang]
        shift = (length - w_new) * align
        o = m["origin"]
        start = fitz.Point(o.x + ux * shift, o.y + uy * shift)
        kw = {"fontsize": size, "color": m["color"], "rotate": ang}
        if path:
            kw.update(fontname="CE" + "".join(ch for ch in Path(path).stem if ch.isalnum()), fontfile=path)
        else:
            kw["fontname"] = "helv"
        if abs(sx - 100) > 0.1:
            kw["morph"] = (start, fitz.Matrix(sx / 100, 1) if horiz else fitz.Matrix(1, sx / 100))
        page.insert_text(start, new_text, **kw)


class FindReplaceDialog(QDialog):
    """Tìm và Thay thế (Ctrl+F / Ctrl+H), kiểu Excel: Tìm tiếp, Tìm tất cả, Thay thế, Thay tất cả."""

    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.setWindowTitle("Tìm và Thay thế")
        self.setWindowFlag(Qt.WindowType.Tool, True)
        self.setModal(False)
        self._cache_key = None
        self._matches = []
        self.cur_idx = -1

        lay = QVBoxLayout(self)
        self.tabbar = QTabBar()
        self.tabbar.addTab("Tìm")
        self.tabbar.addTab("Thay thế")
        self.tabbar.currentChanged.connect(self._tab_changed)
        lay.addWidget(self.tabbar)

        def combo():
            c = QComboBox()
            c.setEditable(True)
            c.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            c.setMinimumWidth(300)
            return c

        self.find_box, self.repl_box = combo(), combo()
        r1, r2 = QHBoxLayout(), QHBoxLayout()
        lb1, self.lb2 = QLabel("Tìm chữ:"), QLabel("Thay bằng:")
        for lb in (lb1, self.lb2):
            lb.setMinimumWidth(80)
        r1.addWidget(lb1)
        r1.addWidget(self.find_box, 1)
        r2.addWidget(self.lb2)
        r2.addWidget(self.repl_box, 1)
        lay.addLayout(r1)
        lay.addLayout(r2)

        orow = QHBoxLayout()
        orow.addStretch(1)
        self.opt_btn = QPushButton("Tùy chọn >>")
        self.opt_btn.clicked.connect(self.toggle_options)
        orow.addWidget(self.opt_btn)
        lay.addLayout(orow)

        self.opts = QWidget()
        ol = QVBoxLayout(self.opts)
        ol.setContentsMargins(0, 0, 0, 0)
        self.case = QCheckBox("Phân biệt chữ hoa / chữ thường")
        self.word = QCheckBox("Khớp nguyên từ (TKKT không khớp với TKKT2)")
        ol.addWidget(self.case)
        ol.addWidget(self.word)
        arow = QHBoxLayout()
        self.align_lb = QLabel("Căn chữ mới theo chữ cũ:")
        self.align = QComboBox()
        self.align.addItems(["Trái", "Giữa", "Phải"])
        arow.addWidget(self.align_lb)
        arow.addWidget(self.align)
        arow.addStretch(1)
        ol.addLayout(arow)
        ol.addWidget(QLabel("Tìm trong:"))
        self.scope = PageScope(("all", ""))
        ol.addWidget(self.scope)
        self.opts.setVisible(False)
        lay.addWidget(self.opts)

        brow = QHBoxLayout()
        self.b_repl_all = QPushButton("Thay tất cả")
        self.b_repl = QPushButton("Thay thế")
        self.b_find_all = QPushButton("Tìm tất cả")
        self.b_next = QPushButton("Tìm tiếp")
        b_close = QPushButton("Đóng")
        self.b_next.setDefault(True)
        self.b_repl_all.clicked.connect(self.replace_all)
        self.b_repl.clicked.connect(self.replace_one)
        self.b_find_all.clicked.connect(self.find_all)
        self.b_next.clicked.connect(self.find_next)
        b_close.clicked.connect(self.reject)
        for b in (self.b_repl_all, self.b_repl):
            brow.addWidget(b)
        brow.addStretch(1)
        for b in (self.b_find_all, self.b_next, b_close):
            brow.addWidget(b)
        lay.addLayout(brow)

        self.results = QListWidget()
        self.results.setStyleSheet("QListWidget { background: palette(base); }")
        self.results.setVisible(False)
        self.results.setMinimumHeight(160)
        self.results.currentRowChanged.connect(self._result_clicked)
        lay.addWidget(self.results)
        self.info = QLabel("")
        self.info.setStyleSheet("color:#8a8f98;")
        lay.addWidget(self.info)
        self._tab_changed(0)

    # ----- giao diện -----
    def open_tab(self, replace):
        self.tabbar.setCurrentIndex(1 if replace else 0)
        v = self.main.cur()
        if v is not None and v.view.sel is not None and self.main.mode == "tsel":
            info = text_info_in(v.doc[v.page_idx], v.sel_rect())
            if info:
                self.find_box.setEditText(info["text"])
        self.show()
        self.raise_()
        self.activateWindow()
        self.find_box.setFocus()
        self.find_box.lineEdit().selectAll()

    def _tab_changed(self, i):
        rep = i == 1
        for w in (self.lb2, self.repl_box, self.b_repl_all, self.b_repl, self.align_lb, self.align):
            w.setVisible(rep)
        self.adjustSize()

    def toggle_options(self):
        vis = not self.opts.isVisible()
        self.opts.setVisible(vis)
        self.opt_btn.setText("Tùy chọn <<" if vis else "Tùy chọn >>")
        self.adjustSize()

    def _remember(self, box):
        t = box.currentText()
        if t:
            i = box.findText(t)
            if i >= 0:
                box.removeItem(i)
            box.insertItem(0, t)
            box.setCurrentIndex(0)

    def _invalidate(self, *_):
        self._cache_key = None

    # ----- tìm -----
    def _view(self):
        v = self.main.cur()
        if v is None:
            self.info.setText("Hãy mở một file PDF trước.")
        return v

    def _pages(self, v):
        return self.scope.pages(v.doc.page_count, v.page_idx)

    def matches(self, v):
        """Tất cả kết quả trong phạm vi trang (tính lại khi tài liệu hoặc điều kiện tìm thay đổi)."""
        q = self.find_box.currentText()
        if not q:
            self.info.setText("Hãy nhập chữ cần tìm.")
            return None
        pages = self._pages(v)
        if pages is None:
            return None
        key = (id(v), v.render_token, len(v.undo_stack), q, self.case.isChecked(), self.word.isChecked(),
               tuple(pages))
        if key != self._cache_key:
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                self._matches = [m for p in pages for m in
                                 find_in_page(v.doc[p], p, q, self.case.isChecked(), self.word.isChecked())]
            finally:
                QApplication.restoreOverrideCursor()
            self._cache_key = key
            self.cur_idx = -1
        return self._matches

    def _show(self, v, idx):
        ms = self._matches
        self.cur_idx = idx
        m = ms[idx]
        v.show_find_hits([x for x in ms if x["page"] == m["page"]], m)
        self.info.setText(f"Kết quả {idx + 1}/{len(ms)} — trang {m['page'] + 1}: {m['line'][:80]}")

    def find_next(self):
        v = self._view()
        if v is None:
            return
        self._remember(self.find_box)
        ms = self.matches(v)
        if ms is None:
            return
        if not ms:
            v.show_find_hits([], None)
            self.info.setText(f"Không tìm thấy “{self.find_box.currentText()}”.")
            return
        idx = self.cur_idx + 1
        if self.cur_idx < 0:  # lần đầu: tìm từ trang đang xem
            idx = next((i for i, m in enumerate(ms) if m["page"] >= v.page_idx), 0)
        elif idx >= len(ms):
            idx = 0
            self.main.statusBar().showMessage("Đã tìm hết, quay lại kết quả đầu tiên.")
        self._show(v, idx)

    def find_all(self):
        v = self._view()
        if v is None:
            return
        self._remember(self.find_box)
        ms = self.matches(v)
        if ms is None:
            return
        self.results.blockSignals(True)
        self.results.clear()
        for m in ms:
            self.results.addItem(f"Trang {m['page'] + 1}:   {m['line'][:100]}")
        self.results.blockSignals(False)
        self.results.setVisible(True)
        self.adjustSize()
        pages = len({m["page"] for m in ms})
        self.info.setText(f"Tìm thấy {len(ms)} kết quả trên {pages} trang." if ms else
                          f"Không tìm thấy “{self.find_box.currentText()}”.")
        if ms:
            self.results.setCurrentRow(0)
        else:
            v.show_find_hits([], None)

    def _result_clicked(self, row):
        v = self.main.cur()
        if v is not None and 0 <= row < len(self._matches):
            self._show(v, row)

    # ----- thay -----
    def replace_one(self):
        v = self._view()
        if v is None:
            return
        self._remember(self.find_box)
        self._remember(self.repl_box)
        ms = self.matches(v)
        if ms is None:
            return
        if not (0 <= self.cur_idx < len(ms)):  # chưa chọn kết quả nào: tìm trước, bấm lần nữa để thay
            self.find_next()
            return
        m = ms[self.cur_idx]
        idx = self.cur_idx
        v.snapshot()
        replace_on_page(v.doc[m["page"]], [m], self.repl_box.currentText(), (0, 0.5, 1)[self.align.currentIndex()])
        v.changed()
        self.results.setVisible(False)
        ms = self.matches(v)  # tài liệu đã đổi: tìm lại
        if not ms:
            v.show_find_hits([], None)
            self.info.setText("Đã thay. Không còn kết quả nào.")
            return
        # Kết quả vừa thay đã biến mất, nên kết quả kế tiếp nay nằm ở đúng vị trí idx
        self.cur_idx = idx - 1 if idx < len(ms) else len(ms) - 1
        self.find_next()
        self.main.statusBar().showMessage("Đã thay 1 chỗ. Ctrl+Z để hoàn tác.")

    def replace_all(self):
        v = self._view()
        if v is None:
            return
        self._remember(self.find_box)
        self._remember(self.repl_box)
        ms = self.matches(v)
        if ms is None:
            return
        if not ms:
            self.info.setText(f"Không tìm thấy “{self.find_box.currentText()}”.")
            return
        new = self.repl_box.currentText()
        by_page = {}
        for m in ms:
            by_page.setdefault(m["page"], []).append(m)
        if QMessageBox.question(
                self, APP_NAME, f"Thay {len(ms)} chỗ “{self.find_box.currentText()}” bằng “{new}” "
                                f"trên {len(by_page)} trang?") != QMessageBox.StandardButton.Yes:
            return
        v.snapshot()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            a = (0, 0.5, 1)[self.align.currentIndex()]
            for p, lst in by_page.items():
                replace_on_page(v.doc[p], lst, new, a)
        finally:
            QApplication.restoreOverrideCursor()
        v.changed()
        v.show_find_hits([], None)
        self.results.setVisible(False)
        self._invalidate()
        self.info.setText(f"Đã thay {len(ms)} chỗ trên {len(by_page)} trang. Ctrl+Z để hoàn tác.")
        self.main.statusBar().showMessage(f"Đã thay {len(ms)} chỗ. Ctrl+Z để hoàn tác.")

    def done(self, r):
        for i in range(self.main.tabs.count()):
            w = self.main.tabs.widget(i)
            if isinstance(w, DocumentView):
                w.show_find_hits([], None)
        super().done(r)


class PageView(QLabel):
    """Khung hiển thị trang.
    - Chế độ chọn (copy / erase / tsel): kéo để tạo vùng; kéo cạnh hoặc góc để co giãn;
      kéo bên trong để di chuyển vùng.
    - Chế độ khác (line / comment / text): kéo hoặc nhấp để vẽ đường, khoanh ghi chú, chèn chữ.
    - Không bật chế độ nào: giữ chuột trái và kéo để di chuyển trang (như bàn tay của Foxit).
      Chuột giữa (bấm con lăn) kéo trang được ở mọi chế độ.
    Ảnh trang gồm ảnh nền cả trang và ảnh nét của vùng đang nhìn thấy, vẽ ở tiến trình nền.
    """
    drag_finished = Signal(QPoint, QPoint)
    selection_changed = Signal()
    overlay_grab = Signal()          # bắt đầu kéo chữ xem trước
    overlay_drag = Signal(QPoint)    # đang kéo chữ xem trước: độ dời so với lúc bấm (pixel)
    SEL_MODES = ("copy", "erase", "tsel")
    HIT = 7  # bán kính nhận diện tay cầm (pixel)

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setMouseTracking(True)
        self.mode = None
        self.sel = None        # QRect vùng chọn, theo tọa độ màn hình
        self.highlights = []   # các QRect chữ được tô sáng (chế độ Chọn chữ)
        self._op = None        # ("new", gốc) | ("move", lệch) | ("resize", tên tay cầm) | ("draw", điểm đầu)
        self._start = None
        self._end = None
        self._pan = None       # (nút chuột, vị trí chuột ban đầu, giá trị thanh cuộn ngang, dọc)
        self.scroll_area = None
        self.zoom = 1.0        # tỉ lệ điểm ảnh màn hình / điểm PDF
        self.base_pm = None    # ảnh cả trang (có thể kém nét hơn khi zoom lớn, được kéo giãn)
        self.base_scale = None  # tỉ lệ vẽ của ảnh nền (None: ảnh tạm, ví dụ thumbnail)
        self.tiles = {}        # (cột, hàng) -> QPixmap: các ô ảnh nét đúng 1:1 điểm ảnh màn hình
        self.tile_scale = None  # tỉ lệ vẽ của các ô trong self.tiles
        self.shown_key = None
        self.overlay = None    # (QPixmap, QRectF) chữ xem trước khi chèn chữ
        self.focus_hl = None   # QRect kết quả tìm đang chọn (viền cam)
        self.pen_color = QColor("#d32f2f")  # màu xem trước khi vẽ hình / tô chữ
        self.setStyleSheet("background:#525659;")

    dpr_changed = Signal()           # cửa sổ chuyển sang màn hình có độ phân giải / tỉ lệ khác

    def event(self, e):
        t = getattr(QEvent.Type, "DevicePixelRatioChange", None)
        if t is not None and e.type() == t:
            self.dpr_changed.emit()
        return super().event(e)

    def full_scale(self):
        """Tỉ lệ vẽ để mỗi điểm ảnh của trang trùng đúng một điểm ảnh thật của màn hình."""
        return self.zoom * max(1.0, self.devicePixelRatioF())

    def base_exact(self):
        return (self.base_pm is not None and self.base_scale is not None
                and abs(self.base_scale - self.full_scale()) < 1e-3)

    def set_images(self, base=None, scale=None, keep_base=False):
        if not keep_base:
            self.base_pm, self.base_scale = base, scale
        self.update()

    def selection(self):
        return self.sel

    def clear_selection(self):
        self._op = None
        self.sel = None
        self.highlights = []
        self.focus_hl = None
        self._start = self._end = None
        self.update()

    def _handles(self):
        r = self.sel
        cx, cy = r.center().x(), r.center().y()
        return {
            "tl": r.topLeft(), "tr": r.topRight(), "bl": r.bottomLeft(), "br": r.bottomRight(),
            "t": QPoint(cx, r.top()), "b": QPoint(cx, r.bottom()),
            "l": QPoint(r.left(), cy), "r": QPoint(r.right(), cy),
        }

    def _hit(self, pos):
        """Xác định người dùng đang bấm vào tay cầm, bên trong vùng, hay muốn tạo vùng mới."""
        if self.sel is not None and self.mode in self.SEL_MODES:
            for name, p in self._handles().items():
                if (pos - p).manhattanLength() <= self.HIT + 2:
                    return "resize", name
            if self.sel.contains(pos):
                return "move", None
        return "new", None

    def _on_overlay(self, pos):
        return (self.mode == "text" and self.overlay is not None
                and self.overlay[1].adjusted(-4, -4, 4, 4).contains(pos.toPointF()))

    def _cursor_for(self, pos):
        if not self.mode:
            return Qt.CursorShape.OpenHandCursor
        if self._on_overlay(pos):
            return Qt.CursorShape.SizeAllCursor
        if self.mode not in self.SEL_MODES or self.sel is None:
            return Qt.CursorShape.CrossCursor
        kind, name = self._hit(pos)
        if kind == "resize":
            if name in ("tl", "br"):
                return Qt.CursorShape.SizeFDiagCursor
            if name in ("tr", "bl"):
                return Qt.CursorShape.SizeBDiagCursor
            if name in ("t", "b"):
                return Qt.CursorShape.SizeVerCursor
            return Qt.CursorShape.SizeHorCursor
        if kind == "move":
            return Qt.CursorShape.SizeAllCursor
        return Qt.CursorShape.CrossCursor

    def paintEvent(self, event):
        p = QPainter(self)
        dpr = max(1.0, self.devicePixelRatioF())
        exact = self.base_exact()
        if self.base_pm is not None and not self.base_pm.isNull():
            if exact:
                # Ảnh nền đúng độ phân giải màn hình: vẽ 1:1 điểm ảnh thật, không co giãn -> nét căng
                self.base_pm.setDevicePixelRatio(dpr)
                p.drawPixmap(QPointF(0, 0), self.base_pm)
            else:
                p.setRenderHint(QPainter.SmoothPixmapTransform, True)
                p.drawPixmap(QRectF(self.rect()), self.base_pm, QRectF(self.base_pm.rect()))
        else:
            p.fillRect(self.rect(), QColor("#ffffff"))
        if not exact and self.tiles and self.tile_scale is not None \
                and abs(self.tile_scale - self.full_scale()) < 1e-3:
            # Các ô ảnh nét của vùng đang xem, đặt đúng lưới điểm ảnh thật của màn hình
            p.setRenderHint(QPainter.SmoothPixmapTransform, False)
            area = QRectF(event.rect())
            for (tx, ty), pm in self.tiles.items():
                x, y = tx * TILE / dpr, ty * TILE / dpr
                if not area.intersects(QRectF(x, y, pm.width() / dpr, pm.height() / dpr)):
                    continue
                pm.setDevicePixelRatio(dpr)
                p.drawPixmap(QPointF(x, y), pm)
        if self.highlights:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 235, 59, 120))
            for r in self.highlights:
                p.drawRect(r)
        if self.focus_hl is not None:
            p.setPen(QPen(QColor("#ff6d00"), 2))
            p.setBrush(QColor(255, 109, 0, 60))
            p.drawRect(self.focus_hl.adjusted(-2, -2, 2, 2))
        if self.overlay is not None:
            pm, r = self.overlay
            if pm is not None and not pm.isNull():
                p.drawPixmap(r, pm, QRectF(pm.rect()))
            p.setPen(QPen(QColor("#1a73e8"), 1, Qt.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(r)
        if self.mode in self.SEL_MODES and self.sel is not None:
            p.setPen(QPen(QColor("#1a73e8"), 1.5, Qt.DashLine))
            p.setBrush(QColor(26, 115, 232, 45))
            p.drawRect(self.sel)
            p.setPen(QPen(QColor("#1a73e8"), 1))
            p.setBrush(QColor("#ffffff"))
            for pt in self._handles().values():
                p.drawRect(QRect(pt.x() - 4, pt.y() - 4, 8, 8))
        elif self.mode in ("line", "comment") and self._start is not None and self._end is not None:
            if self.mode == "line":
                p.setPen(QPen(QColor("#d32f2f"), 2))
                p.drawLine(self._start, self._end)
            else:
                p.setPen(QPen(QColor("#d32f2f"), 1.5, Qt.DashLine))
                p.drawRect(QRect(self._start, self._end).normalized())
        elif self.mode in SHAPE_PREVIEW and self._start is not None and self._end is not None:
            self._paint_shape_preview(p)
        p.end()

    def _paint_shape_preview(self, p):
        """Hình xem trước khi đang kéo chuột ở các công cụ đánh dấu / vẽ hình / đặt dấu, ảnh."""
        r = QRect(self._start, self._end).normalized()
        c = QColor(self.pen_color)
        p.setRenderHint(QPainter.Antialiasing, True)
        m = self.mode
        if m in ("hl", "ul", "so"):
            fill = QColor(c)
            fill.setAlpha(70)
            p.setPen(QPen(c, 1, Qt.DashLine))
            p.setBrush(fill)
            p.drawRect(r)
        elif m == "arrow":
            p.setPen(QPen(c, 2))
            a, b = QPointF(self._start), QPointF(self._end)
            p.drawLine(a, b)
            dx, dy = b.x() - a.x(), b.y() - a.y()
            n = max((dx * dx + dy * dy) ** 0.5, 1)
            ux, uy = dx / n, dy / n
            for s in (1, -1):
                p.drawLine(b, QPointF(b.x() - 12 * ux + 6 * s * uy, b.y() - 12 * uy - 6 * s * ux))
        elif m == "oval":
            p.setPen(QPen(c, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(r)
        else:
            p.setPen(QPen(c if m in ("rect", "cloud") else QColor("#1a73e8"), 2,
                          Qt.SolidLine if m == "rect" else Qt.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(r)

    # ---------- kéo trang (pan) ----------
    def _pan_start(self, e):
        if self.scroll_area is None:
            return
        h, v = self.scroll_area.horizontalScrollBar(), self.scroll_area.verticalScrollBar()
        self._pan = (e.button(), e.globalPosition().toPoint(), h.value(), v.value())
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def _pan_move(self, e):
        _, start, h0, v0 = self._pan
        d = e.globalPosition().toPoint() - start
        self.scroll_area.horizontalScrollBar().setValue(h0 - d.x())
        self.scroll_area.verticalScrollBar().setValue(v0 - d.y())

    def mousePressEvent(self, e):
        if self._pan is None and self._op is None and (
                e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and not self.mode)):
            self._pan_start(e)
            return
        if not self.mode or e.button() != Qt.LeftButton:
            return
        pos = e.position().toPoint()
        if self._on_overlay(pos):
            self._op = ("ovl", pos)
            self.overlay_grab.emit()
            return
        if self.mode in self.SEL_MODES:
            kind, name = self._hit(pos)
            if kind == "move":
                self._op = ("move", pos - self.sel.topLeft())
            elif kind == "resize":
                self._op = ("resize", name)
            else:
                self._op = ("new", pos)
                self.sel = QRect(pos, pos)
        else:
            self._op = ("draw", pos)
            self._start = self._end = pos
        self.update()

    def mouseMoveEvent(self, e):
        if self._pan is not None:
            self._pan_move(e)
            return
        pos = e.position().toPoint()
        if self._op is None:
            self.setCursor(self._cursor_for(pos))
            return
        kind, extra = self._op
        if kind == "ovl":
            self.overlay_drag.emit(pos - extra)
            return
        if kind == "move":
            self.sel = QRect(pos - extra, self.sel.size())
        elif kind == "resize":
            l, t, rr, b = self.sel.left(), self.sel.top(), self.sel.right(), self.sel.bottom()
            if "l" in extra:
                l = pos.x()
            if "r" in extra:
                rr = pos.x()
            if "t" in extra:
                t = pos.y()
            if "b" in extra:
                b = pos.y()
            self.sel = QRect(QPoint(l, t), QPoint(rr, b)).normalized()
        elif kind == "new":
            self.sel = QRect(extra, pos).normalized()
        elif kind == "draw":
            self._end = pos
        self.update()

    def mouseReleaseEvent(self, e):
        if self._pan is not None:
            if e.button() == self._pan[0]:
                self._pan = None
                self.setCursor(self._cursor_for(e.position().toPoint()))
            return
        if self._op is None or e.button() != Qt.LeftButton:
            return
        kind, _ = self._op
        pos = e.position().toPoint()
        self._op = None
        if kind == "ovl":
            return
        if kind == "draw":
            start = self._start
            self._start = self._end = None
            self.update()
            self.drag_finished.emit(start, pos)
            return
        if self.sel is not None:
            self.sel = self.sel.normalized()
            if self.sel.width() < 4 or self.sel.height() < 4:
                self.sel = None
        self.update()
        self.selection_changed.emit()


PAPER_SIZES = (("A0", 841, 1189), ("A1", 594, 841), ("A2", 420, 594), ("A3", 297, 420),
               ("A4", 210, 297), ("A5", 148, 210), ("Letter", 216, 279), ("Legal", 216, 356))


def paper_name(rect):
    """Tên khổ giấy của trang (A0…A5, Letter…), kèm dọc / ngang; khổ lạ thì ghi kích thước mm."""
    w, h = rect.width * 25.4 / 72, rect.height * 25.4 / 72
    lo, hi = sorted((w, h))
    for name, a, b in PAPER_SIZES:
        if abs(lo - a) <= a * 0.03 and abs(hi - b) <= b * 0.03:
            return f"{name} {'ngang' if w > h else 'dọc'}"
    return f"{w:.0f}×{h:.0f} mm"


class PageCheckList(QListWidget):
    """Danh sách trang có ô tích, xem được hai kiểu: ảnh thu nhỏ hoặc danh sách gọn
    (mỗi trang một dòng, kèm khổ giấy) để chọn nhanh khi file có nhiều trang.
    Shift + bấm ô tích: tích / bỏ cả dải từ ô bấm trước. Bôi nhiều dòng rồi nhấn Space:
    tích / bỏ cả vùng. Với reorder=True: không có ô tích, kéo thả để đổi thứ tự trang."""
    SETTING = "page_pick_view"
    AUTO_LIST = 60  # chưa chọn kiểu xem lần nào: file nhiều hơn số trang này mở sẵn dạng danh sách
    ROLE_PREFIX = Qt.UserRole
    ROLE_PAGE = Qt.UserRole + 1    # số trang gốc (từ 0) của mục
    ROLE_SUFFIX = Qt.UserRole + 2
    moved = Signal()               # (reorder) thứ tự vừa đổi do kéo thả

    def __init__(self, doc, checked=(), reorder=False):
        super().__init__()
        self.doc = doc
        self.reorder = reorder
        self._sizes = None
        self._anchor = None
        self._bulk = False
        self.list_mode = False
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        checked = set(checked)
        for i in range(doc.page_count):
            item = QListWidgetItem(f"Trang {i + 1}")
            item.setData(self.ROLE_PAGE, i)
            if not reorder:
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if i in checked else Qt.CheckState.Unchecked)
            self.addItem(item)
        if not reorder:
            self.itemChanged.connect(self._on_item_changed)
        saved = app_settings().value(self.SETTING, "")
        self.set_list_mode(saved == "list" if saved else doc.page_count > self.AUTO_LIST, save=False)

    # ---------- kiểu xem ----------
    def set_list_mode(self, on, save=True):
        cur = self.currentItem()
        self.list_mode = bool(on)
        if on:
            if self._sizes is None:
                self._sizes = [self._describe(i) for i in range(self.count())]
            self.setViewMode(QListWidget.ListMode)
            self.setFlow(QListWidget.LeftToRight)
            self.setWrapping(True)
            self.setIconSize(QSize(0, 0))
            self.setGridSize(QSize(max(170, self._text_width() + 50), 26))
            self.setSpacing(0)
        else:
            self.setViewMode(QListWidget.IconMode)
            self.setIconSize(QSize(120, 170))
            self.setGridSize(QSize(150, 220))
        if self.reorder:
            # Movement Static tắt kéo thả của Qt; ở đây tự xử lý thả (dropEvent) nên bật lại
            self.setDragEnabled(True)
            self.viewport().setAcceptDrops(True)
            self.setDropIndicatorShown(True)
            self.setDragDropMode(QAbstractItemView.InternalMove)
            self.setDefaultDropAction(Qt.MoveAction)
        self.relabel_all()
        self.doItemsLayout()
        if save:
            app_settings().setValue(self.SETTING, "list" if on else "thumbs")
        if cur is not None:
            self.scrollToItem(cur)

    def _describe(self, i):
        try:
            page = self.doc[i]
            text = paper_name(page.rect)
            label = page.get_label() if hasattr(page, "get_label") else ""
        except Exception:
            return ""
        if label and label != str(i + 1):
            text = f"{label} · {text}"
        return text

    def _text_width(self):
        fm = self.fontMetrics()
        longest = max(self._sizes, key=len, default="")
        n = self.count()
        extra = f" → {n}" if self.reorder else ""
        return fm.horizontalAdvance(f"✔ Trang {n}{extra}   {longest}")

    def page_of(self, row):
        return self.item(row).data(self.ROLE_PAGE)

    def order(self):
        """Thứ tự trang hiện tại: danh sách số trang gốc (từ 0)."""
        return [self.page_of(r) for r in range(self.count())]

    def _relabel(self, i):
        item = self.item(i)
        page = item.data(self.ROLE_PAGE)
        text = f"{item.data(self.ROLE_PREFIX) or ''}Trang {page + 1}{item.data(self.ROLE_SUFFIX) or ''}"
        if self.list_mode and self._sizes and self._sizes[page]:
            text += f"   {self._sizes[page]}"
        if item.text() != text:
            item.setText(text)

    def relabel_all(self):
        self.blockSignals(True)
        for i in range(self.count()):
            self._relabel(i)
        self.blockSignals(False)

    def mark(self, i, prefix="", color=None, suffix=""):
        """Đổi dấu (✔ / ✖) và màu nền của dòng i, giữ đúng chữ theo kiểu xem hiện tại."""
        item = self.item(i)
        item.setData(self.ROLE_PREFIX, prefix)
        item.setData(self.ROLE_SUFFIX, suffix)
        self._relabel(i)
        item.setBackground(QColor(color) if color else QColor(0, 0, 0, 0))

    # ---------- tích theo dải ----------
    def _on_item_changed(self, item):
        if self._bulk:
            return
        row = self.row(item)
        if (QApplication.keyboardModifiers() & Qt.ShiftModifier) and self._anchor is not None:
            lo, hi = sorted((self._anchor, row))
            self._set_range(range(lo, hi + 1), item.checkState())
        self._anchor = row

    def _set_range(self, rows, state):
        self._bulk = True
        self.blockSignals(True)
        for r in rows:
            self.item(r).setCheckState(state)
        self.blockSignals(False)
        self._bulk = False

    def keyPressEvent(self, e):
        sel = self.selectedItems()
        if not self.reorder and e.key() == Qt.Key_Space and len(sel) > 1:
            cur = self.currentItem() or sel[0]
            state = (Qt.CheckState.Unchecked if cur.checkState() == Qt.CheckState.Checked
                     else Qt.CheckState.Checked)
            self._set_range(sorted(self.row(it) for it in sel), state)
            self._anchor = self.row(cur)
            self.itemChanged.emit(cur)  # báo hộp thoại cập nhật một lần
            return
        super().keyPressEvent(e)

    # ---------- đổi thứ tự (reorder) ----------
    def move_rows(self, rows, to):
        """Đưa các dòng rows (giữ thứ tự) tới trước dòng 'to' (= count là cuối)."""
        rows = sorted(set(rows))
        if not rows:
            return
        to -= sum(1 for r in rows if r < to)   # vị trí sau khi đã rút các dòng ra
        items = [self.takeItem(r) for r in reversed(rows)][::-1]
        for k, it in enumerate(items):
            self.insertItem(to + k, it)
        self.setCurrentItem(items[0])   # (đặt mục hiện tại sẽ bỏ chọn các mục khác)
        self.clearSelection()
        for it in items:
            it.setSelected(True)
        self.scrollToItem(items[0])
        self.moved.emit()

    def dropEvent(self, e):
        if not self.reorder or e.source() is not self:
            return super().dropEvent(e)
        pos = e.position().toPoint()
        idx = self.indexAt(pos)
        if idx.isValid():
            r = self.visualRect(idx)
            after = pos.x() > r.center().x() if self.list_mode or self.viewMode() == QListWidget.IconMode \
                else pos.y() > r.center().y()
            to = idx.row() + (1 if after else 0)
        else:
            to = self.count()
        rows = [self.row(it) for it in self.selectedItems()]
        # Không để Qt tự chuyển / chép mục, tự làm ở move_rows cho đúng thứ tự
        e.setDropAction(Qt.CopyAction)
        e.accept()
        self.setState(QAbstractItemView.NoState)
        self.viewport().update()
        QTimer.singleShot(0, lambda: self.move_rows(rows, to))


def view_switch(page_list):
    """Hai nút Ảnh thu nhỏ / Danh sách để đổi kiểu xem của PageCheckList."""
    box = QWidget()
    lay = QHBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    lay.addWidget(QLabel("Xem: "))
    for text, tip, on in (("Ảnh thu nhỏ", "Xem trang dạng ảnh thu nhỏ", False),
                          ("Danh sách", "Xem dạng danh sách gọn, mỗi trang một dòng kèm khổ giấy, "
                                        "hợp khi file có nhiều bản vẽ", True)):
        b = QToolButton()
        b.setText(text)
        b.setToolTip(tip)
        b.setCheckable(True)
        b.setAutoExclusive(True)
        b.setChecked(page_list.list_mode == on)
        b.toggled.connect(lambda checked, v=on: checked and page_list.set_list_mode(v))
        lay.addWidget(b)
    hint = QLabel("  Shift+bấm ô: tích cả dải · bôi nhiều dòng rồi nhấn Space: tích / bỏ cả vùng")
    hint.setObjectName("hint")
    hint.setStyleSheet("color:gray;")
    lay.addWidget(hint)
    return box


class ReorderPagesDialog(QDialog):
    """Sắp xếp trang: xem toàn bộ trang (ảnh thu nhỏ hoặc danh sách), kéo thả hoặc dùng nút
    để đổi thứ tự, rồi áp dụng một lần (Ctrl+Z hoàn tác cả lượt)."""

    def __init__(self, parent, doc, current_page, render_src=None, icons=None):
        super().__init__(parent)
        self.setWindowTitle("Sắp xếp trang")
        self.resize(940, 740)
        self.doc = doc
        self.count = doc.page_count
        root = QVBoxLayout(self)
        root.addWidget(QLabel(
            f"File có {self.count} trang. Kéo thả trang tới chỗ mới (giữ Ctrl / Shift để chọn nhiều trang "
            "rồi kéo cùng lúc), hoặc chọn trang rồi dùng các nút bên dưới."))

        self.list = PageCheckList(doc, reorder=True)
        root.addWidget(self.list, 1)
        self._thumbs = fast_render.ThumbLoader(self.list, 120, 170, self)
        self._next_thumb = 0
        self._thumb_timer = QTimer(self)
        self._thumb_timer.timeout.connect(self._thumb_step)
        if render_src:
            have = set()
            for i, ic in (icons or {}).items():
                if i < self.count and not ic.isNull():
                    self.list.item(i).setIcon(ic)
                    have.add(i)
            self._thumbs.start(render_src[0], render_src[1], self.count, current_page, skip=have)
        else:
            self._thumb_timer.start(0)

        row = QHBoxLayout()
        for text, tip, fn in (
                ("⤒ Lên đầu", "Đưa các trang đang chọn lên đầu tài liệu", lambda: self.move_to(0)),
                ("▲ Lên", "Đưa các trang đang chọn lên trước một trang", lambda: self.step(-1)),
                ("▼ Xuống", "Đưa các trang đang chọn xuống sau một trang", lambda: self.step(1)),
                ("⤓ Xuống cuối", "Đưa các trang đang chọn xuống cuối tài liệu",
                 lambda: self.move_to(self.count))):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda *_, f=fn: f())
            row.addWidget(b)
        row.addSpacing(12)
        row.addWidget(QLabel("Chuyển tới vị trí"))
        self.spin_to = QSpinBox()
        self.spin_to.setRange(1, self.count)
        row.addWidget(self.spin_to)
        b_go = QPushButton("Chuyển")
        b_go.setToolTip("Đưa các trang đang chọn tới vị trí này (trang chọn đầu tiên sẽ là trang số này)")
        b_go.clicked.connect(lambda *_: self.move_to_number(self.spin_to.value()))
        row.addWidget(b_go)
        row.addStretch()
        root.addLayout(row)

        row2 = QHBoxLayout()
        b_rev = QPushButton("Đảo ngược thứ tự")
        b_rev.clicked.connect(lambda *_: self.reverse())
        b_reset = QPushButton("Về thứ tự ban đầu")
        b_reset.clicked.connect(lambda *_: self.reset())
        row2.addWidget(b_rev)
        row2.addWidget(b_reset)
        row2.addStretch()
        sw = view_switch(self.list)
        sw.findChild(QLabel, "hint").setText(
            "  Trang đổi chỗ được tô vàng, ghi vị trí mới sau dấu →")
        row2.addWidget(sw)
        root.addLayout(row2)

        self.lbl_info = QLabel()
        self.lbl_info.setStyleSheet("color:#1a73e8; font-weight:bold;")
        root.addWidget(self.lbl_info)

        bottom = QHBoxLayout()
        bottom.addStretch()
        btn_ok = QPushButton("Áp dụng")
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self.accept)
        btn_cancel = QPushButton("Hủy")
        btn_cancel.clicked.connect(self.reject)
        bottom.addWidget(btn_ok)
        bottom.addWidget(btn_cancel)
        root.addLayout(bottom)

        self.list.moved.connect(self.refresh)
        if 0 <= current_page < self.count:
            self.list.setCurrentRow(current_page)
            self.list.scrollToItem(self.list.item(current_page))
        self.refresh()

    def _thumb_step(self):
        if self._next_thumb >= self.list.count():
            self._thumb_timer.stop()
            return
        it = self.list.item(self._next_thumb)
        it.setIcon(make_icon(self.doc, it.data(PageCheckList.ROLE_PAGE), 0.2))
        self._next_thumb += 1

    def selected_rows(self):
        rows = sorted(self.list.row(it) for it in self.list.selectedItems())
        if not rows and self.list.currentRow() >= 0:
            rows = [self.list.currentRow()]
        return rows

    def move_to(self, to):
        self.list.move_rows(self.selected_rows(), to)

    def move_to_number(self, n):
        """Trang chọn đầu tiên trở thành trang số n trong thứ tự mới."""
        rows = self.selected_rows()
        if not rows:
            return
        rest = [r for r in range(self.list.count()) if r not in rows]
        k = max(0, min(n - 1, len(rest)))
        self.list.move_rows(rows, rest[k] if k < len(rest) else self.list.count())

    def step(self, d):
        rows = self.selected_rows()
        if not rows:
            return
        if d < 0 and rows[0] > 0:
            self.list.move_rows(rows, rows[0] - 1)
        elif d > 0 and rows[-1] < self.list.count() - 1:
            self.list.move_rows(rows, rows[-1] + 2)

    def _rebuild(self, order):
        """Xếp lại danh sách theo thứ tự order (số trang gốc), giữ ảnh đã có."""
        by_page = {}
        while self.list.count():
            it = self.list.takeItem(0)
            by_page[it.data(PageCheckList.ROLE_PAGE)] = it
        for p in order:
            self.list.addItem(by_page[p])
        self.list.moved.emit()

    def reverse(self):
        self._rebuild(self.list.order()[::-1])

    def reset(self):
        self._rebuild(range(self.count))

    def refresh(self):
        order = self.list.order()
        moved = 0
        for r, p in enumerate(order):
            if p != r:
                moved += 1
                self.list.mark(r, "", "#ffe08a", f" → {r + 1}")
            else:
                self.list.mark(r)
        self.lbl_info.setText(f"{moved} trang đổi chỗ. Bấm Áp dụng để lưu thứ tự mới (Ctrl+Z để hoàn tác)."
                              if moved else "Thứ tự chưa thay đổi.")

    def new_order(self):
        return self.list.order()

    def done(self, r):
        self._thumb_timer.stop()
        self._thumbs.stop()
        super().done(r)


class InsertPdfDialog(QDialog):
    """Chèn PDF: tích chọn trang của file cần chèn, chọn vị trí theo số trang của file đang mở.
    Có thể thêm nhiều đợt (mỗi đợt một nhóm trang và một vị trí) rồi chèn một lần."""

    def __init__(self, parent, src_path, target_count, target_page):
        super().__init__(parent)
        self.setWindowTitle("Chèn PDF")
        self.resize(900, 720)
        self.target_count = target_count
        self.queue = []  # các đợt chèn: (vị trí, [chỉ số trang của file chèn])
        self.src = fitz.open(src_path)
        root = QVBoxLayout(self)

        root.addWidget(QLabel(
            f"File chèn: {os.path.basename(src_path)} ({self.src.page_count} trang). "
            "Tích chọn các trang muốn chèn, hoặc gõ số trang vào ô bên dưới."))

        self.list = PageCheckList(self.src)
        root.addWidget(self.list, 1)
        # Thumbnail được vẽ song song ở các tiến trình nền, cửa sổ không bị treo
        self._next_thumb = 0
        self._thumb_timer = QTimer(self)
        self._thumb_timer.timeout.connect(self._thumb_step)
        self._thumbs = fast_render.ThumbLoader(self.list, 120, 170, self)
        self._thumbs.start(src_path, fast_render.new_token(), self.src.page_count)

        row = QHBoxLayout()
        b_all = QPushButton("Chọn tất cả")
        b_all.clicked.connect(lambda *_: self.set_all(Qt.CheckState.Checked))
        b_none = QPushButton("Bỏ chọn tất cả")
        b_none.clicked.connect(lambda *_: self.set_all(Qt.CheckState.Unchecked))
        row.addWidget(b_all)
        row.addWidget(b_none)
        row.addStretch()
        row.addWidget(view_switch(self.list))
        root.addLayout(row)

        frow = QHBoxLayout()
        frow.addWidget(QLabel("Trang cần chèn:"))
        self.ed_pages = QLineEdit()
        self.ed_pages.setPlaceholderText("Ví dụ: 1, 3, 5-8")
        frow.addWidget(self.ed_pages, 1)
        root.addLayout(frow)

        prow = QHBoxLayout()
        prow.addWidget(QLabel("Vị trí chèn:"))
        self.cb_where = QComboBox()
        self.cb_where.addItems(["Sau trang", "Trước trang", "Cuối tài liệu"])
        self.spin_page = QSpinBox()
        self.spin_page.setRange(1, max(1, target_count))
        self.spin_page.setValue(min(max(1, target_page), max(1, target_count)))
        prow.addWidget(self.cb_where)
        prow.addWidget(self.spin_page)
        prow.addWidget(QLabel(f"của file đang mở ({target_count} trang)"))
        prow.addStretch()
        root.addLayout(prow)

        self.lbl_info = QLabel()
        self.lbl_info.setStyleSheet("color:#1a73e8; font-weight:bold;")
        root.addWidget(self.lbl_info)

        qrow = QHBoxLayout()
        b_add = QPushButton("Thêm đợt chèn này ▼")
        b_add.clicked.connect(lambda *_: self.add_batch())
        b_del = QPushButton("Bỏ đợt đã chọn")
        b_del.clicked.connect(lambda *_: self.remove_batch())
        qrow.addWidget(b_add)
        qrow.addWidget(b_del)
        qrow.addWidget(QLabel("Muốn chèn nhiều vị trí: thêm từng đợt, rồi bấm Chèn."))
        qrow.addStretch()
        root.addLayout(qrow)

        self.queue_list = QListWidget()
        self.queue_list.setFixedHeight(100)
        root.addWidget(self.queue_list)

        bottom = QHBoxLayout()
        bottom.addStretch()
        btn_ok = QPushButton("Chèn")
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self.accept_check)
        btn_cancel = QPushButton("Hủy")
        btn_cancel.clicked.connect(self.reject)
        bottom.addWidget(btn_ok)
        bottom.addWidget(btn_cancel)
        root.addLayout(bottom)

        # Kết nối sau khi đã tạo đủ các ô để không gọi cập nhật sớm
        self.list.itemChanged.connect(self.update_info)
        self.ed_pages.textEdited.connect(self.on_text_edited)
        self.cb_where.currentIndexChanged.connect(self.update_info)
        self.spin_page.valueChanged.connect(self.update_info)
        self.update_info()

    def _thumb_step(self):
        if self._next_thumb >= self.list.count():
            self._thumb_timer.stop()
            return
        self.list.item(self._next_thumb).setIcon(make_icon(self.src, self._next_thumb, 0.2))
        self._next_thumb += 1

    def set_all(self, state):
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(state)
        self.list.blockSignals(False)
        self.update_info()

    def on_text_edited(self, text):
        chosen = set(parse_pages(text, self.list.count()))
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(
                Qt.CheckState.Checked if i in chosen else Qt.CheckState.Unchecked)
        self.list.blockSignals(False)
        self.update_info(from_text=True)

    def selected_pages(self):
        """Danh sách chỉ số trang (từ 0) đã tích chọn, giữ thứ tự gốc."""
        return [i for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.CheckState.Checked]

    def insert_at(self):
        """Chỉ số chèn (từ 0): các trang mới sẽ đứng ngay trước vị trí này."""
        where = self.cb_where.currentIndex()
        if where == 0:      # sau trang N
            return self.spin_page.value()
        if where == 1:      # trước trang N
            return self.spin_page.value() - 1
        return self.target_count  # cuối tài liệu

    def where_text(self, at):
        if at >= self.target_count:
            return "cuối tài liệu"
        if at == 0:
            return "trước trang 1"
        return f"sau trang {at}"

    def add_batch(self):
        pages = self.selected_pages()
        if not pages:
            QMessageBox.warning(self, APP_NAME, "Hãy tích ít nhất một trang.")
            return
        self.queue.append((self.insert_at(), pages))
        self.set_all(Qt.CheckState.Unchecked)  # sẵn sàng chọn đợt tiếp theo
        self.refresh_queue()

    def remove_batch(self):
        r = self.queue_list.currentRow()
        if 0 <= r < len(self.queue):
            del self.queue[r]
            self.refresh_queue()

    def refresh_queue(self):
        # Vị trí trong file mới: xếp theo điểm chèn, cùng điểm thì theo thứ tự thêm
        start, shift = {}, 0
        for k in sorted(range(len(self.queue)), key=lambda k: (self.queue[k][0], k)):
            at, pages = self.queue[k]
            start[k] = at + shift + 1
            shift += len(pages)
        self.queue_list.clear()
        for k, (at, pages) in enumerate(self.queue):
            new = format_pages(range(start[k] - 1, start[k] - 1 + len(pages)))
            self.queue_list.addItem(
                f"Đợt {k + 1}: trang {format_pages(pages)} của file chèn → {self.where_text(at)} "
                f"(thành trang {new} trong file mới)")
        self.update_info()

    def update_info(self, *_, from_text=False):
        self.spin_page.setEnabled(self.cb_where.currentIndex() != 2)
        self.mark_checked()
        sel = self.selected_pages()
        if not from_text:
            self.ed_pages.setText(format_pages(sel))
        n = len(sel)
        total = sum(len(pages) for _, pages in self.queue)
        parts = []
        if n:
            parts.append(f"Đang tích {n} trang → {self.where_text(self.insert_at())}.")
        if self.queue:
            parts.append(f"Danh sách: {len(self.queue)} đợt, {total} trang "
                         f"(file mới {self.target_count + total} trang).")
        self.lbl_info.setText(" ".join(parts) or "Chưa chọn trang nào.")

    def mark_checked(self):
        """Tô xanh và gắn dấu ✔ cho trang đang tích, để nhìn rõ trang nào được chọn."""
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            on = self.list.item(i).checkState() == Qt.CheckState.Checked
            self.list.mark(i, "✔ " if on else "", "#9cc2f7" if on else None)
        self.list.blockSignals(False)

    def batches(self):
        """Các đợt sẽ chèn. Chưa thêm đợt nào thì lấy luôn các trang đang tích."""
        if self.queue:
            return list(self.queue)
        pages = self.selected_pages()
        return [(self.insert_at(), pages)] if pages else []

    def accept_check(self):
        if self.queue and self.selected_pages():
            r = QMessageBox.question(
                self, APP_NAME, "Còn trang đang tích chưa thêm vào danh sách. Chèn cả các trang này?",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
            if r == QMessageBox.Cancel:
                return
            if r == QMessageBox.Yes:
                self.add_batch()
        if not self.batches():
            QMessageBox.warning(self, APP_NAME, "Hãy chọn ít nhất một trang.")
            return
        self.accept()

    def done(self, result):
        self._thumb_timer.stop()
        self._thumbs.stop()
        self.src.close()
        super().done(result)


class DeletePagesDialog(QDialog):
    """Xóa trang: tích chọn một hoặc nhiều trang bất kỳ của file đang mở,
    hoặc gõ dải trang như 1, 3, 5-8. Hai cách chọn luôn khớp nhau."""
    TITLE = "Xóa trang"
    ACTION = "xóa"            # dùng trong câu hướng dẫn
    FIELD = "Trang cần xóa:"
    BUTTON = "Xóa"
    MARK = "✖ "
    COLOR = "#f6b6b1"

    def __init__(self, parent, doc, current_page, render_src=None, icons=None):
        super().__init__(parent)
        self.setWindowTitle(self.TITLE)
        self.resize(900, 720)
        self.doc = doc
        self.count = doc.page_count
        root = self.root = QVBoxLayout(self)

        root.addWidget(QLabel(
            f"File đang mở có {self.count} trang. Tích chọn các trang muốn {self.ACTION}, "
            "hoặc gõ số trang vào ô bên dưới."))

        self.list = PageCheckList(doc, (current_page,))
        root.addWidget(self.list, 1)
        self._next_thumb = 0
        self._thumb_timer = QTimer(self)
        self._thumb_timer.timeout.connect(self._thumb_step)
        self._thumbs = fast_render.ThumbLoader(self.list, 120, 170, self)
        if render_src:
            # Dùng lại thumbnail đã có của tab, phần còn thiếu vẽ song song ở tiến trình nền
            have = set()
            for i, ic in (icons or {}).items():
                if i < self.count and not ic.isNull():
                    self.list.item(i).setIcon(ic)
                    have.add(i)
            self._thumbs.start(render_src[0], render_src[1], self.count, current_page, skip=have)
        else:
            self._thumb_timer.start(0)

        row = QHBoxLayout()
        for text, fn in (("Chọn tất cả", lambda i: True),
                         ("Bỏ chọn tất cả", lambda i: False),
                         ("Trang lẻ", lambda i: i % 2 == 0),
                         ("Trang chẵn", lambda i: i % 2 == 1)):
            b = QPushButton(text)
            b.clicked.connect(lambda *_, f=fn: self.set_where(f))
            row.addWidget(b)
        row.addStretch()
        row.addWidget(view_switch(self.list))
        root.addLayout(row)

        prow = QHBoxLayout()
        prow.addWidget(QLabel(self.FIELD))
        self.ed_pages = QLineEdit()
        self.ed_pages.setPlaceholderText("Ví dụ: 1, 3, 5-8")
        prow.addWidget(self.ed_pages, 1)
        root.addLayout(prow)

        self.lbl_info = QLabel()
        self.lbl_info.setStyleSheet("color:#c5221f; font-weight:bold;")
        root.addWidget(self.lbl_info)

        bottom = QHBoxLayout()
        bottom.addStretch()
        btn_ok = self.btn_ok = QPushButton(self.BUTTON)
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self.accept_check)
        btn_cancel = QPushButton("Hủy")
        btn_cancel.clicked.connect(self.reject)
        bottom.addWidget(btn_ok)
        bottom.addWidget(btn_cancel)
        root.addLayout(bottom)

        self.list.itemChanged.connect(self.on_checks_changed)
        self.ed_pages.textEdited.connect(self.on_text_edited)
        self.on_checks_changed()
        if 0 <= current_page < self.count:
            self.list.scrollToItem(self.list.item(current_page))

    def _thumb_step(self):
        if self._next_thumb >= self.list.count():
            self._thumb_timer.stop()
            return
        self.list.item(self._next_thumb).setIcon(make_icon(self.doc, self._next_thumb, 0.2))
        self._next_thumb += 1

    def selected_pages(self):
        return [i for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.CheckState.Checked]

    def _apply_checks(self, chosen):
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            on = i in chosen
            self.list.item(i).setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            self.list.mark(i, self.MARK if on else "", self.COLOR if on else None)
        self.list.blockSignals(False)

    def set_where(self, fn):
        self._apply_checks({i for i in range(self.count) if fn(i)})
        self.on_checks_changed()

    def on_checks_changed(self, *_):
        pages = self.selected_pages()
        self._apply_checks(set(pages))
        self.ed_pages.setText(format_pages(pages))
        self.update_info(pages)

    def on_text_edited(self, text):
        pages = parse_pages(text, self.count)
        self._apply_checks(set(pages))
        self.update_info(pages)

    def update_info(self, pages):
        if not pages:
            self.lbl_info.setText("Chưa chọn trang nào.")
        elif len(pages) >= self.count:
            self.lbl_info.setText("Không thể xóa hết tất cả các trang.")
        else:
            self.lbl_info.setText(
                f"Sẽ xóa {len(pages)} trang: {format_pages(pages)}. "
                f"File còn {self.count - len(pages)} trang.")

    def accept_check(self):
        pages = self.selected_pages()
        if not pages:
            QMessageBox.warning(self, APP_NAME, "Hãy chọn ít nhất một trang để xóa.")
            return
        if len(pages) >= self.count:
            QMessageBox.warning(self, APP_NAME, "Phải giữ lại ít nhất một trang.")
            return
        self.accept()

    def done(self, r):
        self._thumb_timer.stop()
        self._thumbs.stop()
        super().done(r)


class ExtractPagesDialog(DeletePagesDialog):
    """Trích trang: chọn các trang bất kỳ, sao chép hoặc cắt chúng ra một file PDF mới.
    Sao chép: file đang mở giữ nguyên. Cắt: các trang chỉ bị bỏ khỏi tài liệu đang mở
    (có thể Ctrl+Z), file trên đĩa không đổi cho tới khi bạn bấm Lưu."""
    TITLE = "Trích trang ra file mới"
    ACTION = "trích ra file mới"
    FIELD = "Trang cần trích:"
    BUTTON = "Lưu thành file mới…"
    MARK = "✔ "
    COLOR = "#b7dfc0"

    def __init__(self, parent, doc, current_page, render_src=None, icons=None):
        super().__init__(parent, doc, current_page, render_src, icons)
        box = QVBoxLayout()
        self.rb_copy = QRadioButton(
            "Sao chép trang: lưu các trang đã chọn thành file mới, file đang mở giữ nguyên")
        self.rb_cut = QRadioButton(
            "Cắt trang: lưu thành file mới, rồi bỏ các trang đó khỏi file đang mở "
            "(chưa ghi lên đĩa cho tới khi bấm Lưu, Ctrl+Z để hoàn tác)")
        self.rb_copy.setChecked(True)
        self.cb_open = QCheckBox("Mở file mới trong tab khác sau khi lưu")
        self.cb_open.setChecked(True)
        for w in (self.rb_copy, self.rb_cut, self.cb_open):
            box.addWidget(w)
            if isinstance(w, QRadioButton):
                w.toggled.connect(lambda *_: self.update_info(self.selected_pages()))
        self.root.insertLayout(self.root.count() - 1, box)
        self.lbl_info.setStyleSheet("color:#137333; font-weight:bold;")
        self.update_info(self.selected_pages())

    def is_cut(self):
        return self.rb_cut.isChecked()

    def update_info(self, pages):
        if not hasattr(self, "rb_cut"):  # lúc lớp cha đang dựng giao diện
            return super().update_info(pages)
        if not pages:
            self.lbl_info.setText("Chưa chọn trang nào.")
        elif self.is_cut() and len(pages) >= self.count:
            self.lbl_info.setText("Không thể cắt hết tất cả các trang (hãy dùng Sao chép).")
        elif self.is_cut():
            self.lbl_info.setText(
                f"File mới có {len(pages)} trang: {format_pages(pages)}. "
                f"File đang mở còn {self.count - len(pages)} trang.")
        else:
            self.lbl_info.setText(
                f"File mới có {len(pages)} trang: {format_pages(pages)}. File đang mở không thay đổi.")

    def accept_check(self):
        pages = self.selected_pages()
        if not pages:
            QMessageBox.warning(self, APP_NAME, "Hãy chọn ít nhất một trang.")
            return
        if self.is_cut() and len(pages) >= self.count:
            QMessageBox.warning(self, APP_NAME, "Không thể cắt hết tất cả các trang. Hãy chọn Sao chép.")
            return
        self.accept()


class BatchExportDialog(QDialog):
    """Xuất hàng loạt Word / Excel / PDF sang PDF: riêng từng file hoặc nối thành một."""

    def __init__(self, parent=None, files=()):
        super().__init__(parent)
        self.setWindowTitle("Xuất hàng loạt sang PDF")
        self.resize(680, 600)
        root = QVBoxLayout(self)

        self.lbl_hint = QLabel(
            "Thêm file Word, Excel, PowerPoint hoặc PDF (chọn được nhiều file). "
            "Thứ tự trong danh sách là thứ tự khi nối. Có thể kéo thả để sắp xếp.")
        self.lbl_hint.setWordWrap(True)
        root.addWidget(self.lbl_hint)

        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        root.addWidget(self.list, 1)

        row = QHBoxLayout()
        buttons = [
            ("Thêm file…", self.add_files),
            ("Bỏ file đã chọn", self.remove_selected),
            ("Lên ▲", lambda: self.move_selected(-1)),
            ("Xuống ▼", lambda: self.move_selected(1)),
            ("Xóa hết", self.list.clear),
        ]
        for text, fn in buttons:
            b = QPushButton(text)
            b.clicked.connect(lambda *_, f=fn: f())
            row.addWidget(b)
        root.addLayout(row)

        self.rb_sep = QRadioButton("Xuất thành từng file PDF riêng")
        self.rb_merge = QRadioButton("Nối tất cả thành một file PDF, tên file:")
        self.rb_sep.setChecked(True)
        self.name_edit = QLineEdit("Tai-lieu-gop.pdf")
        mrow = self.mrow = QHBoxLayout()
        mrow.addWidget(self.rb_merge)
        mrow.addWidget(self.name_edit, 1)
        root.addWidget(self.rb_sep)
        root.addLayout(mrow)

        orow = QHBoxLayout()
        orow.addWidget(QLabel("Lưu vào thư mục:"))
        self.out_edit = QLineEdit()
        browse = QPushButton("Chọn thư mục…")
        browse.clicked.connect(self.pick_folder)
        orow.addWidget(self.out_edit, 1)
        orow.addWidget(browse)
        root.addLayout(orow)

        self.progress = QProgressBar()
        root.addWidget(self.progress)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(170)
        root.addWidget(self.log)

        bottom = QHBoxLayout()
        bottom.addStretch()
        self.btn_go = QPushButton("Xuất PDF")
        self.btn_go.setDefault(True)
        self.btn_go.clicked.connect(self.run_export)
        btn_close = QPushButton("Đóng")
        btn_close.clicked.connect(self.reject)
        bottom.addWidget(self.btn_go)
        bottom.addWidget(btn_close)
        root.addLayout(bottom)

        for f in files:
            self.add_path(f)

    # ---- quản lý danh sách ----
    def add_files(self):
        exts = " ".join("*" + e for e in sorted(converter.SUPPORTED))
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Chọn file", "", f"Word, Excel, PowerPoint, PDF ({exts});;Tất cả (*.*)")
        for p in paths:
            self.add_path(p)

    def add_path(self, p):
        if Path(p).suffix.lower() not in converter.SUPPORTED:
            self.log.append(f"Bỏ qua (không phải Word, Excel, PowerPoint hay PDF): {p}")
            return
        if any(self.list.item(i).text() == p for i in range(self.list.count())):
            return
        self.list.addItem(p)
        if not self.out_edit.text():
            self.out_edit.setText(os.path.dirname(p))

    def remove_selected(self):
        rows = sorted({self.list.row(i) for i in self.list.selectedItems()}, reverse=True)
        for r in rows:
            self.list.takeItem(r)

    def move_selected(self, d):
        r = self.list.currentRow()
        if r < 0 or not (0 <= r + d < self.list.count()):
            return
        item = self.list.takeItem(r)
        self.list.insertItem(r + d, item)
        self.list.setCurrentRow(r + d)

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Chọn thư mục lưu", self.out_edit.text())
        if d:
            self.out_edit.setText(d)

    # ---- xuất ----
    def run_export(self):
        items = [self.list.item(i).text() for i in range(self.list.count())]
        if not items:
            QMessageBox.information(self, APP_NAME, "Hãy thêm ít nhất một file.")
            return
        out_dir = self.out_edit.text().strip() or os.path.dirname(items[0])
        os.makedirs(out_dir, exist_ok=True)
        merge = self.rb_merge.isChecked()

        self.btn_go.setEnabled(False)
        self.log.clear()
        self.progress.setRange(0, len(items) + (1 if merge else 0))
        self.progress.setValue(0)
        tmp = tempfile.mkdtemp(prefix="pdfed_")
        made, fails = [], 0
        try:
            for i, src in enumerate(items, 1):
                self.log.append(f"[{i}/{len(items)}] {os.path.basename(src)}")
                QApplication.processEvents()
                try:
                    if merge:
                        dst = os.path.join(tmp, f"{i:04d}.pdf")
                    else:
                        dst = unique_path(out_dir, Path(src).stem + ".pdf")
                    converter.to_pdf(src, dst)
                    made.append(dst)
                    if not merge:
                        self.log.append(f"    → {dst}")
                except Exception as e:
                    fails += 1
                    self.log.append(f"    LỖI: {e}")
                self.progress.setValue(i)

            if merge and made:
                name = self.name_edit.text().strip() or "Tai-lieu-gop.pdf"
                if not name.lower().endswith(".pdf"):
                    name += ".pdf"
                final = unique_path(out_dir, name)
                self.log.append(f"Đang nối {len(made)} file…")
                QApplication.processEvents()
                try:
                    pdf_ops.merge_pdfs(made, final)
                    self.log.append(f"    → {final}")
                except Exception as e:
                    fails += 1
                    self.log.append(f"    LỖI khi nối: {e}")
                self.progress.setValue(self.progress.maximum())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            self.btn_go.setEnabled(True)

        self.log.append(f"Xong: {len(made)} thành công, {fails} lỗi.")
        if made and os.name == "nt":
            os.startfile(out_dir)


class MergePdfDialog(BatchExportDialog):
    """Nối PDF theo thứ tự trong danh sách: thành một file mới, hoặc vào file đang mở.
    File đang mở là một dòng (★) trong danh sách nên đặt được ở đầu, cuối hay giữa các file khác."""
    CURRENT = "__current__"

    def __init__(self, parent=None, files=(), current=None):
        super().__init__(parent)
        self.current = current      # DocumentView đang mở (None nếu chưa mở file nào)
        self.setWindowTitle("Nối file PDF")
        self.lbl_hint.setText(
            "Thêm các file PDF cần nối (chọn được nhiều file cùng lúc). File được nối theo thứ tự "
            "trong danh sách: kéo thả, hoặc chọn file rồi bấm Lên / Xuống để đổi thứ tự.")
        root = self.layout()
        self.rb_new = QRadioButton("Nối các file trong danh sách thành một file mới")
        self.rb_into = QRadioButton("Nối vào file đang mở" +
                                    (f": {current.name()}" if current is not None else " (chưa mở file nào)"))
        self.rb_into.setEnabled(current is not None)
        mode_box = QVBoxLayout()
        mode_box.addWidget(self.rb_new)
        mode_box.addWidget(self.rb_into)
        root.insertLayout(1, mode_box)
        self.rb_new.setChecked(True)
        self.rb_into.toggled.connect(self.on_mode)

        self.rb_merge.setChecked(True)
        self.rb_merge.hide()  # luôn nối; chỉ cần nhãn cho ô tên file
        self.name_label = QLabel("Tên file sau khi nối:")
        self.mrow.insertWidget(0, self.name_label)
        self.rb_sep.hide()
        self.cb_open = QCheckBox("Mở file vừa nối")
        self.cb_open.setChecked(True)
        root.insertWidget(root.indexOf(self.progress), self.cb_open)
        # Đường dẫn dài: rút gọn ở giữa để luôn thấy tên file
        self.list.setTextElideMode(Qt.ElideMiddle)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.btn_go.setText("Nối PDF")
        sort_btn = QPushButton("Sắp xếp theo tên")
        sort_btn.clicked.connect(self.sort_by_name)
        for i in range(root.count()):
            item = root.itemAt(i)
            lay = item.layout() if item is not None else None
            if lay is not None and any(isinstance(lay.itemAt(k).widget(), QPushButton)
                                       and lay.itemAt(k).widget().text() == "Xóa hết" for k in range(lay.count())):
                lay.addWidget(sort_btn)
                break
        if current is not None:
            self.add_current()
            if current.path:
                self.out_edit.setText(os.path.dirname(current.path))
        for f in files:
            self.add_path(f)

    # ---- dòng "file đang mở" ----
    def current_row(self):
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole) == self.CURRENT:
                return i
        return -1

    def add_current(self, row=0):
        if self.current is None or self.current_row() >= 0:
            return
        it = QListWidgetItem(f"★ File đang mở: {self.current.name()} ({self.current.doc.page_count} trang)")
        it.setData(Qt.UserRole, self.CURRENT)
        f = it.font()
        f.setBold(True)
        it.setFont(f)
        it.setForeground(QColor("#1a73e8"))
        self.list.insertItem(row, it)

    def on_mode(self, *_):
        into = self.rb_into.isChecked()
        if into:
            self.add_current()
        for w in (self.name_label, self.name_edit, self.out_edit, self.cb_open):
            w.setEnabled(not into)
        self.btn_go.setText("Nối vào file đang mở" if into else "Nối PDF")

    def sort_by_name(self):
        items = [self.list.takeItem(0) for _ in range(self.list.count())]
        cur = [it for it in items if it.data(Qt.UserRole) == self.CURRENT]
        rest = sorted((it for it in items if it.data(Qt.UserRole) != self.CURRENT),
                      key=lambda it: os.path.basename(it.text()).lower())
        for it in cur + rest:   # file đang mở giữ ở đầu
            self.list.addItem(it)

    def add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Chọn các file PDF", "", "PDF (*.pdf)")
        for p in paths:
            self.add_path(p)

    def add_path(self, p):
        if Path(p).suffix.lower() != ".pdf":
            self.log.append(f"Bỏ qua (không phải PDF): {p}")
            return
        if self.current is not None and self.current.path and \
                os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(self.current.path)):
            self.add_current()   # chính là file đang mở: dùng dòng ★ (có cả phần đã sửa chưa lưu)
            return
        super().add_path(p)

    # ---- nối ----
    def entries(self):
        return [(self.list.item(i).data(Qt.UserRole) == self.CURRENT, self.list.item(i).text())
                for i in range(self.list.count())]

    def run_export(self):
        into = self.rb_into.isChecked()
        if into:
            self.add_current()
        items = self.entries()
        if len(items) < 2:
            QMessageBox.information(self, APP_NAME, "Hãy thêm ít nhất hai file PDF (tính cả file đang mở).")
            return
        # Kiểm tra trước: một file lỗi thì không nối, tránh tạo file thiếu trang
        bad = []
        for is_cur, p in items:
            if is_cur:
                continue
            try:
                with fitz.open(p) as d:
                    if d.needs_pass:
                        bad.append(f"{os.path.basename(p)}: có mật khẩu")
            except Exception:
                bad.append(f"{os.path.basename(p)}: không mở được")
        if bad:
            QMessageBox.warning(self, APP_NAME, "Chưa nối được:\n" + "\n".join(bad))
            return
        self.btn_go.setEnabled(False)
        self.log.clear()
        self.progress.setRange(0, len(items))
        out = fitz.open()
        try:
            for i, (is_cur, p) in enumerate(items, 1):
                self.log.append(f"[{i}/{len(items)}] {os.path.basename(p) if not is_cur else self.current.name()}")
                QApplication.processEvents()
                if is_cur:
                    with fitz.open(stream=self.current.doc.tobytes(), filetype="pdf") as src:
                        out.insert_pdf(src)
                else:
                    with fitz.open(p) as src:
                        out.insert_pdf(src)
                self.progress.setValue(i)
            if into:
                pos = 0   # trang đầu của file đang mở trong file mới
                for is_cur, p in items:
                    if is_cur:
                        break
                    with fitz.open(p) as src:
                        pos += src.page_count
                self.current.replace_doc(out.tobytes(garbage=3, deflate=True), pos)
                self.log.append(f"Xong: file đang mở giờ có {out.page_count} trang (chưa lưu). "
                                "Bấm Lưu (Ctrl+S) để ghi lại, Ctrl+Z để hoàn tác.")
                self.accept()
                return
            name = self.name_edit.text().strip() or "Tai-lieu-gop.pdf"
            if not name.lower().endswith(".pdf"):
                name += ".pdf"
            out_dir = self.out_edit.text().strip() or os.path.dirname(next(p for c, p in items if not c))
            os.makedirs(out_dir, exist_ok=True)
            final = unique_path(out_dir, name)
            out.save(final, garbage=3, deflate=True)
            self.log.append(f"Xong: {out.page_count} trang → {final}")
            if self.cb_open.isChecked() and self.parent() is not None:
                self.parent().open_path(final)
                self.accept()
        except Exception as e:  # noqa: BLE001
            self.log.append(f"LỖI khi nối: {e}")
        finally:
            out.close()
            self.btn_go.setEnabled(True)


def split_ranges(count, kind, value):
    """Chia count trang thành các nhóm liên tiếp [(đầu, cuối)] (từ 0).
    kind: 'every' (mỗi value trang), 'single' (từng trang), 'at' (tách ngay trước các trang trong chuỗi value)."""
    if kind == "single":
        return [(i, i) for i in range(count)]
    if kind == "every":
        n = max(1, int(value))
        return [(i, min(i + n, count) - 1) for i in range(0, count, n)]
    cuts = sorted({p for p in parse_pages(value, count) if p > 0})   # trang 1 không tách được
    starts = [0] + cuts
    return [(a, (starts[k + 1] - 1) if k + 1 < len(starts) else count - 1) for k, a in enumerate(starts)]


class SplitPdfDialog(QDialog):
    """Tách một file PDF thành nhiều file nhỏ: mỗi N trang, từng trang, hoặc tại các trang chỉ định."""

    def __init__(self, parent, count, base, folder):
        super().__init__(parent)
        self.setWindowTitle("Tách PDF thành nhiều file")
        self.count = count
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"File đang mở có {count} trang. Cách tách:"))

        self.r_every = QRadioButton("Mỗi")
        self.every = QSpinBox()
        self.every.setRange(1, max(1, count))
        self.every.setValue(min(10, max(1, count)))
        row = QHBoxLayout()
        row.addWidget(self.r_every)
        row.addWidget(self.every)
        row.addWidget(QLabel("trang một file"))
        row.addStretch(1)
        lay.addLayout(row)

        self.r_single = QRadioButton("Mỗi trang một file")
        lay.addWidget(self.r_single)

        self.r_at = QRadioButton("Tách tại trang:")
        self.at = QLineEdit()
        self.at.setPlaceholderText("ví dụ: 50  hoặc  20, 50, 80")
        self.at.textEdited.connect(lambda *_: self.r_at.setChecked(True))
        row = QHBoxLayout()
        row.addWidget(self.r_at)
        row.addWidget(self.at, 1)
        lay.addLayout(row)
        lay.addWidget(QLabel("   (trang ghi ở đây sẽ là trang đầu của file mới, ví dụ 50 → trang 1-49 và 50-hết)"))
        self.r_every.setChecked(True)
        self.every.valueChanged.connect(lambda *_: self.r_every.setChecked(True))

        lay.addWidget(QLabel("Lưu vào thư mục:"))
        row = QHBoxLayout()
        self.folder = QLineEdit(folder)
        pick = QPushButton("Chọn…")
        pick.clicked.connect(self.pick_folder)
        row.addWidget(self.folder, 1)
        row.addWidget(pick)
        lay.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Tên file bắt đầu bằng:"))
        self.prefix = QLineEdit(base)
        row.addWidget(self.prefix, 1)
        lay.addLayout(row)
        self.cb_open = QCheckBox("Mở thư mục sau khi tách xong")
        self.cb_open.setChecked(True)
        lay.addWidget(self.cb_open)

        self.summary = QLabel()
        self.summary.setStyleSheet("color: #1a73e8; font-weight: bold;")
        lay.addWidget(self.summary)
        for sig in (self.r_every.toggled, self.r_single.toggled, self.r_at.toggled,
                    self.every.valueChanged, self.at.textChanged, self.prefix.textChanged):
            sig.connect(self.update_summary)

        row = QHBoxLayout()
        row.addStretch(1)
        ok, cancel = QPushButton("Tách"), QPushButton("Hủy")
        ok.setDefault(True)
        ok.clicked.connect(self.accept_check)
        cancel.clicked.connect(self.reject)
        row.addWidget(ok)
        row.addWidget(cancel)
        lay.addLayout(row)
        self.update_summary()

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Chọn thư mục lưu các file tách", self.folder.text())
        if d:
            self.folder.setText(d)

    def choice(self):
        if self.r_single.isChecked():
            return "single", None
        if self.r_at.isChecked():
            return "at", self.at.text()
        return "every", self.every.value()

    def ranges(self):
        return split_ranges(self.count, *self.choice())

    def file_name(self, k, a, b, total):
        width = max(2, len(str(total)))
        pages = f"trang {a + 1}" if a == b else f"trang {a + 1}-{b + 1}"
        return f"{self.prefix.text().strip() or 'tach'}_{k + 1:0{width}d} ({pages}).pdf"

    def update_summary(self, *_):
        r = self.ranges()
        if len(r) < 2:
            self.summary.setText("Cách tách này chỉ ra 1 file. Hãy chọn lại.")
            return
        names = [self.file_name(k, a, b, len(r)) for k, (a, b) in enumerate(r)]
        shown = ", ".join(names[:2]) + (f", … {names[-1]}" if len(names) > 2 else "")
        self.summary.setText(f"Sẽ tạo {len(r)} file: {shown}")

    def accept_check(self):
        kind, value = self.choice()
        if kind == "at" and not parse_pages(value, self.count):
            QMessageBox.warning(self, APP_NAME, "Hãy nhập trang cần tách, ví dụ: 50 hoặc 20, 50, 80")
            self.at.setFocus()
            return
        if len(self.ranges()) < 2:
            QMessageBox.warning(self, APP_NAME, "Cách tách này chỉ ra 1 file. Hãy chọn lại.")
            return
        if not self.folder.text().strip():
            QMessageBox.warning(self, APP_NAME, "Hãy chọn thư mục lưu.")
            return
        self.accept()


LAYOUTS = ("single", "continuous", "facing", "cont_facing")
CONTINUOUS = ("continuous", "cont_facing")
FACING = ("facing", "cont_facing")
SIDE_CAP = 2000             # cạnh dài tối đa (điểm ảnh) của ảnh các trang phụ (không phải trang đang sửa)
SIDE_CACHE_BYTES = 350 << 20  # bộ nhớ tối đa cho ảnh các trang phụ


class PagesCanvas(QWidget):
    """Vùng vẽ chứa các trang theo bố cục: một trang, cuộn liên tục, hai trang, hai trang liên tục.
    Trang đang sửa là khung PageView (child) đặt đúng chỗ; các trang khác được vẽ bằng ảnh nền."""
    GAP = 14
    MARGIN = 12
    page_clicked = Signal(int)          # nhấp vào một trang không phải trang đang sửa
    page_double_clicked = Signal(int)

    def __init__(self, owner, child=None):
        super().__init__()
        self.owner = owner
        self.child = child
        if child is not None:
            child.setParent(self)
        self.mode = "single"
        self.cover = False
        self.zoom = 1.0
        self.current = 0
        self.rects = {}       # chỉ số trang -> QRect
        self.row_of = {}      # chỉ số trang -> số hàng
        self.rows = []
        self._pan = None
        self.scroll_area = None

    def build_rows(self, n):
        if self.mode in FACING:
            first = [[0]] if self.cover and n else []
            start = 1 if self.cover else 0
            rows = first + [list(range(i, min(i + 2, n))) for i in range(start, n, 2)]
        else:
            rows = [[i] for i in range(n)]
        if self.mode not in CONTINUOUS:
            rows = [r for r in rows if self.current in r] or [[self.current]]
        return rows

    def relayout(self):
        doc = self.owner.doc
        if not doc:
            return
        n = doc.page_count
        self.current = max(0, min(self.current, n - 1))
        self.rows = self.build_rows(n)
        z = self.zoom
        sizes = {}
        for row in self.rows:
            for i in row:
                r = doc[i].rect
                sizes[i] = (max(1, round(r.width * z)), max(1, round(r.height * z)))
        widths = [sum(sizes[i][0] for i in row) + self.GAP * (len(row) - 1) for row in self.rows]
        # Hàng hai trang mà chỉ có một trang (bìa, trang cuối lẻ): chừa chỗ như hàng đủ hai trang
        if self.mode in FACING:
            slot = max(sizes[i][0] for i in sizes)
            widths = [max(w, slot * 2 + self.GAP) for w in widths]
        total_w = max(widths) + 2 * self.MARGIN
        y = self.MARGIN
        self.rects, self.row_of = {}, {}
        for k, row in enumerate(self.rows):
            h = max(sizes[i][1] for i in row)
            used = sum(sizes[i][0] for i in row) + self.GAP * (len(row) - 1)
            if self.mode in FACING and len(row) == 1:
                slot = (widths[k] - self.GAP) // 2
                lone_right = self.cover and row[0] == 0
                x = (total_w - widths[k]) // 2 + (slot + self.GAP if lone_right else 0) + (slot - sizes[row[0]][0]) // 2
            else:
                x = (total_w - used) // 2
            for i in row:
                w, hh = sizes[i]
                self.rects[i] = QRect(x, y + (h - hh) // 2, w, hh)
                self.row_of[i] = k
                x += w + self.GAP
            y += h + self.GAP
        self.setFixedSize(total_w, y - self.GAP + self.MARGIN)
        if self.child is not None and self.current in self.rects:
            self.child.move(self.rects[self.current].topLeft())
        self.update()

    def page_at(self, pos, nearest=False):
        best, best_d = None, None
        for i, r in self.rects.items():
            if r.contains(pos):
                return i
            if nearest:
                dy = max(r.top() - pos.y(), 0, pos.y() - r.bottom())
                dx = max(r.left() - pos.x(), 0, pos.x() - r.right())
                d = dx * dx + dy * dy
                if best_d is None or d < best_d:
                    best, best_d = i, d
        return best

    def paintEvent(self, event):
        p = QPainter(self)
        area = event.rect()
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        for i, r in self.rects.items():
            if (self.child is not None and i == self.current) or not r.intersects(area.adjusted(-4, -4, 4, 4)):
                continue
            p.fillRect(r.adjusted(2, 2, 3, 3), QColor(0, 0, 0, 40))   # bóng đổ nhẹ
            pm = self.owner.side_image(i, self)
            if pm is not None and not pm.isNull():
                p.drawPixmap(QRectF(r), pm, QRectF(pm.rect()))
            else:
                p.fillRect(r, QColor("#ffffff"))
        if self.child is not None and self.current in self.rects:
            r = self.rects[self.current]
            p.fillRect(r.adjusted(2, 2, 3, 3), QColor(0, 0, 0, 40))
        p.end()

    # Kéo để di chuyển trang (như bàn tay) ở khoảng trống / trang phụ; nhấp trang phụ để chọn trang đó
    def mousePressEvent(self, e):
        if self.scroll_area is not None and e.button() in (Qt.LeftButton, Qt.MiddleButton):
            h, v = self.scroll_area.horizontalScrollBar(), self.scroll_area.verticalScrollBar()
            self._pan = (e.globalPosition().toPoint(), h.value(), v.value(), e.position().toPoint())
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._pan is None:
            return
        start, h0, v0, _ = self._pan
        d = e.globalPosition().toPoint() - start
        self.scroll_area.horizontalScrollBar().setValue(h0 - d.x())
        self.scroll_area.verticalScrollBar().setValue(v0 - d.y())

    def mouseReleaseEvent(self, e):
        if self._pan is None:
            return
        start, _, _, pos = self._pan
        self._pan = None
        self.unsetCursor()
        if (e.globalPosition().toPoint() - start).manhattanLength() < 4 and e.button() == Qt.LeftButton:
            i = self.page_at(pos)
            if i is not None:
                self.page_clicked.emit(i)

    def mouseDoubleClickEvent(self, e):
        i = self.page_at(e.position().toPoint())
        if i is not None:
            self.page_double_clicked.emit(i)


class SplitScroll(QScrollArea):
    """Khung xem thứ hai khi chia đôi màn hình: cuộn, kéo, Ctrl + lăn chuột để phóng to / thu nhỏ."""
    zoom_step = Signal(int)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier and e.angleDelta().y():
            self.zoom_step.emit(1 if e.angleDelta().y() > 0 else -1)
            e.accept()
            return
        super().wheelEvent(e)


class PageScroll(QScrollArea):
    """Khung cuộn trang. Lăn chuột để xem trong trang; khi đã cuộn hết trang,
    lăn tiếp sẽ chuyển sang bản vẽ (trang) kế tiếp hoặc trước đó."""
    page_step = Signal(int)
    zoom_step = Signal(int)
    resized = Signal()
    WHEEL_COOLDOWN = 0.35  # giây, tránh nhảy nhiều trang khi lăn nhanh hoặc chạm trackpad

    def __init__(self):
        super().__init__()
        self._last_step = 0.0
        self.paging = True        # False ở chế độ cuộn liên tục: lăn chuột chỉ cuộn, không lật trang
        self.wheel_anchor = None  # vị trí chuột khi Ctrl + lăn, để zoom quanh điểm đó
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.resized.emit()

    def wheelEvent(self, e):
        dy = e.angleDelta().y()
        bar = self.verticalScrollBar()
        if dy == 0:
            return super().wheelEvent(e)
        if e.modifiers() & Qt.ControlModifier:
            # Ctrl + lăn chuột: phóng to / thu nhỏ quanh vị trí con trỏ
            self.wheel_anchor = self.viewport().mapFromGlobal(e.globalPosition().toPoint())
            self.zoom_step.emit(1 if dy > 0 else -1)
            self.wheel_anchor = None
            e.accept()
            return
        if not self.paging:
            return super().wheelEvent(e)
        at_top = bar.value() <= bar.minimum()
        at_bottom = bar.value() >= bar.maximum()
        step = 0
        if dy < 0 and at_bottom:
            step = 1
        elif dy > 0 and at_top:
            step = -1
        if step == 0:
            return super().wheelEvent(e)  # còn cuộn được trong trang
        now = time.monotonic()
        if now - self._last_step >= self.WHEEL_COOLDOWN:
            self._last_step = now
            self.page_step.emit(step)
        e.accept()


class ThumbDelegate(QStyledItemDelegate):
    """Vẽ thumbnail ở giữa, tên trang căn giữa ngay bên dưới (khung luôn giữ chỗ cho ảnh
    nên các trang chưa vẽ xong cũng không bị nhảy vị trí)."""

    def initStyleOption(self, opt, index):
        super().initStyleOption(opt, index)
        view = self.parent()
        opt.features |= QStyleOptionViewItem.ViewItemFeature.HasDecoration
        opt.decorationSize = view.iconSize()
        opt.decorationPosition = QStyleOptionViewItem.Position.Top
        opt.decorationAlignment = Qt.AlignHCenter | Qt.AlignVCenter
        opt.displayAlignment = Qt.AlignHCenter | Qt.AlignTop

    def sizeHint(self, opt, index):
        view = self.parent()
        w = max(view.iconSize().width() + 12, view.viewport().width() - 2 * view.spacing())
        return QSize(w, view.iconSize().height() + view.fontMetrics().height() + 14)


class ThumbList(QListWidget):
    """Danh sách thumbnail bên trái. Kéo thả chỉ báo vị trí cho tài liệu (page_dropped),
    còn danh sách luôn được dựng lại từ tài liệu, nên số trang luôn đúng thứ tự."""
    page_dropped = Signal(int, int)  # trang kéo đi, vị trí chèn (trước trang này; = số trang là cuối)

    def __init__(self):
        super().__init__()
        self.setItemDelegate(ThumbDelegate(self))
        self.setUniformItemSizes(True)
        self.setResizeMode(QListWidget.Adjust)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setDragDropOverwriteMode(False)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.doItemsLayout()  # khung rộng ra / hẹp lại: căn giữa lại thumbnail

    def dropEvent(self, e):
        src = self.currentRow()
        pos = e.position().toPoint()
        idx = self.indexAt(pos)
        if idx.isValid():
            r = self.visualRect(idx)
            to = idx.row() + (1 if pos.y() > r.center().y() else 0)
        else:
            to = self.count()
        # Không để Qt tự chuyển / chép mục trong danh sách (dễ làm sai số trang)
        e.setDropAction(Qt.CopyAction)
        e.accept()
        self.setState(QAbstractItemView.NoState)
        self.viewport().update()
        if src >= 0 and to not in (src, src + 1):
            QTimer.singleShot(0, lambda: self.page_dropped.emit(src, to))


class DocumentView(QWidget):
    """Một tab = một file PDF, với trạng thái, hoàn tác và thumbnail riêng."""
    changed_state = Signal()

    def __init__(self, main, doc, path, label=None):
        super().__init__()
        self.main = main          # cửa sổ chính (chứa clipboard dùng chung)
        self.doc = doc
        self.path = path          # None nếu file gốc là Word/Excel (chưa có đường dẫn PDF)
        self.label = label or (os.path.basename(path) if path else "Chưa đặt tên")
        self.temp_dir = None      # thư mục tạm chứa PDF chuyển từ Word/Excel
        self.source_path = path   # file người dùng đã mở (kể cả Word/Excel), để ghi nhớ chỗ đang xem
        self.page_idx = 0
        self.zoom = 100
        self._restore = None       # [trang, zoom, x, y] lần xem trước, chờ khung cuộn sẵn sàng để đặt lại
        self.dirty = False
        self.undo_stack = []
        self.encryption = {}       # tham số mã hóa khi lưu, nếu file mở bằng mật khẩu
        self.owner_only = False    # mở bằng mật khẩu chủ: báo cho người dùng khi lưu lần đầu
        self.sel_pdf = None       # vùng đang chọn, theo tọa độ trang PDF
        self._refreshing = False
        # Render: nguồn cho tiến trình nền, bộ nhớ đệm ảnh trang, trạng thái các yêu cầu
        self.render_src = None     # file PDF mà các tiến trình nền đọc
        self.render_token = None   # đổi mỗi khi nội dung tài liệu thay đổi
        self._render_dir = None    # thư mục tạm chứa bản PDF đã sửa (chưa lưu)
        self._base_cache = OrderedDict()   # (token, trang, tỉ lệ) -> QPixmap
        self._base_busy = False
        self._base_failed = set()
        # Ô ảnh nét: (token, trang, tỉ lệ, cột, hàng) -> QPixmap, vẽ song song ở các tiến trình nền
        self._tiles = OrderedDict()
        self._tile_inflight = set()
        self._tile_failed = set()
        self._detail_timer = QTimer(self)
        self._detail_timer.setSingleShot(True)
        self._detail_timer.setInterval(8)   # gom các sự kiện cuộn liên tiếp, gần như tức thì
        self._detail_timer.timeout.connect(self._pump_tiles)
        self._screen_hooked = False

        self.view = PageView()
        self.view.drag_finished.connect(self.on_drag)
        self.view.selection_changed.connect(self.on_selection_changed)
        self.view.overlay_grab.connect(self.on_overlay_grab)
        self.view.overlay_drag.connect(self.on_overlay_drag)
        self.view.dpr_changed.connect(self._on_dpr_changed)
        self.text_panel = None     # bảng Chèn chữ đang mở (chữ xem trước hiện trên trang)
        self._pv = None            # bộ nhớ đệm ảnh chữ xem trước: (khóa, ảnh, khung so với điểm neo)
        self._drag_anchor0 = None
        self.find_hits = ([], None)  # kết quả Tìm trên trang đang xem: (danh sách, kết quả đang chọn)
        self._side = OrderedDict()   # ảnh các trang phụ: (token, trang, tỉ lệ) -> QPixmap
        self._side_bytes = 0
        self._side_inflight = set()
        self._side_failed = set()
        self.canvas = PagesCanvas(self, self.view)
        self.canvas.mode = main.view_layout
        self.canvas.cover = main.cover_page
        self.canvas.page_clicked.connect(self.make_current)
        self.scroll = PageScroll()
        self.scroll.setWidget(self.canvas)
        self.scroll.setObjectName("pageArea")
        self.scroll.viewport().setObjectName("pageViewport")
        self.canvas.scroll_area = self.scroll
        self.scroll.paging = self.canvas.mode not in CONTINUOUS
        self.scroll.setWidgetResizable(False)
        self.scroll.setAlignment(Qt.AlignCenter)
        self.scroll.page_step.connect(self.on_wheel_step)
        self.scroll.zoom_step.connect(lambda d: self.zoom_step(d, self.scroll.wheel_anchor))
        self.scroll.resized.connect(lambda: self._detail_timer.start())
        # (dùng lambda: nối thẳng valueChanged vào start() sẽ biến giá trị cuộn thành thời gian chờ)
        self.scroll.horizontalScrollBar().valueChanged.connect(lambda *_: self._detail_timer.start())
        self.scroll.verticalScrollBar().valueChanged.connect(lambda *_: self._detail_timer.start())
        self.view.scroll_area = self.scroll
        # Cuộn liên tục: trang ở giữa khung nhìn trở thành trang đang sửa
        self._track_timer = QTimer(self)
        self._track_timer.setSingleShot(True)
        self._track_timer.setInterval(60)
        self._track_timer.timeout.connect(self._track_current)
        self.scroll.verticalScrollBar().valueChanged.connect(lambda *_: self._track_timer.start())
        self.scroll.horizontalScrollBar().valueChanged.connect(lambda *_: self._track_timer.start())

        for bar in (self.scroll.horizontalScrollBar(), self.scroll.verticalScrollBar()):
            bar.valueChanged.connect(lambda *_: main._views_timer.start())

        # Khung xem thứ hai (chia đôi màn hình), ẩn khi chưa chia
        self.split_canvas = PagesCanvas(self)
        self.split_canvas.mode = "continuous"
        self.split_canvas.page_double_clicked.connect(self.go_to)
        self.split_scroll = SplitScroll()
        self.split_scroll.setWidget(self.split_canvas)
        self.split_scroll.setObjectName("pageArea")
        self.split_scroll.viewport().setObjectName("pageViewport")
        self.split_scroll.setAlignment(Qt.AlignCenter)
        self.split_canvas.scroll_area = self.split_scroll
        self.split_scroll.zoom_step.connect(self.split_zoom_step)
        self.split_scroll.setToolTip("Khung xem thứ hai: kéo để di chuyển, Ctrl + lăn chuột để phóng to / thu nhỏ, "
                                     "nhấp đúp một trang để mở trang đó ở khung chính")
        self.split_scroll.hide()
        self.split_zoom = None
        self.view_split = QSplitter(Qt.Vertical)
        self.view_split.addWidget(self.scroll)
        self.view_split.addWidget(self.split_scroll)

        self.thumbs = ThumbList()
        self.thumbs.setIconSize(QSize(110, 150))
        self._thumbs = fast_render.ThumbLoader(self.thumbs, 110, 150, self)
        self.thumbs.verticalScrollBar().valueChanged.connect(self._thumbs_scrolled)
        self.thumbs.setSpacing(6)
        self.thumbs.page_dropped.connect(self.on_thumb_moved)
        self.thumbs.currentRowChanged.connect(self.on_thumb_clicked)

        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(self.thumbs)
        splitter.addWidget(self.view_split)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([180, 900])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(splitter)

        self.refresh_all()

    # ================= trạng thái =================
    def name(self):
        return os.path.basename(self.path) if self.path else self.label

    def tab_title(self):
        return self.name() + (" *" if self.dirty else "")

    def _notify(self):
        self.changed_state.emit()

    def close_doc(self):
        self.close_text_panel()
        self._thumbs.stop()
        self._detail_timer.stop()
        self.render_token = None
        self._base_cache.clear()
        self._tiles.clear()
        self._tile_inflight.clear()
        if self._render_dir:
            shutil.rmtree(self._render_dir, ignore_errors=True)
            self._render_dir = None
        if self.doc:
            self.doc.close()
            self.doc = None
        if self.temp_dir:
            shutil.rmtree(self.temp_dir, ignore_errors=True)
            self.temp_dir = None

    # ================= lưu =================
    def save(self):
        if not self.path:
            return self.save_as()
        return self.write_to(self.path)

    def save_as(self):
        default = self.path or os.path.splitext(self.label)[0] + ".pdf"
        path, _ = QFileDialog.getSaveFileName(self, "Lưu PDF", default, "PDF (*.pdf)")
        if not path:
            return False
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        # Không ghi đè lên file đang mở ở tab khác (hai tab sẽ trỏ cùng một file)
        key = os.path.normcase(os.path.abspath(path))
        for i in range(self.main.tabs.count()):
            w = self.main.tabs.widget(i)
            if (isinstance(w, DocumentView) and w is not self and w.path
                    and os.path.normcase(os.path.abspath(w.path)) == key):
                QMessageBox.warning(
                    self, APP_NAME, f"'{os.path.basename(path)}' đang mở ở một tab khác.\n"
                    "Hãy đóng tab đó hoặc chọn tên file khác.")
                return False
        if not self.write_to(path):
            return False
        self.main.statusBar().showMessage(f"Đã lưu thành {path}", 5000)
        return True

    def write_to(self, path):
        encryption = self.encryption
        if len(encryption.get("user_pw", "")) > pdf_ops.MAX_PASSWORD:
            r = QMessageBox.warning(
                self, APP_NAME, f"Mật khẩu dài hơn {pdf_ops.MAX_PASSWORD} ký tự nên không giữ được.\n"
                "Lưu file KHÔNG có mật khẩu?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                return False
            encryption = {}
        try:
            data = self.doc.tobytes(garbage=3, deflate=True, **encryption)
        except Exception as e:
            QMessageBox.critical(self, APP_NAME, f"Không lưu được:\n{e}")
            return False
        try:
            with open(path, "wb") as f:
                f.write(data)
        except OSError as e:
            QMessageBox.critical(self, APP_NAME, f"Không ghi được file:\n{e}")
            return False
        # Mở lại từ bộ nhớ để không giữ khóa file gốc
        self.doc.close()
        self.doc = fitz.open(stream=data, filetype="pdf")
        if encryption:
            self.doc.authenticate(encryption["user_pw"])
        self.encryption = encryption
        self.path = path
        self.dirty = False
        self.main.remember(path)
        self.refresh_all()
        if self.owner_only and encryption:
            self.owner_only = False
            QMessageBox.information(
                self, APP_NAME, "Bạn đã mở file bằng mật khẩu chủ sở hữu.\n"
                "File vừa lưu dùng mật khẩu này để mở; mật khẩu mở cũ (nếu khác) không còn dùng được.")
        return True

    # ================= hoàn tác =================
    def snapshot(self):
        self.undo_stack.append(self.doc.tobytes())
        if len(self.undo_stack) > UNDO_LIMIT:
            self.undo_stack.pop(0)

    def undo(self):
        if not self.undo_stack:
            self.main.statusBar().showMessage("Không còn thao tác để hoàn tác.")
            return
        data = self.undo_stack.pop()
        self.doc.close()
        self.doc = fitz.open(stream=data, filetype="pdf")
        self.page_idx = min(self.page_idx, self.doc.page_count - 1)
        self.dirty = True
        self.refresh_all()
        self.main.statusBar().showMessage("Đã hoàn tác.")

    def changed(self, defer=False):
        self.dirty = True
        if defer:
            QTimer.singleShot(0, self.refresh_all)
        else:
            self.refresh_all()

    # ================= hiển thị =================
    def refresh_all(self):
        self._new_render_source()
        self.refresh_thumbs()
        self.render_page()
        self._notify()

    def _new_render_source(self):
        """Chuẩn bị file cho các tiến trình nền đọc. File chưa sửa thì đọc thẳng file gốc,
        đã sửa (hoặc có mật khẩu, hoặc chuyển từ Office) thì ghi một bản tạm."""
        if not self.doc:
            return
        old = self.render_src
        token = fast_render.new_token()
        if (not self.dirty and self.path and os.path.isfile(self.path)
                and not self.doc.needs_pass):
            src = self.path
        else:
            try:
                if self._render_dir is None:
                    self._render_dir = tempfile.mkdtemp(prefix="chao_render_")
                src = os.path.join(self._render_dir, f"r{token}.pdf")
                with open(src, "wb") as f:
                    f.write(self.doc.tobytes())
            except Exception:
                src = None  # không ghi được file tạm: vẽ trong tiến trình chính
        self.render_src, self.render_token = src, token
        self._side.clear()
        self._side_bytes = 0
        self._side_inflight.clear()
        self._side_failed.clear()
        self._base_cache.clear()
        self._base_failed.clear()
        self._tiles.clear()
        self._tile_failed.clear()
        if old and old != src and self._render_dir and old.startswith(self._render_dir):
            try:
                os.remove(old)
            except OSError:
                pass

    def refresh_thumbs(self):
        self._thumbs.stop()
        self._refreshing = True
        try:
            self.thumbs.clear()
            if self.doc:
                for i in range(self.doc.page_count):
                    self.thumbs.addItem(QListWidgetItem(f"Trang {i + 1}"))
                self.thumbs.setCurrentRow(min(self.page_idx, self.doc.page_count - 1))
        finally:
            self._refreshing = False
        # Thumbnail được vẽ song song ở các tiến trình nền, ưu tiên quanh trang đang xem
        if self.doc and self.render_src:
            self._thumbs.start(self.render_src, self.render_token, self.doc.page_count, self.page_idx)

    def _thumbs_scrolled(self, *_):
        idx = self.thumbs.indexAt(QPoint(5, 5)).row()
        if idx >= 0:
            self._thumbs.prioritize(idx + 3)

    # ---------- vẽ trang ----------
    def _dpr(self):
        return max(1.0, self.view.devicePixelRatioF())

    def _base_scale(self, idx):
        """Tỉ lệ vẽ ảnh nền của trang idx. exact=True khi ảnh nền đã nét đúng mức zoom."""
        r = self.doc[idx].rect
        s = self.zoom / 100 * self._dpr()
        long_side = max(r.width, r.height, 1)
        if long_side * s <= BASE_CAP:
            return round(s, 4), True
        return round(BASE_CAP / long_side, 4), False

    def _render_job(self, fn_args, callback):
        """Gửi việc vẽ cho tiến trình nền; không có file nguồn thì vẽ ngay tại chỗ."""
        if self.render_src:
            fast_render.pool().submit(fast_render.job_render, fn_args, callback)
            return
        src, token, idx, scale, clip = fn_args
        try:
            pix = self.doc[idx].get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False,
                                           clip=fitz.Rect(clip) if clip else None)
            callback((pix.width, pix.height, pix.stride, pix.samples), None)
        except Exception as e:  # noqa: BLE001
            callback(None, e)

    def render_page(self):
        if not self.doc:
            return
        self.page_idx = min(self.page_idx, self.doc.page_count - 1)
        rect = self.doc[self.page_idx].rect
        z = self.zoom / 100
        self.view.zoom = z
        self.view.setFixedSize(max(1, round(rect.width * z)), max(1, round(rect.height * z)))
        self.canvas.zoom, self.canvas.current = z, self.page_idx
        self.canvas.relayout()
        self.relayout_split()
        key = (self.render_token, self.page_idx)
        keep_tiles = False
        if self.view.shown_key != key:
            same_page = self.view.shown_key is not None and self.view.shown_key[1] == self.page_idx
            cached = [(k[2], pm) for k, pm in self._base_cache.items() if k[:2] == key]
            if cached:
                sc, pm = max(cached, key=lambda c: c[1].width())
                self.view.set_images(pm, sc)
            elif same_page:
                # Vừa sửa tài liệu: giữ ảnh và các ô nét cũ cho tới khi ảnh mới vẽ xong, tránh nháy trang
                keep_tiles = True
                self.view.update()
            else:
                side = [pm for k, pm in self._side.items() if k[:2] == key]
                self.view.set_images(max(side, key=lambda pm: pm.width()) if side
                                     else self._thumbs.images.get(self.page_idx), None)
            self.view.shown_key = key
        else:
            self.view.update()
        if not keep_tiles:
            self._sync_view_tiles()
        self.update_text_preview()
        self._apply_find_hits()
        self._pump_base()
        self._detail_timer.start()

    def _pump_base(self):
        """Vẽ ảnh nền của trang đang xem, rồi vẽ sẵn trang trước / sau để lật trang tức thì."""
        if self._base_busy or not self.doc:
            return
        n = self.doc.page_count
        for idx in (self.page_idx, self.page_idx + 1, self.page_idx - 1):
            if not (0 <= idx < n):
                continue
            scale, _ = self._base_scale(idx)
            key = (self.render_token, idx, scale)
            if key in self._base_failed:
                continue
            if key in self._base_cache:
                self._base_cache.move_to_end(key)
                if idx == self.page_idx and self.view.base_pm is not self._base_cache[key]:
                    self.view.set_images(self._base_cache[key], scale)
                continue
            self._base_busy = True
            self._render_job((self.render_src, self.render_token, idx, scale, None),
                             lambda res, err, k=key: self._got_base(k, res, err))
            return

    def _got_base(self, key, res, err):
        self._base_busy = False
        if key[0] != self.render_token or not self.doc:
            return self._pump_base()
        if err is not None or res is None:
            self._base_failed.add(key)
        else:
            pm = fast_render.to_pixmap(res)
            self._base_cache[key] = pm
            while len(self._base_cache) > 8:
                self._base_cache.popitem(last=False)
            if key[1] == self.page_idx and key[2] == self._base_scale(self.page_idx)[0]:
                self.view.set_images(pm, key[2])
        self._pump_base()

    # ---------- ô ảnh nét (tile) ----------
    def _sync_view_tiles(self):
        """Đưa các ô đã vẽ của trang / mức zoom hiện tại cho khung xem (hiện ngay, không chờ)."""
        if not self.doc:
            return
        scale = round(self.view.full_scale(), 4)
        cur = (self.render_token, self.page_idx, scale)
        self.view.tiles = {k[3:]: pm for k, pm in self._tiles.items() if k[:3] == cur}
        self.view.tile_scale = scale

    def _tiles_wanted(self):
        """Các ô cần vẽ (gần giữa vùng nhìn thấy trước), [] nếu ảnh nền đã nét đúng mức zoom."""
        if not self.doc or self.view.base_exact():
            return []
        vis = QRectF(self.view.visibleRegion().boundingRect())
        if vis.isEmpty():
            return []
        dpr = max(1.0, self.view.devicePixelRatioF())
        scale = round(self.view.full_scale(), 4)
        r = self.doc[self.page_idx].rect
        cols = max(1, int((r.width * scale + TILE - 1) // TILE))
        rows = max(1, int((r.height * scale + TILE - 1) // TILE))
        x0, y0 = int(vis.left() * dpr // TILE), int(vis.top() * dpr // TILE)
        x1, y1 = int(vis.right() * dpr // TILE), int(vis.bottom() * dpr // TILE)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        out = []
        # Vùng nhìn thấy trước, sau đó một vòng ô xung quanh để kéo trang không lộ phần mờ
        for ring, (a0, b0, a1, b1) in enumerate(((x0, y0, x1, y1), (x0 - 1, y0 - 1, x1 + 1, y1 + 1))):
            for ty in range(max(0, b0), min(rows - 1, b1) + 1):
                for tx in range(max(0, a0), min(cols - 1, a1) + 1):
                    out.append((ring, (tx - cx) ** 2 + (ty - cy) ** 2, tx, ty))
        out.sort()
        seen, keys = set(), []
        for _, _, tx, ty in out:
            if (tx, ty) not in seen:
                seen.add((tx, ty))
                keys.append((self.render_token, self.page_idx, scale, tx, ty))
        return keys

    def _pump_tiles(self):
        wanted = self._tiles_wanted()
        if not wanted:
            return
        limit = fast_render.pool().workers
        r = self.doc[self.page_idx].rect
        for key in wanted:
            if len(self._tile_inflight) >= limit:
                break
            if key in self._tiles:
                self._tiles.move_to_end(key)
                continue
            if key in self._tile_inflight or key in self._tile_failed:
                continue
            _, idx, scale, tx, ty = key
            clip = (tx * TILE / scale, ty * TILE / scale,
                    min((tx + 1) * TILE / scale, r.width), min((ty + 1) * TILE / scale, r.height))
            self._tile_inflight.add(key)
            self._render_job((self.render_src, self.render_token, idx, scale, clip),
                             lambda res, err, k=key: self._got_tile(k, res, err))

    def _got_tile(self, key, res, err):
        self._tile_inflight.discard(key)
        if key[0] != self.render_token or not self.doc:
            return
        if err is not None or res is None:
            self._tile_failed.add(key)  # vẽ lỗi: giữ ảnh nền, không thử lại liên tục
        else:
            pm = fast_render.to_pixmap(res)
            self._tiles[key] = pm
            while len(self._tiles) > TILE_CACHE:
                self._tiles.popitem(last=False)
            if key[1] == self.page_idx and key[2] == round(self.view.full_scale(), 4):
                self.view.tiles[key[3:]] = pm
                self.view.tile_scale = key[2]
                dpr = max(1.0, self.view.devicePixelRatioF())
                self.view.update(QRectF(key[3] * TILE / dpr, key[4] * TILE / dpr,
                                        pm.width() / dpr + 1, pm.height() / dpr + 1).toAlignedRect())
        self._pump_tiles()

    def _on_dpr_changed(self):
        """Chuyển cửa sổ sang màn hình khác (4K, tỉ lệ 150%...): vẽ lại theo độ phân giải mới."""
        if self.doc:
            self.view.shown_key = None
            self.render_page()

    def go_to(self, idx, bottom=False):
        if not self.doc or not (0 <= idx < self.doc.page_count):
            return
        self._restore = None
        self.page_idx = idx
        self.sel_pdf = None
        self.view.clear_selection()
        self.render_page()
        self._thumbs.prioritize(idx)
        self._refreshing = True
        self.thumbs.setCurrentRow(idx)
        self._refreshing = False
        # Đặt thanh cuộn sau khi giao diện đã cập nhật kích thước trang
        if self.canvas.mode in CONTINUOUS:
            QTimer.singleShot(0, lambda i=idx: self._scroll_to_page(i))
        else:
            QTimer.singleShot(0, lambda: self._set_scroll_bottom() if bottom else
                              self.scroll.verticalScrollBar().setValue(0))
        self._notify()

    def _scroll_to_page(self, idx):
        r = self.canvas.rects.get(idx)
        if r is None:
            return
        self._tracking_off = True
        self.scroll.verticalScrollBar().setValue(r.top() - PagesCanvas.MARGIN)
        vp = self.scroll.viewport().width()
        if r.width() > vp or r.left() < self.scroll.horizontalScrollBar().value():
            self.scroll.horizontalScrollBar().setValue(r.left() - PagesCanvas.MARGIN)
        self._tracking_off = False

    def make_current(self, idx):
        """Đổi trang đang sửa mà không cuộn khung xem (nhấp vào trang khác, hoặc cuộn liên tục)."""
        if not self.doc or idx == self.page_idx or not (0 <= idx < self.doc.page_count):
            return
        self.page_idx = idx
        self.sel_pdf = None
        self.view.clear_selection()
        h, v = self.scroll.horizontalScrollBar().value(), self.scroll.verticalScrollBar().value()
        self.render_page()
        self.scroll.horizontalScrollBar().setValue(h)
        self.scroll.verticalScrollBar().setValue(v)
        self._thumbs.prioritize(idx)
        self._refreshing = True
        self.thumbs.setCurrentRow(idx)
        self._refreshing = False
        self._notify()

    def _track_current(self):
        if (getattr(self, "_tracking_off", False) or self.canvas.mode not in CONTINUOUS or not self.doc
                or self.view._op is not None or self.view.sel is not None or self.text_panel is not None
                or self._restore is not None):
            return
        vp = self.scroll.viewport()
        c = self.canvas.mapFrom(vp, QPoint(vp.width() // 2, vp.height() // 3))
        i = self.canvas.page_at(c, nearest=True)
        rows = self.canvas.row_of
        if i is not None and rows.get(i) == rows.get(self.page_idx):
            return   # trang đang sửa vẫn ở hàng đang xem (hai trang): giữ nguyên
        if i is not None and i != self.page_idx:
            self.make_current(i)

    # ================= bố cục trang / chia đôi màn hình =================
    def set_layout(self, mode, cover):
        if not self.doc:
            return
        self.canvas.mode, self.canvas.cover = mode, cover
        self.scroll.paging = mode not in CONTINUOUS
        self.render_page()
        if mode in CONTINUOUS:
            QTimer.singleShot(0, lambda: self._scroll_to_page(self.page_idx))

    def set_split(self, orient):
        """orient: None (bỏ chia), Qt.Vertical (trên / dưới) hoặc Qt.Horizontal (trái / phải)."""
        if orient is None:
            self.split_scroll.hide()
            return
        self.view_split.setOrientation(orient)
        if self.split_zoom is None:
            self.split_zoom = self.zoom
        self.split_scroll.show()
        total = self.view_split.height() if orient == Qt.Vertical else self.view_split.width()
        self.view_split.setSizes([total // 2, total - total // 2])
        self.relayout_split()
        QTimer.singleShot(0, lambda: self._split_scroll_to(self.page_idx))

    def split_on(self):
        return not self.split_scroll.isHidden()

    def split_orientation(self):
        return self.view_split.orientation() if self.split_on() else None

    def relayout_split(self):
        if not self.split_on() or not self.doc:
            return
        c = self.split_canvas
        c.mode = "cont_facing" if self.canvas.mode in FACING else "continuous"
        c.cover = self.canvas.cover
        c.zoom = (self.split_zoom or self.zoom) / 100
        c.relayout()

    def _split_scroll_to(self, idx):
        r = self.split_canvas.rects.get(idx)
        if r is not None:
            self.split_scroll.verticalScrollBar().setValue(r.top() - PagesCanvas.MARGIN)

    def split_zoom_step(self, d):
        cur = self.split_zoom or self.zoom
        new = clamp_zoom(cur + d * ZOOM_STEP)
        if new == cur:
            return
        bar = self.split_scroll.verticalScrollBar()
        frac = bar.value() / max(1, self.split_canvas.height())
        self.split_zoom = new
        self.relayout_split()
        bar.setValue(round(frac * self.split_canvas.height()))
        self.main.statusBar().showMessage(f"Khung xem thứ hai: {new}%", 2000)

    # ---------- ảnh các trang phụ (không phải trang đang sửa) ----------
    def side_image(self, idx, canvas):
        """Ảnh trang idx cho vùng vẽ canvas. Chưa có thì gửi vẽ ở tiến trình nền, tạm dùng ảnh mờ hơn."""
        if not self.doc or not (0 <= idx < self.doc.page_count):
            return None
        r = self.doc[idx].rect
        dpr = max(1.0, canvas.devicePixelRatioF())
        scale = round(min(canvas.zoom * dpr, SIDE_CAP / max(r.width, r.height, 1)), 4)
        key = (self.render_token, idx, scale)
        if key in self._side:
            self._side.move_to_end(key)
            return self._side[key]
        if key not in self._side_inflight and key not in self._side_failed:
            self._side_inflight.add(key)
            self._render_job((self.render_src, self.render_token, idx, scale, None),
                             lambda res, err, k=key: self._got_side(k, res, err))
        alt = [pm for k, pm in self._side.items() if k[:2] == key[:2]]
        alt += [pm for k, pm in self._base_cache.items() if k[:2] == key[:2]]
        if alt:
            return max(alt, key=lambda pm: pm.width())
        return self._thumbs.images.get(idx)

    def _got_side(self, key, res, err):
        self._side_inflight.discard(key)
        if key[0] != self.render_token or not self.doc:
            return
        if err is not None or res is None:
            self._side_failed.add(key)
            return
        pm = fast_render.to_pixmap(res)
        self._side[key] = pm
        self._side_bytes += pm.width() * pm.height() * 4
        while self._side_bytes > SIDE_CACHE_BYTES and len(self._side) > 1:
            _, old = self._side.popitem(last=False)
            self._side_bytes -= old.width() * old.height() * 4
        for c in (self.canvas, self.split_canvas):
            r = c.rects.get(key[1])
            if r is not None and c.isVisible():
                c.update(r)

    def _set_scroll_bottom(self):
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def on_wheel_step(self, d):
        """Lăn chuột ra khỏi đầu/cuối trang: chuyển trang. Lùi trang thì xem từ đáy trang trước."""
        if not self.doc:
            return
        if self.canvas.mode == "facing":   # hai trang: lật cả cặp trang
            all_rows = self.facing_rows()
            k = next((n for n, r in enumerate(all_rows) if self.page_idx in r), 0) + d
            if 0 <= k < len(all_rows):
                self.go_to(all_rows[k][0], bottom=(d < 0))
            return
        self.go_to(self.page_idx + d, bottom=(d < 0))

    def facing_rows(self):
        """Các cặp trang (có tính trang bìa riêng) của chế độ hai trang."""
        n = self.doc.page_count
        start = 1 if self.canvas.cover else 0
        return ([[0]] if self.canvas.cover and n else []) + \
            [list(range(i, min(i + 2, n))) for i in range(start, n, 2)]

    def on_thumb_clicked(self, row):
        if not self._refreshing and row >= 0:
            self.go_to(row)

    def set_zoom(self, z, anchor=None):
        """Đổi mức zoom, giữ nguyên điểm đang nhìn (giữa khung, hoặc vị trí chuột khi Ctrl + lăn)."""
        z = clamp_zoom(z)
        if z == self.zoom:
            return
        self._restore = None
        vp = self.scroll.viewport()
        if anchor is None:
            anchor = QPoint(vp.width() // 2, vp.height() // 2)
        old = self.zoom / 100
        pos = self.view.mapTo(vp, QPoint(0, 0))
        px, py = (anchor.x() - pos.x()) / old, (anchor.y() - pos.y()) / old  # điểm PDF dưới con trỏ
        self._tracking_off = True
        self.zoom = z
        self.render_page()
        new = z / 100
        h, v = self.scroll.horizontalScrollBar(), self.scroll.verticalScrollBar()

        def restore():
            off = self.view.pos()   # vị trí trang đang sửa trong vùng vẽ
            h.setValue(round(off.x() + px * new - anchor.x()))
            v.setValue(round(off.y() + py * new - anchor.y()))
            self._tracking_off = False
        restore()
        QTimer.singleShot(0, restore)  # lặp lại sau khi khung cuộn cập nhật kích thước
        sel = self.view.sel
        if sel is not None:  # vùng chọn giữ đúng vị trí trên trang khi đổi zoom
            k = new / old
            self.view.sel = QRect(round(sel.x() * k), round(sel.y() * k),
                                  round(sel.width() * k), round(sel.height() * k))
            if self.main.mode == "tsel":
                self.update_text_highlights()
            self.view.update()
        self._notify()

    def showEvent(self, e):
        super().showEvent(e)
        if not self._screen_hooked and self.window().windowHandle() is not None:
            self._screen_hooked = True
            self.window().windowHandle().screenChanged.connect(
                lambda *_: QTimer.singleShot(50, self._on_dpr_changed))
        self._detail_timer.start()  # quay lại tab này: vẽ lại vùng nét nếu cần
        if self._restore is not None:
            QTimer.singleShot(0, self._apply_restore)

    # ---------- nhớ chỗ đang xem ----------
    def view_state(self):
        """[trang, zoom, x, y]: x, y là góc trên trái của khung nhìn so với góc trang, theo điểm PDF."""
        if self._restore is not None:
            return self._restore       # tab chưa hiện lần nào: giữ nguyên chỗ đã nhớ
        off, z = self.view.pos(), self.zoom / 100
        return [self.page_idx, self.zoom,
                round((self.scroll.horizontalScrollBar().value() - off.x()) / z, 1),
                round((self.scroll.verticalScrollBar().value() - off.y()) / z, 1)]

    def restore_state(self, state):
        """Mở lại đúng trang, mức zoom và vị trí cuộn đã nhớ."""
        page, zoom, x, y = state
        self.zoom = clamp_zoom(zoom)
        if page >= self.doc.page_count:     # file đã bị bớt trang: về đầu trang cuối
            self.go_to(self.doc.page_count - 1)
            return
        self.go_to(page)
        self._restore = [page, self.zoom, x, y]
        QTimer.singleShot(0, self._apply_restore)     # sau khi go_to đặt thanh cuộn về đầu trang

    def _apply_restore(self):
        if self._restore is None or not self.doc or not self.isVisible():
            return      # tab đang ẩn thì khung cuộn chưa có kích thước đúng: chờ showEvent
        _, _, x, y = self._restore
        self._restore = None
        off, z = self.view.pos(), self.zoom / 100
        self.scroll.horizontalScrollBar().setValue(round(off.x() + x * z))
        self.scroll.verticalScrollBar().setValue(round(off.y() + y * z))
        self._track_timer.stop()    # cửa sổ khác cỡ lần trước: vẫn giữ đúng trang đã nhớ

    def zoom_step(self, d, anchor=None):
        self.set_zoom(clamp_zoom(self.zoom + d * ZOOM_STEP), anchor)

    # ================= thao tác trang =================
    def delete_page(self):
        """Mở hộp thoại chọn một hoặc nhiều trang bất kỳ để xóa (một bước hoàn tác)."""
        if self.doc.page_count <= 1:
            QMessageBox.warning(self, APP_NAME, "Không thể xóa trang cuối cùng của tài liệu.")
            return
        icons = {i: self.thumbs.item(i).icon() for i in range(self.thumbs.count())}
        dlg = DeletePagesDialog(self, self.doc, self.page_idx,
                                (self.render_src, self.render_token) if self.render_src else None, icons)
        if not dlg.exec():  # người dùng bấm Hủy
            return
        pages = dlg.selected_pages()
        if not pages or len(pages) >= self.doc.page_count:
            return
        self.snapshot()
        self.doc.delete_pages(pages)
        # Đứng ở trang ngay sau trang bị xóa đầu tiên
        self.page_idx = min(pages[0], self.doc.page_count - 1)
        self.changed()
        self.main.statusBar().showMessage(
            f"Đã xóa {len(pages)} trang ({format_pages(pages)}). Ctrl+Z để hoàn tác.")

    def extract_pages(self):
        """Sao chép / cắt các trang bất kỳ ra một file PDF mới."""
        icons = {i: self.thumbs.item(i).icon() for i in range(self.thumbs.count())}
        dlg = ExtractPagesDialog(self, self.doc, self.page_idx,
                                 (self.render_src, self.render_token) if self.render_src else None, icons)
        if not dlg.exec():
            return
        pages = dlg.selected_pages()
        cut = dlg.is_cut()
        if not pages or (cut and len(pages) >= self.doc.page_count):
            return
        base = os.path.splitext(self.name())[0]
        rng = format_pages(pages).replace(", ", "_")
        folder = os.path.dirname(self.path) if self.path else ""
        default = os.path.join(folder, f"{base}_trang {rng}.pdf")
        path, _ = QFileDialog.getSaveFileName(self, "Lưu các trang thành file mới", default, "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        norm = os.path.normcase(os.path.abspath(path))
        tabs = self.main.tabs
        views = [tabs.widget(i) for i in range(tabs.count())]
        if any(isinstance(v, DocumentView) and v.path and
               os.path.normcase(os.path.abspath(v.path)) == norm for v in views):
            QMessageBox.warning(self, APP_NAME, "File này đang mở trong ứng dụng. Hãy chọn tên file khác.")
            return
        encryption = self.encryption if len(self.encryption.get("user_pw", "")) <= pdf_ops.MAX_PASSWORD else {}
        try:
            with fitz.open(stream=self.doc.tobytes(), filetype="pdf") as part:
                part.select(pages)  # chỉ giữ các trang đã chọn, theo thứ tự trong file
                data = part.tobytes(garbage=3, deflate=True, **encryption)
            with open(path, "wb") as f:
                f.write(data)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, APP_NAME, f"Không lưu được file mới:\n{e}")
            return
        msg = f"Đã lưu {len(pages)} trang ({format_pages(pages)}) thành {os.path.basename(path)}."
        if cut:
            self.snapshot()
            self.doc.delete_pages(pages)
            self.page_idx = min(pages[0], self.doc.page_count - 1)
            self.changed()
            msg += " Đã cắt các trang này khỏi file đang mở (chưa lưu, Ctrl+Z để hoàn tác)."
        self.main.statusBar().showMessage(msg)
        if dlg.cb_open.isChecked():
            self.main.open_path(path)

    def replace_doc(self, data, page=0):
        """Thay toàn bộ nội dung bằng PDF mới (ví dụ sau khi nối file). Một bước hoàn tác."""
        self.snapshot()
        self.doc.close()
        self.doc = fitz.open(stream=data, filetype="pdf")
        self.page_idx = max(0, min(page, self.doc.page_count - 1))
        self.changed()
        self.go_to(self.page_idx)

    def split_pdf(self):
        """Tách file đang mở thành nhiều file nhỏ (file đang mở giữ nguyên)."""
        if self.doc.page_count < 2:
            QMessageBox.information(self, APP_NAME, "File chỉ có 1 trang, không tách được.")
            return
        base = os.path.splitext(self.name())[0]
        src_folder = os.path.dirname(self.path) if self.path else os.path.expanduser("~")
        dlg = SplitPdfDialog(self, self.doc.page_count, base, os.path.join(src_folder, f"{base} - tách"))
        if not dlg.exec():
            return
        ranges = dlg.ranges()
        folder = dlg.folder.text().strip()
        encryption = self.encryption if len(self.encryption.get("user_pw", "")) <= pdf_ops.MAX_PASSWORD else {}
        QApplication.setOverrideCursor(Qt.WaitCursor)
        made = []
        try:
            os.makedirs(folder, exist_ok=True)
            src = fitz.open(stream=self.doc.tobytes(), filetype="pdf")
            try:
                for k, (a, b) in enumerate(ranges):
                    self.main.statusBar().showMessage(f"Đang tách file {k + 1}/{len(ranges)}…")
                    QApplication.processEvents()
                    part = fitz.open()
                    part.insert_pdf(src, from_page=a, to_page=b)
                    data = part.tobytes(garbage=3, deflate=True, **encryption)
                    part.close()
                    path = unique_path(folder, dlg.file_name(k, a, b, len(ranges)))
                    with open(path, "wb") as f:
                        f.write(data)
                    made.append(path)
            finally:
                src.close()
        except Exception as e:  # noqa: BLE001
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, APP_NAME, f"Tách được {len(made)} file thì gặp lỗi:\n{e}")
            return
        QApplication.restoreOverrideCursor()
        self.main.statusBar().showMessage(f"Đã tách thành {len(made)} file trong thư mục {folder}")
        if dlg.cb_open.isChecked() and os.name == "nt":
            os.startfile(folder)

    def insert_pdf(self):
        path, _ = QFileDialog.getOpenFileName(self, "Chọn PDF để chèn", "", "PDF (*.pdf)")
        if not path:
            return
        try:
            probe = fitz.open(path)
        except Exception as e:
            QMessageBox.critical(self, APP_NAME, f"Không mở được file:\n{e}")
            return
        locked = probe.needs_pass
        probe.close()
        if locked:
            QMessageBox.warning(self, APP_NAME, "PDF này có mật khẩu nên không chèn được.")
            return

        dlg = InsertPdfDialog(self, path, self.doc.page_count, self.page_idx + 1)
        if not dlg.exec():  # người dùng bấm Hủy
            return
        self.apply_insert(path, dlg.batches())

    def apply_insert(self, path, batches):
        """Chèn nhiều đợt cùng lúc, tính là một bước hoàn tác.
        Vị trí của mỗi đợt tính theo số trang của file trước khi chèn."""
        self.snapshot()
        # Chèn từ vị trí cuối ngược lên đầu để các vị trí phía trước không bị lệch
        order = sorted(range(len(batches)), key=lambda k: (batches[k][0], k), reverse=True)
        for k in order:
            at, pages = batches[k]
            with fitz.open(path) as src:
                src.select(pages)  # chỉ giữ các trang đã tích, theo đúng thứ tự trong file
                self.doc.insert_pdf(src, start_at=at)
        self.page_idx = min(at for at, _ in batches)
        self.changed()
        total = sum(len(pages) for _, pages in batches)
        self.main.statusBar().showMessage(f"Đã chèn {total} trang ({len(batches)} đợt). Ctrl+Z để hoàn tác.")

    def rotate_page(self):
        self.snapshot()
        p = self.doc[self.page_idx]
        p.set_rotation((p.rotation + 90) % 360)
        self.changed()

    def move_page(self, delta):
        new = self.page_idx + delta
        if not (0 <= new < self.doc.page_count):
            return
        self.snapshot()
        # move_page(pno, to): đưa trang pno lên trước trang 'to' (to=-1 là cuối cùng)
        to = new if delta < 0 else new + 1
        self.doc.move_page(self.page_idx, -1 if to >= self.doc.page_count else to)
        self.page_idx = new
        self.changed()

    def reorder_pages(self):
        """Mở bảng Sắp xếp trang: kéo thả đổi thứ tự nhiều trang, áp dụng một bước hoàn tác."""
        icons = {i: self.thumbs.item(i).icon() for i in range(self.thumbs.count())}
        dlg = ReorderPagesDialog(self, self.doc, self.page_idx,
                                 (self.render_src, self.render_token) if self.render_src else None, icons)
        if not dlg.exec():
            return
        order = dlg.new_order()
        if order == list(range(self.doc.page_count)):
            return
        self.snapshot()
        self.doc.select(order)
        moved = sum(1 for r, p in enumerate(order) if r != p)
        self.page_idx = order.index(self.page_idx) if self.page_idx in order else 0
        self.changed()
        self.main.statusBar().showMessage(f"Đã sắp xếp lại {moved} trang. Ctrl+Z để hoàn tác.")

    def on_thumb_moved(self, src, row):
        """Người dùng kéo thả thumbnail để đổi thứ tự trang (đưa trang src lên trước trang row)."""
        if not self.doc or not (0 <= src < self.doc.page_count) or row in (src, src + 1):
            return
        self.snapshot()
        to = -1 if row >= self.doc.page_count else row
        self.doc.move_page(src, to)
        self.page_idx = row - 1 if row > src else row
        self.changed()
        self.main.statusBar().showMessage(
            f"Đã chuyển trang {src + 1} tới vị trí {self.page_idx + 1}. Ctrl+Z để hoàn tác.")

    # ================= chọn vùng / sao chép / cắt / dán =================
    def on_drag(self, a, b):
        """Xử lý kéo hoặc nhấp chuột trên trang theo chế độ đang chọn. a, b là tọa độ trên màn hình."""
        mode = self.main.mode
        if not mode or not self.doc:
            return
        z = self.zoom / 100
        p1 = fitz.Point(a.x() / z, a.y() / z)   # đổi sang điểm PDF
        p2 = fitz.Point(b.x() / z, b.y() / z)
        rect = fitz.Rect(min(p1.x, p2.x), min(p1.y, p2.y), max(p1.x, p2.x), max(p1.y, p2.y))
        big = rect.width > 2 and rect.height > 2
        length = ((p2.x - p1.x) ** 2 + (p2.y - p1.y) ** 2) ** 0.5

        if mode == "copy":
            if big:
                self.sel_pdf = rect
                self.main.statusBar().showMessage(
                    "Đã chọn vùng. Ctrl+C để sao chép, Ctrl+X để cắt, rồi mở trang hoặc file khác và Ctrl+V để dán.")
        elif mode == "erase":
            if big:
                self.run_on_pages(lambda pg: _erase_on(pg, rect))
        elif mode == "text":
            if abs(a.x() - b.x()) + abs(a.y() - b.y()) < 4:  # nhấp một lần
                if self.text_panel is not None:
                    self.place_text_at(p1)   # đang mở bảng chèn chữ: dời chữ tới chỗ vừa nhấp
                else:
                    self.open_text_panel(p1)
        elif mode == "line":
            if length > 3:
                self.run_on_pages(lambda pg: pg.draw_line(p1, p2, color=(0, 0, 0), width=1))
        elif mode == "comment":
            if big:
                text, ok = QInputDialog.getMultiLineText(self, "Ghi chú", "Nội dung ghi chú:")
                if ok and text.strip():
                    self.run_on_pages(lambda pg: _comment_on(pg, rect, text))
        elif mode in markup.MARKUP_MODES:
            if big:
                self.add_markup(mode, rect)
        elif mode in markup.SHAPE_MODES:
            if (length > 4) if mode == "arrow" else (rect.width > 3 and rect.height > 3):
                self.snapshot()
                markup.shape_on(self.doc[self.page_idx], mode, p1, p2, self.main.tool_color(mode))
                self.changed()
                self.main.statusBar().showMessage("Đã vẽ. Ctrl+Z để hoàn tác. Esc để tắt công cụ.")
        elif mode in markup.PLACE_MODES:
            self.place_item(rect if rect.width > 8 and rect.height > 8 else None, p1)

    # ================= đánh dấu chữ / đặt con dấu, ảnh, chữ ký =================
    def add_markup(self, kind, rect):
        page = self.doc[self.page_idx]
        quads = markup.text_quads(page, rect)
        if not quads:
            self.main.statusBar().showMessage(
                "Vùng vừa quét không có chữ (trang scan là ảnh nên không tô được). Kéo lại qua chữ.")
            return
        self.snapshot()
        markup.markup_on(self.doc[self.page_idx], quads, kind, self.main.tool_color(kind))
        self.changed()
        self.main.statusBar().showMessage(f"Đã đánh dấu {len(quads)} dòng. Ctrl+Z để hoàn tác.")

    def place_item(self, rect, pt):
        """Đặt con dấu / ảnh / chữ ký đang chọn: vào khung vừa kéo, hoặc cỡ mặc định quanh điểm nhấp."""
        item = self.main.place_item
        if item is None:
            return
        if rect is None:
            w, h = item["w"], item["h"]
            rect = fitz.Rect(pt.x - w / 2, pt.y - h / 2, pt.x + w / 2, pt.y + h / 2)
        self.snapshot()
        try:
            markup.place_on(self.doc[self.page_idx], rect, item)
        except Exception as e:  # noqa: BLE001
            self.undo_stack.pop()
            QMessageBox.critical(self, APP_NAME, f"Không chèn được:\n{e}")
            return
        self.changed()
        self.main.statusBar().showMessage(
            "Đã chèn. Nhấp tiếp để chèn thêm, Ctrl+Z để hoàn tác, Esc để tắt công cụ.")

    def text_source_at(self, pt):
        """Chữ dùng làm mẫu cho vị trí pt: chữ vừa xóa nếu pt nằm ở chỗ đó, nếu không thì chữ gần nhất.
        Trả về (thông tin, có phải chữ vừa xóa không)."""
        ld = self.main.last_deleted
        if ld and ld.get("view") is self:
            m = max(ld["size"], 6)
            r = ld["rect"]
            if fitz.Rect(r.x0 - m, r.y0 - m, r.x1 + m, r.y1 + m).contains(pt):
                return ld, True
        return nearest_text_info(self.doc[self.page_idx], pt), False

    def open_text_panel(self, pt, force_source=None):
        """Mở bảng Chèn chữ, chữ xem trước đặt tại pt (góc trên bên trái), hoặc bám chỗ chữ vừa xóa."""
        self.close_text_panel()
        if force_source is not None:
            info, snapped = force_source, True
        else:
            info, snapped = self.text_source_at(pt)
        last = self.main.last_text_style or {}
        fonts = available_fonts()
        st = {"text": "", "font_index": last.get("font_index", 0), "size": last.get("size", 12),
              "scale": last.get("scale", 100), "align": 0.5 if snapped else last.get("align", 0),
              "color": last.get("color", (0, 0, 0)), "anchor": fitz.Point(pt)}
        st["font"] = fonts[min(st["font_index"], len(fonts) - 1)][1]
        st["anchor"] = fitz.Point(pt.x, pt.y + get_font(st["font"]).ascender * st["size"])
        panel = InsertTextPanel(self, st)
        self.text_panel = panel
        if info is not None:
            panel.apply_source(info, snapped)
            if not snapped:  # lấy cỡ theo chữ gần nhất nhưng giữ vị trí vừa nhấp
                panel.set_anchor(fitz.Point(pt.x, pt.y + get_font(panel.style()["font"]).ascender
                                            * panel.size.value()))
        g = self.main.geometry()
        panel.adjustSize()
        panel.move(g.right() - panel.width() - 40, g.top() + 120)
        panel.show()
        panel.raise_()
        panel.activateWindow()
        self.update_text_preview()
        self.main.statusBar().showMessage(
            "Chèn chữ: nhập nội dung, chỉnh font/chiều cao/độ rộng. Kéo chữ trên trang để dịch vị trí, "
            "rồi bấm Áp dụng. Esc để hủy.")

    def place_text_at(self, pt):
        p = self.text_panel
        info, snapped = self.text_source_at(pt)
        if snapped:
            p.snap_rect = fitz.Rect(info["rect"])
            a = p.style()["align"]
            p.set_anchor(fitz.Point(info["rect"].x0 + info["rect"].width * a, info["origin"].y), keep_snap=True)
        else:
            st = p.style()
            _, rel = text_layout(dict(st, anchor=fitz.Point(0, 0)))
            p.set_anchor(fitz.Point(pt.x - rel.x0, pt.y - rel.y0))

    def close_text_panel(self):
        if self.text_panel is not None:
            self.text_panel.reject()
        self.text_panel = None
        self.update_text_preview()

    def update_text_preview(self):
        """Vẽ lại chữ xem trước trên trang theo nội dung trong bảng Chèn chữ."""
        p = self.text_panel
        if p is None or not self.doc:
            if self.view.overlay is not None:
                self.view.overlay = None
                self.view.update()
            return
        p.scope.set_counts(self.doc.page_count, self.page_idx)
        st = p.style()
        z = self.zoom / 100
        dpr = self._dpr()
        key = (st["text"], st["font"], st["size"], st["scale"], st["align"], st["color"], z, dpr)
        if self._pv is None or self._pv[0] != key:
            try:
                pm, rel = render_text_preview(st, z * dpr)
                pm.setDevicePixelRatio(dpr)
            except Exception as ex:  # font lỗi...: vẫn hiện khung vị trí
                self.main.statusBar().showMessage(f"Không xem trước được chữ: {ex}")
                _, rel = text_layout(dict(st, anchor=fitz.Point(0, 0)))
                pm = None
            self._pv = (key, pm, rel)
        _, pm, rel = self._pv
        a = st["anchor"]
        self.view.overlay = (pm, QRectF((a.x + rel.x0) * z, (a.y + rel.y0) * z, rel.width * z, rel.height * z))
        self.view.update()

    def on_overlay_grab(self):
        if self.text_panel is not None:
            self._drag_anchor0 = fitz.Point(self.text_panel.anchor)

    def on_overlay_drag(self, d):
        if self.text_panel is None or self._drag_anchor0 is None:
            return
        z = self.zoom / 100
        a0 = self._drag_anchor0
        self.text_panel.set_anchor(fitz.Point(a0.x + d.x() / z, a0.y + d.y() / z))

    # ================= tô sáng kết quả tìm =================
    def show_find_hits(self, hits, focus):
        """Tô vàng các kết quả tìm trên trang, viền cam kết quả đang chọn, và cuộn tới đó."""
        self.find_hits = (hits, focus)
        if focus is not None and focus["page"] != self.page_idx:
            self.go_to(focus["page"])
        self._apply_find_hits()
        if focus is not None and self.view.focus_hl is not None:
            r = self.view.focus_hl
            o = self.view.pos()
            QTimer.singleShot(0, lambda: self.scroll.ensureVisible(o.x() + r.center().x(), o.y() + r.center().y(),
                                                                    max(150, r.width()), 150))

    def _apply_find_hits(self):
        hits, focus = self.find_hits
        if not hits and focus is None:
            if self.view.focus_hl is not None:
                self.view.focus_hl = None
                self.view.highlights = []
                self.view.update()
            return
        if not self.doc:
            return
        page = self.doc[self.page_idx]
        z = self.zoom / 100

        def q(m):
            r = m["rect"] * page.rotation_matrix
            return QRect(int(r.x0 * z), int(r.y0 * z), int(r.width * z) + 1, int(r.height * z) + 1)
        self.view.highlights = [q(m) for m in hits if m["page"] == self.page_idx]
        self.view.focus_hl = q(focus) if focus is not None and focus["page"] == self.page_idx else None
        self.view.update()

    def apply_text(self, st, pages):
        self.snapshot()
        for i in pages:
            _styled_text_on(self.doc[i], st)
        self.changed()
        self.main.statusBar().showMessage(f"Đã chèn chữ vào {len(pages)} trang. Ctrl+Z để hoàn tác.")

    def run_on_pages(self, fn, offer_insert=False):
        """Hỏi phạm vi trang rồi áp dụng fn cho từng trang. Toàn bộ là một thao tác hoàn tác.
        Trả về True nếu đã áp dụng."""
        pages = self.main.ask_pages(self.doc.page_count, self.page_idx, offer_insert)
        if not pages:
            return False
        self.snapshot()
        for p in pages:
            fn(self.doc[p])
        self.changed()
        self.main.statusBar().showMessage(f"Đã áp dụng cho {len(pages)} trang. Ctrl+Z để hoàn tác.")
        return True

    def visible_rect(self):
        """Phần trang đang nhìn thấy trong khung xem, theo tọa độ trang PDF."""
        z = self.zoom / 100
        r = self.view.visibleRegion().boundingRect()
        page = self.doc[self.page_idx].rect
        if r.isEmpty():
            return page
        return fitz.Rect(r.x() / z, r.y() / z, (r.x() + r.width()) / z, (r.y() + r.height()) / z) & page

    def sel_rect(self):
        """Vùng đang chọn, đổi sang tọa độ trang PDF. None nếu chưa chọn."""
        r = self.view.selection()
        if r is None or not self.doc:
            return None
        z = self.zoom / 100
        rect = fitz.Rect(r.left() / z, r.top() / z, r.right() / z, r.bottom() / z)
        return rect & self.doc[self.page_idx].rect

    def on_selection_changed(self):
        rect = self.sel_rect()
        if self.main.mode == "tsel":
            self.update_text_highlights()
            if rect is not None and not rect.is_empty:
                info = text_info_in(self.doc[self.page_idx], rect)
                if info:
                    self.main.statusBar().showMessage(
                        f"Đã chọn chữ: “{info['text'][:60]}” (cao {info['size']:g} pt). "
                        "Nhấn Delete để xóa, rồi chọn trang áp dụng. Esc để bỏ chọn.")
                else:
                    self.main.statusBar().showMessage("Vùng chọn không có chữ. Kéo lại qua chữ cần xóa.")
                return
        if rect is not None and not rect.is_empty:
            self.main.statusBar().showMessage(
                "Đã chọn vùng. Kéo cạnh/góc để chỉnh, kéo bên trong để di chuyển. "
                "Ctrl+C sao chép, Ctrl+X cắt, Delete xóa, Ctrl+V dán.")

    def update_text_highlights(self):
        """Tô sáng các từ nằm trong vùng chọn (chế độ Chọn chữ)."""
        rect = self.sel_rect()
        z = self.zoom / 100
        hl = []
        if rect is not None and not rect.is_empty:
            page = self.doc[self.page_idx]
            ru = rect * page.derotation_matrix
            for w in page.get_text("words"):
                wr = fitz.Rect(w[0], w[1], w[2], w[3])
                if wr.intersects(ru):
                    wr = wr * page.rotation_matrix
                    hl.append(QRect(int(wr.x0 * z), int(wr.y0 * z),
                                    int(wr.width * z) + 1, int(wr.height * z) + 1))
        self.view.highlights = hl
        self.view.update()

    def erase_selection(self, text_only=False):
        """Xóa nội dung trong vùng chọn trên các trang đã chọn. text_only: chỉ xóa chữ."""
        rect = self.sel_rect()
        if rect is None or rect.is_empty:
            self.main.statusBar().showMessage("Hãy chọn vùng trước (kéo chuột trên trang).")
            return
        fn = _erase_text_on if text_only else _erase_on
        info = text_info_in(self.doc[self.page_idx], rect)
        if self.run_on_pages(lambda pg: fn(pg, rect), offer_insert=info is not None):
            self.view.clear_selection()
            if info is not None:
                # Nhớ chữ vừa xóa: chèn chữ vào chỗ này sẽ lấy đúng cỡ, font, vị trí
                self.main.last_deleted = dict(info, view=self)
                if self.main.insert_after:
                    self.main.set_mode("text")
                    self.open_text_panel(info["origin"], force_source=info)
                else:
                    self.main.statusBar().showMessage(
                        "Đã xóa. Bật Chèn chữ rồi nhấp vào chỗ vừa xóa để chèn chữ mới cùng cỡ. Ctrl+Z để hoàn tác.")

    def copy_region(self, cut=False):
        rect = self.sel_rect()
        if rect is None or rect.is_empty:
            self.main.statusBar().showMessage("Hãy chọn vùng trước (kéo chuột trên trang).")
            return
        # Bộ nhớ tạm nằm ở cửa sổ chính, nên dán được sang tab khác
        self.main.clip_doc = pdf_ops.clip_page(self.doc, self.page_idx)
        self.main.clip_rect = rect
        if cut:
            if self.run_on_pages(lambda pg: _erase_on(pg, rect)):
                self.view.clear_selection()
                self.main.statusBar().showMessage("Đã cắt vùng. Ctrl+V để dán vào vị trí đó.")
        else:
            self.main.statusBar().showMessage("Đã sao chép vùng. Ctrl+V để dán vào vị trí đó.")

    def paste(self):
        clip, clip_rect = self.main.clip_doc, self.main.clip_rect
        if clip is None or clip_rect is None:
            self.main.statusBar().showMessage("Chưa có vùng nào được sao chép.")
            return
        # Dán đúng tọa độ cũ của vùng đã sao chép, lên các trang đã chọn
        self.run_on_pages(lambda pg: pg.show_pdf_page(clip_rect, clip, 0, clip=clip_rect))

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1280, 840)
        self.setAcceptDrops(True)

        self.clip_doc = None      # bộ nhớ tạm dùng chung cho mọi tab
        self.clip_rect = None
        self.mode = None  # chế độ chỉnh sửa hiện tại: None, copy, erase, text, line, comment
        self.last_deleted = None     # chữ vừa xóa (để chèn chữ mới đúng cỡ, đúng chỗ)
        self.last_text_style = None  # kiểu chữ chèn lần trước
        self.last_scope = ("cur", "")  # phạm vi trang chọn lần trước
        self.insert_after = False
        self.find_dlg = None
        self.tool_colors = dict(markup.DEFAULT_COLORS)  # màu riêng của từng công cụ đánh dấu / vẽ hình
        self.color_tool = "hl"       # công cụ mà nút Màu đang chỉnh
        self.place_item = None       # con dấu / ảnh / chữ ký đang chờ đặt lên trang
        self.view_layout = "single"   # bố cục trang: single, continuous, facing, cont_facing
        self.cover_page = False       # hai trang: trang bìa đứng riêng
        # Ghi nhớ trang, zoom, vị trí cuộn ngay khi thay đổi (gom các thay đổi liên tiếp), để vẫn còn khi máy tắt đột ngột
        self._views_timer = QTimer(self)
        self._views_timer.setSingleShot(True)
        self._views_timer.setInterval(1000)
        self._views_timer.timeout.connect(self.save_views)

        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.setCentralWidget(self.tabs)
        self.start_page = StartPage(self.open_dialog, self.open_office_dialog, self.open_path, self.merge_dialog,
                                    self.export_dialog, APP_NAME)
        self.tabs.addTab(self.start_page, "Bắt đầu")
        # Tab Bắt đầu không đóng được nên bỏ nút ✕
        for side in (QTabBar.ButtonPosition.LeftSide, QTabBar.ButtonPosition.RightSide):
            self.tabs.tabBar().setTabButton(0, side, None)

        # Khởi động sẵn các tiến trình render (mỗi nhân CPU một tiến trình)
        fast_render.cleanup_stale_temp()
        fast_render.pool().warm()

        self.build_actions()
        self.build_menus()
        self.build_toolbar()
        # Nối sau khi thanh công cụ đã tạo xong, để không gọi sync khi còn thiếu ô
        self.tabs.currentChanged.connect(self.on_tab_changed)
        self.theme = theme.Theme()
        self.apply_theme()
        # Windows đổi sáng / tối khi đang mở phần mềm: đổi theo (nếu chọn "Theo Windows")
        QApplication.styleHints().colorSchemeChanged.connect(
            lambda *_: self.apply_theme() if self.theme.mode == "auto" else None)
        self.statusBar().showMessage("Mở PDF (Ctrl+O). Có thể mở nhiều file cùng lúc bằng các tab.")
        self.sync_toolbar()
        QApplication.instance().installEventFilter(self)   # Esc ở mọi nơi: thoát hết lệnh (esc_filter)

    # ================= tiện ích =================
    def cur(self):
        w = self.tabs.currentWidget()
        return w if isinstance(w, DocumentView) else None

    def on_cur(self, method, *args):
        v = self.cur()
        if v is None:
            self.statusBar().showMessage("Hãy mở một file PDF trước (Ctrl+O).")
            return
        getattr(v, method)(*args)

    def step_page(self, d):
        v = self.cur()
        if v:
            v.go_to(v.page_idx + d)

    def _mode_act(self, text, tip, shortcut=None):
        a = QAction(text, self)
        a.setCheckable(True)
        a.setStatusTip(tip)
        a.setToolTip(tip)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        return a

    def _act(self, text, slot, shortcut=None, tip=""):
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.setStatusTip(tip or text)
        a.setToolTip(f"{text} ({shortcut})" if shortcut else text)
        a.triggered.connect(lambda *_: slot())
        return a

    def build_actions(self):
        self.act_open = self._act("Mở…", self.open_dialog, "Ctrl+O", "Mở file PDF trong tab mới")
        self.act_open_office = self._act("Mở file Office…", self.open_office_dialog, None,
                                         "Đọc file Word, Excel, PowerPoint")
        self.act_save = self._act("Lưu", lambda: self.on_cur("save"), "Ctrl+S", "Lưu file")
        self.act_save_as = self._act("Lưu thành…", lambda: self.on_cur("save_as"), "Ctrl+Shift+S",
                                     "Lưu thành file mới (chọn tên và nơi lưu), tab chuyển sang file mới")
        self.act_close_tab = self._act("Đóng tab", lambda: self.close_tab(self.tabs.currentIndex()),
                                       "Ctrl+W", "Đóng file đang mở")
        self.act_next_tab = self._act("Tab tiếp theo", self.next_tab, "Ctrl+Tab")
        self.act_export = self._act("Xuất sang PDF…", self.export_dialog, "Ctrl+E",
                                    "Xuất Word, Excel, PowerPoint, PDF sang PDF hàng loạt")
        self.act_merge = self._act("Nối PDF…", self.merge_dialog, "Ctrl+M",
                                   "Nối nhiều file PDF thành một file")
        self.act_quit = self._act("Thoát", self.close, "Ctrl+Q")
        self.act_print = self._act("In…", self.print_current, "Ctrl+P",
                                   "In: chọn máy in, khổ giấy, phạm vi trang, tỷ lệ, in 1 hoặc 2 mặt")
        self.act_add_printer = self._act("Thêm máy in mạng…", self.add_network_printer, None,
                                         "Thêm máy in mạng LAN (\\\\tên-máy\\tên-máy-in hoặc địa chỉ IP)")

        self.act_undo = self._act("Hoàn tác", lambda: self.on_cur("undo"), "Ctrl+Z",
                                  "Hoàn tác thao tác trước")
        self.act_select = QAction("Chọn vùng", self)
        self.act_select.setCheckable(True)
        self.act_select.setShortcut(QKeySequence("Ctrl+B"))
        self.act_select.setToolTip("Bật rồi kéo chuột trên trang để chọn vùng (Ctrl+B)")
        self.act_erase = self._mode_act("Xóa vùng", "Khoanh vùng để xóa chữ, đường, hình trong vùng đó")
        self.act_text = self._mode_act("Chèn chữ", "Nhấp vào trang để chèn chữ: chọn font, chiều cao, độ rộng, "
                                       "xem trước và kéo dịch vị trí, rồi áp dụng cho một/nhiều/tất cả trang")
        self.act_line = self._mode_act("Vẽ đường", "Kéo chuột để vẽ đường thẳng")
        self.act_comment = self._mode_act("Ghi chú", "Khoanh vùng và nhập ghi chú")
        self.act_tsel = self._mode_act("Xóa chữ", "Quét chọn chữ trên trang, nhấn Delete để xóa, "
                                       "rồi chọn trang áp dụng (đường và hình giữ nguyên)")
        self.act_cancel = self._act("Hủy lệnh", self.cancel_command, "Esc",
                                    "Thoát hết lệnh đang làm, về trạng thái bình thường (Esc)")
        self.act_find = self._act("Tìm…", lambda: self.find_replace(False), "Ctrl+F", "Tìm chữ trong file")
        self.act_replace = self._act("Thay thế…", lambda: self.find_replace(True), "Ctrl+H",
                                     "Tìm và thay chữ, giữ đúng font, cỡ và vị trí chữ cũ")
        self.act_do_erase = self._act("Xóa", lambda: self.on_cur("erase_selection", self.mode == "tsel"),
                                      "Delete", "Xóa nội dung trong vùng đã chọn")
        self.mode_acts = {"copy": self.act_select, "erase": self.act_erase, "tsel": self.act_tsel,
                          "text": self.act_text, "line": self.act_line, "comment": self.act_comment}
        self.build_markup_actions()
        self.build_layout_actions()
        for m, a in self.mode_acts.items():
            a.toggled.connect(lambda checked, m=m: self.on_mode_toggled(m, checked))
        self.act_copy = self._act("Sao chép vùng", lambda: self.on_cur("copy_region", False),
                                  "Ctrl+C", "Sao chép vùng đã chọn")
        self.act_cut = self._act("Cắt vùng", lambda: self.on_cur("copy_region", True), "Ctrl+X",
                                 "Cắt vùng đã chọn (xóa nội dung trong vùng)")
        self.act_paste = self._act("Dán vùng", lambda: self.on_cur("paste"), "Ctrl+V",
                                   "Dán vùng đã sao chép vào đúng vị trí cũ trên trang hiện tại")

        self.act_insert = self._act("Chèn PDF…", lambda: self.on_cur("insert_pdf"), "Ctrl+I",
                                    "Chèn trang từ file PDF khác")
        self.act_delete = self._act("Xóa trang", lambda: self.on_cur("delete_page"), "Ctrl+Del",
                                    "Xóa một hoặc nhiều trang bất kỳ")
        self.act_extract = self._act("Trích trang…", lambda: self.on_cur("extract_pages"), "Ctrl+Shift+E",
                                     "Sao chép hoặc cắt các trang bất kỳ, lưu thành file PDF mới")
        self.act_split_pdf = self._act("Tách PDF…", lambda: self.on_cur("split_pdf"), "Ctrl+Shift+T",
                                       "Tách file thành nhiều file nhỏ: mỗi N trang, từng trang, hoặc tại trang chỉ định")
        self.act_rotate = self._act("Xoay trang", lambda: self.on_cur("rotate_page"), "Ctrl+R",
                                    "Xoay trang 90°")
        self.act_up = self._act("Đưa trang lên", lambda: self.on_cur("move_page", -1), "Ctrl+Up",
                                "Đổi chỗ trang với trang phía trước")
        self.act_down = self._act("Đưa trang xuống", lambda: self.on_cur("move_page", 1), "Ctrl+Down",
                                  "Đổi chỗ trang với trang phía sau")
        self.act_reorder = self._act("Sắp xếp trang…", lambda: self.on_cur("reorder_pages"), "Ctrl+Shift+O",
                                     "Xem tất cả trang (ảnh hoặc danh sách) và kéo thả để đổi thứ tự")
        self.act_prev = self._act("Trang trước", lambda: self.step_page(-1), "PgUp")
        self.act_next = self._act("Trang sau", lambda: self.step_page(1), "PgDown")
        self.act_zoom_in = self._act("Phóng to", lambda: self.on_cur("zoom_step", 1), "Ctrl+=")
        self.act_zoom_out = self._act("Thu nhỏ", lambda: self.on_cur("zoom_step", -1), "Ctrl+-")
        self.act_about = self._act("Giới thiệu", self.about)
        self.act_fullscreen = self._act("Toàn màn hình", self.toggle_fullscreen, "F11",
                                        "Bật/tắt toàn màn hình")

    def build_menus(self):
        def add_menu(title, items):
            m = self.menuBar().addMenu(title)
            for it in items:
                if it is None:
                    m.addSeparator()
                else:
                    m.addAction(it)

        add_menu("&Tệp", [self.act_open, self.act_open_office, self.act_save, self.act_save_as, None,
                          self.act_merge, self.act_export, None, self.act_print, self.act_add_printer, None,
                          self.act_close_tab, self.act_quit])
        add_menu("&Sửa", [self.act_undo, None, self.act_select, self.act_copy,
                          self.act_cut, self.act_paste, None,
                          self.act_erase, self.act_tsel, self.act_do_erase, None,
                          self.act_text, self.act_line, self.act_comment, None,
                          self.act_find, self.act_replace, None, self.act_cancel])
        add_menu("&Ghi chú", [self.act_hl, self.act_ul, self.act_so, None,
                              self.act_rect, self.act_oval, self.act_arrow, self.act_cloud, self.act_color, None,
                              self.act_image])
        add_menu("&Trang", [self.act_insert, self.act_delete, self.act_extract, self.act_split_pdf, self.act_rotate, None,
                            self.act_up, self.act_down, self.act_reorder, None, self.act_prev, self.act_next])
        add_menu("&Xem", [self.act_zoom_in, self.act_zoom_out, None,
                          self.act_lay_single, self.act_lay_cont, self.act_lay_facing, self.act_lay_cfacing,
                          self.act_cover, None, self.act_split_h, self.act_split_v, self.act_split_off, None,
                          self.act_next_tab, self.act_fullscreen])
        view_menu = next(a.menu() for a in self.menuBar().actions() if a.text() == "&Xem")
        view_menu.addSeparator()
        self.theme_menu = view_menu.addMenu("Giao diện")
        self.theme_menu.setIcon(markup.tool_icon("theme"))
        self.theme_menu.aboutToShow.connect(self.fill_theme_menu)
        add_menu("&Trợ giúp", [self.act_about])

    def build_toolbar(self):
        icons = {self.act_open: "open", self.act_save: "save", self.act_save_as: "save_as",
                 self.act_export: "export", self.act_merge: "merge", self.act_undo: "undo",
                 self.act_select: "select", self.act_copy: "copy", self.act_cut: "cut", self.act_paste: "paste",
                 self.act_tsel: "tsel", self.act_text: "text", self.act_replace: "replace",
                 self.act_insert: "insert_pdf", self.act_delete: "delete_page", self.act_extract: "extract",
                 self.act_split_pdf: "tach_pdf", self.act_rotate: "rotate", self.act_up: "page_up",
                 self.act_down: "page_down", self.act_reorder: "reorder"}
        for a, key in icons.items():
            a.setIcon(markup.tool_icon(key))   # icon hiện cả trên thanh công cụ và trong menu
        tb = QToolBar("Công cụ")
        tb.setMovable(False)
        tb.setIconSize(QSize(28, 28))
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.addToolBar(tb)
        layout = [
            self.act_open, self.act_save, self.act_save_as, self.act_export, self.act_merge, None,
            self.act_undo, None,
            self.act_select, self.act_copy, self.act_cut, self.act_paste, None,
            self.act_tsel, self.act_text, self.act_replace, None,
            self.act_insert, self.act_delete, self.act_extract, self.act_split_pdf, self.act_rotate,
            self.act_up, self.act_down, self.act_reorder,
        ]
        for it in layout:
            if it is None:
                tb.addSeparator()
            else:
                tb.addAction(it)

        # Hàng thứ hai: công cụ ghi chú, đóng dấu, có biểu tượng
        self.addToolBarBreak()
        tb2 = QToolBar("Ghi chú và đóng dấu")
        tb2.setMovable(False)
        tb2.setIconSize(QSize(28, 28))
        tb2.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.addToolBar(tb2)
        for it in [self.act_hl, self.act_ul, self.act_so, None,
                   self.act_rect, self.act_oval, self.act_arrow, self.act_cloud, self.act_color, None,
                   self.act_image]:
            if it is None:
                tb2.addSeparator()
            else:
                tb2.addAction(it)
        tb2.addSeparator()
        tb2.addWidget(self.build_layout_box())
        tb2.addSeparator()
        look = QToolButton()
        look.setText("Giao diện")
        look.setIcon(markup.tool_icon("theme"))
        look.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        look.setToolTip("Đổi màu hiệu ứng, màu nền thanh công cụ, chế độ sáng / tối")
        look.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        look.setMenu(self.theme_menu)
        tb2.addWidget(look)

        self.build_navbar()

    def build_navbar(self):
        """Thanh điều hướng dưới cùng: chuyển trang, thu phóng, toàn màn hình (kiểu Foxit)."""
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(4, 0, 8, 0)
        h.setSpacing(4)

        def tbtn(text, tip, slot):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda *_: slot())
            h.addWidget(b)
            return b

        tbtn("«", "Trang đầu", lambda: self.go_edge(last=False))
        tbtn("‹", "Trang trước", lambda: self.step_page(-1))
        h.addWidget(QLabel("Trang"))
        self.page_combo = QComboBox()   # chọn trong danh sách hoặc gõ số trang rồi nhấn Enter
        self.page_combo.setEditable(True)
        self.page_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.page_combo.setCompleter(None)
        self.page_combo.setMinimumWidth(100)
        self.page_combo.setToolTip("Gõ số trang rồi nhấn Enter")
        self.page_combo.currentIndexChanged.connect(lambda i: self.on_cur("go_to", i) if i >= 0 else None)
        self.page_combo.lineEdit().returnPressed.connect(self.go_to_typed)
        self.page_combo.lineEdit().installEventFilter(self)
        h.addWidget(self.page_combo)
        self.page_count_label = QLabel("/ 0")
        h.addWidget(self.page_count_label)
        tbtn("›", "Trang sau", lambda: self.step_page(1))
        tbtn("»", "Trang cuối", lambda: self.go_edge(last=True))
        h.addSpacing(16)

        tbtn("−", "Thu nhỏ (Ctrl + lăn chuột xuống)", lambda: self.on_cur("zoom_step", -1))
        self.zoom_slider = QSlider(Qt.Horizontal)
        self.zoom_slider.setRange(0, ZOOM_SLIDER_MAX)
        self.zoom_slider.setFixedWidth(150)
        self.zoom_slider.valueChanged.connect(lambda v: self.on_cur("set_zoom", slider_to_zoom(v)))
        h.addWidget(self.zoom_slider)
        tbtn("+", "Phóng to (Ctrl + lăn chuột lên)", lambda: self.on_cur("zoom_step", 1))
        self.zoom_combo = QComboBox()
        self.zoom_combo.setEditable(True)
        self.zoom_combo.setInsertPolicy(QComboBox.NoInsert)
        self.zoom_combo.addItems([f"{z}%" for z in ZOOMS])
        self.zoom_combo.setCurrentIndex(ZOOMS.index(100))
        self.zoom_combo.setToolTip(f"Chọn hoặc gõ tỉ lệ ({ZOOM_MIN}–{ZOOM_MAX}%) rồi nhấn Enter")
        self.zoom_combo.activated.connect(lambda i: self.on_cur("set_zoom", ZOOMS[i]) if 0 <= i < len(ZOOMS) else None)
        self.zoom_combo.lineEdit().returnPressed.connect(self.zoom_typed)
        h.addWidget(self.zoom_combo)
        h.addSpacing(8)
        tbtn("⛶", "Toàn màn hình", self.toggle_fullscreen)

        self.nav_box = box
        self.statusBar().addPermanentWidget(box)

    def go_to_typed(self):
        v = self.cur()
        if not v:
            return
        text = self.page_combo.currentText().strip()
        if text.isdecimal():
            v.go_to(max(1, min(int(text), v.doc.page_count)) - 1)    # quá giới hạn thì về trang đầu/cuối
        self.page_combo.setEditText(str(v.page_idx + 1))
        v.scroll.setFocus()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.KeyPress and self.esc_filter(obj, event):
            return True
        box = getattr(self, "page_combo", None)
        if box is not None and obj is box.lineEdit():
            if event.type() in (QEvent.Type.FocusIn, QEvent.Type.MouseButtonRelease):
                if not obj.hasSelectedText():
                    QTimer.singleShot(0, obj.selectAll)     # nhấp vào là gõ đè được ngay
            elif event.type() == QEvent.Type.FocusOut:
                v = self.cur()
                if v:
                    box.setEditText(str(v.page_idx + 1))    # bỏ số gõ dở
        return super().eventFilter(obj, event)

    def go_edge(self, last):
        v = self.cur()
        if v:
            v.go_to(v.doc.page_count - 1 if last else 0)

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def zoom_typed(self):
        """Gõ tỉ lệ bất kỳ vào ô zoom (vd. 103 hoặc 103%) rồi nhấn Enter."""
        m = re.search(r"\d+(?:[.,]\d+)?", self.zoom_combo.currentText())
        if m and self.cur():
            self.cur().set_zoom(clamp_zoom(float(m.group().replace(",", "."))))
        self.sync_toolbar()

    def sync_toolbar(self):
        """Cập nhật thanh điều hướng dưới cùng và tiêu đề cửa sổ theo tab đang chọn."""
        v = self.cur()
        widgets = (self.page_combo, self.zoom_combo, self.zoom_slider)
        for w in widgets:
            w.blockSignals(True)
        if v:
            n = v.doc.page_count
            if self.page_combo.count() != n:
                self.page_combo.clear()
                self.page_combo.addItems([str(i + 1) for i in range(n)])
            self.page_combo.setCurrentIndex(v.page_idx)
            self.page_combo.setEditText(str(v.page_idx + 1))
            self.page_count_label.setText(f"/ {n}")
            self.zoom_combo.setCurrentIndex(ZOOMS.index(v.zoom) if v.zoom in ZOOMS else -1)
            self.zoom_combo.setEditText(f"{v.zoom}%")
            self.zoom_slider.setValue(zoom_to_slider(v.zoom))
            self.setWindowTitle(f"{v.tab_title()} - {APP_NAME}")
        else:
            self.page_combo.clear()
            self.page_count_label.setText("/ 0")
            self.setWindowTitle(APP_NAME)
        self.nav_box.setEnabled(v is not None)
        for w in widgets:
            w.blockSignals(False)

    def on_tab_changed(self, idx):
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, DocumentView) and w is not self.cur():
                w.close_text_panel()
        v = self.cur()
        if v:
            v.view.mode = self.mode
        self.update_color_icon()
        self.sync_layout_actions()
        self.sync_toolbar()

    def on_view_state(self, view):
        i = self.tabs.indexOf(view)
        if i >= 0:
            self.tabs.setTabText(i, view.tab_title())
        if view is self.cur():
            self.sync_toolbar()
        self._views_timer.start()

    def next_tab(self):
        n = self.tabs.count()
        if n > 1:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + 1) % n)

    # ================= ghi chú, hình vẽ, con dấu, ảnh, chữ ký, dấu chìm, số trang =================
    def build_markup_actions(self):
        def mode(key, text, tip, shortcut=None):
            a = self._mode_act(text, tip + (f" ({shortcut})" if shortcut else ""), shortcut)
            a.setIcon(markup.tool_icon(key))
            self.mode_acts[key] = a
            return a

        self.act_hl = mode("hl", "Tô sáng", "Kéo chuột quét qua chữ để tô màu dạ quang", "Alt+1")
        self.act_ul = mode("ul", "Gạch chân", "Kéo chuột quét qua chữ để gạch chân", "Alt+2")
        self.act_so = mode("so", "Gạch ngang", "Kéo chuột quét qua chữ để gạch bỏ", "Alt+3")
        self.act_rect = mode("rect", "Khung", "Vẽ khung chữ nhật", "Alt+4")
        self.act_oval = mode("oval", "Elip", "Vẽ hình elip / vòng tròn", "Alt+5")
        self.act_arrow = mode("arrow", "Mũi tên", "Vẽ mũi tên chỉ vào chỗ cần chú ý", "Alt+6")
        self.act_cloud = mode("cloud", "Đám mây", "Khoanh đám mây đánh dấu chỗ cần sửa (kiểu bản vẽ)", "Alt+7")
        self.act_image = mode("image", "Ảnh", "Chèn ảnh (PNG, JPG) vào trang")
        self.act_color = self._act("Màu", self.choose_tool_color, None,
                                   "Đổi màu của công cụ tô / vẽ đang chọn")
        self.update_color_icon()

    # ================= giao diện: màu, sáng / tối =================
    def apply_theme(self):
        t = self.theme
        t.apply_scheme()
        dark = t.is_dark()
        markup.DARK = dark
        QApplication.instance().setStyleSheet(theme.build_css(t))
        self.start_page.apply_theme(dark, t.accent)
        for tb in self.findChildren(QToolBar):
            tb.update()
        self.update_color_icon()

    def fill_theme_menu(self):
        """Tạo lại menu Giao diện mỗi lần mở, đánh dấu lựa chọn hiện tại."""
        m = self.theme_menu
        m.clear()
        t = self.theme
        m.addSection("Chế độ")
        for key, name in theme.MODES:
            a = m.addAction(name, lambda k=key: self.set_theme(mode=k))
            a.setCheckable(True)
            a.setChecked(t.mode == key)
        m.addSection("Màu hiệu ứng nút")
        for key, name, color in theme.PRESETS:
            pm = QPixmap(16, 16)
            pm.fill(QColor(color))
            a = m.addAction(QIcon(pm), name, lambda c=color: self.set_theme(accent=c))
            a.setCheckable(True)
            a.setChecked(QColor(t.accent) == QColor(color))
        m.addAction("Tự chọn màu hiệu ứng…", self.pick_accent)
        m.addSection("Nền thanh công cụ")
        a = m.addAction("Mặc định", lambda: self.set_theme(toolbar=""))
        a.setCheckable(True)
        a.setChecked(not t.toolbar)
        m.addAction("Chọn màu nền…", self.pick_toolbar_bg)
        m.addSeparator()
        m.addAction("Khôi phục giao diện mặc định", self.reset_theme)

    def set_theme(self, mode=None, accent=None, toolbar=None):
        t = self.theme
        if mode is not None:
            t.mode = mode
        if accent is not None:
            t.accent = accent
        if toolbar is not None:
            t.toolbar = toolbar
        t.save()
        self.apply_theme()

    def pick_accent(self):
        c = QColorDialog.getColor(QColor(self.theme.accent), self, "Màu hiệu ứng nút")
        if c.isValid():
            self.set_theme(accent=c.name())

    def pick_toolbar_bg(self):
        c = QColorDialog.getColor(QColor(self.theme.toolbar or "#ffffff"), self, "Màu nền thanh công cụ")
        if c.isValid():
            self.set_theme(toolbar=c.name())

    def reset_theme(self):
        self.theme.reset()
        self.theme.save()
        self.apply_theme()

    # ================= bố cục trang / chia đôi màn hình =================
    def build_layout_actions(self):
        def act(key, text, tip, slot, shortcut=None, checkable=True):
            a = self._act(text, slot, shortcut, tip)
            a.setCheckable(checkable)
            a.setIcon(markup.tool_icon(key))
            a.setToolTip(f"{text}: {tip}" + (f" ({shortcut})" if shortcut else ""))
            return a

        self.act_lay_single = act("lay_single", "Một trang", "xem từng trang, lăn chuột hết trang thì sang trang",
                                  lambda: self.set_layout("single"), "Ctrl+1")
        self.act_lay_cont = act("lay_cont", "Cuộn liên tục", "các trang nối tiếp nhau, cuộn liền mạch",
                                lambda: self.set_layout("continuous"), "Ctrl+2")
        self.act_lay_facing = act("lay_facing", "Hai trang", "hai trang cạnh nhau như cuốn sách",
                                  lambda: self.set_layout("facing"), "Ctrl+3")
        self.act_lay_cfacing = act("lay_cfacing", "Hai trang liên tục", "hai trang cạnh nhau, cuộn liền mạch",
                                   lambda: self.set_layout("cont_facing"), "Ctrl+4")
        grp = QActionGroup(self)
        for a in (self.act_lay_single, self.act_lay_cont, self.act_lay_facing, self.act_lay_cfacing):
            grp.addAction(a)
        self.act_lay_single.setChecked(True)
        self.act_cover = act("lay_cover", "Trang bìa riêng", "ở chế độ hai trang, trang đầu (bìa) đứng riêng",
                             self.toggle_cover)
        self.act_split_h = act("split_h", "Chia ngang", "chia đôi màn hình trên / dưới để xem hai chỗ cùng lúc",
                               lambda: self.set_split(Qt.Vertical))
        self.act_split_v = act("split_v", "Chia dọc", "chia đôi màn hình trái / phải để xem hai chỗ cùng lúc",
                               lambda: self.set_split(Qt.Horizontal))
        self.act_split_off = self._act("Bỏ chia màn hình", lambda: self.set_split(None), None,
                                       "Trở về một khung xem")

    def build_layout_box(self):
        """Nhóm nút bố cục trang (2 hàng × 3 nút), nút cuối là menu chia đôi màn hình."""
        box = QWidget()
        g = QGridLayout(box)
        g.setContentsMargins(4, 0, 4, 0)
        g.setSpacing(1)

        def btn(a):
            b = QToolButton()
            b.setDefaultAction(a)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            b.setIconSize(QSize(20, 20))
            b.setAutoRaise(True)
            return b

        g.addWidget(btn(self.act_lay_single), 0, 0)
        g.addWidget(btn(self.act_lay_cont), 0, 1)
        g.addWidget(btn(self.act_lay_facing), 0, 2)
        g.addWidget(btn(self.act_lay_cfacing), 1, 0)
        g.addWidget(btn(self.act_cover), 1, 1)
        split = QToolButton()
        split.setIcon(markup.tool_icon("split_h"))
        split.setIconSize(QSize(20, 20))
        split.setAutoRaise(True)
        split.setToolTip("Chia đôi màn hình: xem hai chỗ của cùng một file cùng lúc")
        split.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(split)
        menu.addActions([self.act_split_h, self.act_split_v, self.act_split_off])
        split.setMenu(menu)
        self.split_btn = split
        g.addWidget(split, 1, 2)
        return box

    def set_layout(self, mode):
        self.view_layout = mode
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, DocumentView):
                w.set_layout(mode, self.cover_page)
        names = {"single": "Một trang", "continuous": "Cuộn liên tục", "facing": "Hai trang",
                 "cont_facing": "Hai trang liên tục"}
        self.statusBar().showMessage(f"Bố cục: {names[mode]}.", 3000)
        self.sync_layout_actions()

    def toggle_cover(self):
        self.cover_page = self.act_cover.isChecked()
        if self.view_layout not in FACING:
            self.set_layout("facing")   # trang bìa chỉ có nghĩa khi xem hai trang
        else:
            self.set_layout(self.view_layout)

    def set_split(self, orient):
        v = self.cur()
        if v is None:
            self.statusBar().showMessage("Hãy mở một file PDF trước (Ctrl+O).")
            self.sync_layout_actions()
            return
        if orient is not None and v.split_orientation() == orient:
            orient = None   # bấm lại kiểu đang chia: bỏ chia
        v.set_split(orient)
        self.sync_layout_actions()
        if orient is not None:
            self.statusBar().showMessage(
                "Đã chia đôi màn hình. Khung thứ hai: kéo để di chuyển, Ctrl + lăn chuột để phóng to, "
                "nhấp đúp vào trang để mở trang đó ở khung chính.")

    def sync_layout_actions(self):
        acts = {"single": self.act_lay_single, "continuous": self.act_lay_cont,
                "facing": self.act_lay_facing, "cont_facing": self.act_lay_cfacing}
        acts[self.view_layout].setChecked(True)
        self.act_cover.setChecked(self.cover_page)
        v = self.cur()
        o = v.split_orientation() if v else None
        self.act_split_h.setChecked(o == Qt.Vertical)
        self.act_split_v.setChecked(o == Qt.Horizontal)
        self.split_btn.setIcon(markup.tool_icon("split_v" if o == Qt.Horizontal else "split_h"))

    def on_cur_check(self, fn):
        if self.cur() is None:
            self.statusBar().showMessage("Hãy mở một file PDF trước (Ctrl+O).")
            return
        fn()

    def tool_color(self, mode):
        return self.tool_colors.get(mode, (0.85, 0.1, 0.1))

    def update_color_icon(self):
        names = {"hl": "tô sáng", "ul": "gạch chân", "so": "gạch ngang", "rect": "khung", "oval": "elip",
                 "arrow": "mũi tên", "cloud": "đám mây"}
        self.act_color.setIcon(markup.tool_icon("color", self.tool_color(self.color_tool)))
        self.act_color.setToolTip(f"Màu của công cụ {names[self.color_tool]} (bấm để đổi)")
        v = self.cur()
        if v:
            v.view.pen_color = QColor.fromRgbF(*self.tool_color(self.mode if self.mode in self.tool_colors
                                                                 else self.color_tool))

    def choose_tool_color(self):
        key = self.color_tool
        q = QColorDialog.getColor(QColor.fromRgbF(*self.tool_color(key)), self, "Chọn màu")
        if q.isValid():
            self.tool_colors[key] = (q.redF(), q.greenF(), q.blueF())
            self.update_color_icon()

    def on_mode_toggled(self, mode, checked):
        if not checked:
            if self.mode == mode:
                self.set_mode(None)
            return
        if mode in markup.PLACE_MODES:
            if self.cur() is None:
                self.statusBar().showMessage("Hãy mở một file PDF trước (Ctrl+O).")
                self.set_mode(self.mode)
                return
            item = self.prepare_place(mode)
            if item is None:
                self.set_mode(self.mode)   # hủy: trả nút về trạng thái cũ
                return
            self.place_item = item
        self.set_mode(mode)

    def prepare_place(self, mode):
        """Chuẩn bị con dấu / ảnh / chữ ký sẽ đặt. None nếu người dùng hủy."""
        if mode == "image":
            path, _ = QFileDialog.getOpenFileName(self, "Chọn ảnh", "", "Ảnh (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff)")
            if not path:
                return None
            try:
                data = Path(path).read_bytes()
                w, h = markup.image_size(data)
            except Exception as e:  # noqa: BLE001
                QMessageBox.critical(self, APP_NAME, f"Không đọc được ảnh:\n{e}")
                return None
            k = min(1.0, 200 / max(w, h, 1)) if max(w, h) > 200 else 0.75   # cỡ mặc định tối đa 200 pt
            return {"kind": "image", "data": data, "w": w * k, "h": h * k}
        return None

    def set_mode(self, mode):
        self.mode = mode
        if mode in markup.COLOR_MODES:
            self.color_tool = mode
        self.update_color_icon()
        for m, a in self.mode_acts.items():
            a.blockSignals(True)
            a.setChecked(m == mode)
            a.blockSignals(False)
        v = self.cur()
        if v:
            if mode != "text":
                v.close_text_panel()
            v.view.mode = mode
            v.view.clear_selection()
        self.statusBar().showMessage(MODE_HINTS.get(mode, "Đã tắt chế độ chỉnh sửa."))

    def find_replace(self, replace):
        if self.cur() is None:
            self.statusBar().showMessage("Hãy mở một file PDF trước (Ctrl+O).")
            return
        if self.find_dlg is None:
            self.find_dlg = FindReplaceDialog(self)
            g = self.geometry()
            self.find_dlg.move(g.right() - 560, g.top() + 110)
        self.find_dlg.open_tab(replace)

    def cancel_command(self):
        """Esc: thoát hết lệnh trong một lần nhấn — đóng bảng chèn chữ, bỏ vùng chọn / thao tác kéo
        đang dở, bỏ ảnh đang chờ đặt, tắt mọi chế độ (kể cả công cụ ghi chú), về trạng thái bình thường.
        Nếu không có lệnh nào đang bật mà đang toàn màn hình thì thoát toàn màn hình."""
        busy = bool(self.mode) or self.place_item is not None
        aw = QApplication.activeWindow()
        if aw is not None and aw is not self and aw.parentWidget() is self and not aw.isModal():
            aw.close()         # Esc trong bảng Tìm / Thay… (cửa sổ phụ đang dùng): đóng bảng đó luôn
            busy = True
        for v in (self.tabs.widget(i) for i in range(self.tabs.count())):
            if not isinstance(v, DocumentView):
                continue
            pv = v.view
            if v.text_panel is not None or pv.sel is not None or pv._op is not None \
                    or pv._pan is not None or pv.highlights or pv.focus_hl is not None:
                busy = True
            v.close_text_panel()
            if pv._pan is not None:
                pv._pan = None
                pv.unsetCursor()
            pv.clear_selection()
            if pv.mode:
                pv.mode = None
                busy = True
        if busy:
            self.place_item = None
            self.set_mode(None)
            self.statusBar().showMessage("Đã thoát lệnh.")
        elif self.isFullScreen():
            self.toggle_fullscreen()

    def esc_filter(self, obj, event):
        """Bắt phím Esc ở mọi nơi trong cửa sổ chính và các bảng không chặn (Chèn chữ, Tìm / Thay…)
        để một lần Esc là thoát hết lệnh. Hộp thoại chặn và danh sách xổ xuống vẫn tự xử lý Esc."""
        if event.type() != QEvent.Type.KeyPress or event.key() != Qt.Key.Key_Escape \
                or event.modifiers() not in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.KeypadModifier):
            return False
        if QApplication.activePopupWidget() is not None or QApplication.activeModalWidget() is not None:
            return False
        w = obj.window() if isinstance(obj, QWidget) else None
        if w is None or not (w is self or (w.parentWidget() is self and not w.isModal())):
            return False
        self.cancel_command()
        return True

    def ask_pages(self, count, current, offer_insert=False):
        """Hỏi phạm vi trang áp dụng. Trả về danh sách chỉ số trang (từ 0), hoặc None nếu hủy.
        offer_insert: hiện ô "chèn chữ mới vào chỗ này" (kết quả ở self.insert_after)."""
        dlg = PageScopeDialog(self, count, current, self.last_scope, offer_insert)
        self.insert_after = False
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        self.last_scope = dlg.scope.choice()
        self.insert_after = offer_insert and dlg.insert_after.isChecked()
        return dlg.result_pages

    def about(self):
        src = f"https://github.com/{version.UPDATE_REPO}"
        QMessageBox.about(
            self, APP_NAME,
            f"<b>{APP_NAME} {version.VERSION}</b><br><br>"
            "Mở nhiều PDF bằng tab; xóa, chèn, sắp xếp trang; sao chép vùng giữa các PDF; "
            "xuất Word/Excel/PDF sang PDF hàng loạt.<br><br>"
            "Copyright (C) 2026 Các tác giả Chao Editor.<br>"
            "Phần mềm tự do theo giấy phép GNU AGPL-3.0, KHÔNG CÓ BẢO HÀNH. "
            "Bạn được dùng, sửa và phân phối lại theo các điều khoản của giấy phép này.<br>"
            f"Mã nguồn: <a href='{src}'>{src}</a><br><br>"
            "Sử dụng: PyMuPDF/MuPDF (Artifex, AGPL-3.0), Qt/PySide6 (The Qt Company, LGPL-3.0), "
            "Python và pywin32 (PSF). Chi tiết trong file LICENSE và THIRD_PARTY_NOTICES.md "
            "ở thư mục cài đặt.")

    # ================= mở / đóng tab =================
    def open_dialog(self):
        exts = " ".join("*" + e for e in sorted(converter.SUPPORTED))
        path, _ = QFileDialog.getOpenFileName(
            self, "Mở file", "",
            f"Tài liệu ({exts});;PDF (*.pdf);;{self.office_filter()}")
        if path:
            self.open_path(path)

    def office_filter(self):
        exts = " ".join("*" + e for e in sorted(converter.CONVERTIBLE))
        return f"Word, Excel, PowerPoint ({exts})"

    def open_office_dialog(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Mở file Office", "", self.office_filter())
        for path in paths:
            self.open_path(path)

    def open_path(self, path):
        # Nếu file đã mở rồi thì chỉ chuyển đến tab đó
        norm = os.path.normcase(os.path.abspath(path))
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, DocumentView) and w.path and \
                    os.path.normcase(os.path.abspath(w.path)) == norm:
                self.tabs.setCurrentIndex(i)
                self.remember(path)
                return
        ext = Path(path).suffix.lower()
        temp_dir = None
        if ext in converter.CONVERTIBLE:
            # Word / Excel / PowerPoint: chuyển sang PDF tạm rồi mở như PDF bình thường
            temp_dir = tempfile.mkdtemp(prefix="pdfed_open_")
            tmp_pdf = os.path.join(temp_dir, "converted.pdf")
            QApplication.setOverrideCursor(Qt.WaitCursor)
            self.statusBar().showMessage(f"Đang chuyển {os.path.basename(path)} sang PDF…")
            try:
                converter.to_pdf(path, tmp_pdf)
            except Exception as e:
                QApplication.restoreOverrideCursor()
                shutil.rmtree(temp_dir, ignore_errors=True)
                QMessageBox.critical(self, APP_NAME, f"Không mở được file Office:\n{e}")
                return
            QApplication.restoreOverrideCursor()
            src_path, label = tmp_pdf, os.path.basename(path)
        else:
            src_path, label = path, None
        try:
            d = fitz.open(src_path)
        except Exception as e:
            if temp_dir:
                shutil.rmtree(temp_dir, ignore_errors=True)
            QMessageBox.critical(self, APP_NAME, f"Không mở được file:\n{e}")
            return
        encryption, auth = {}, 0
        if d.needs_pass:
            pw, ok = QInputDialog.getText(self, APP_NAME, "File có mật khẩu. Nhập mật khẩu:",
                                          QLineEdit.Password)
            auth = d.authenticate(pw) if ok else 0
            if not auth:
                d.close()
                QMessageBox.warning(self, APP_NAME, "Mật khẩu không đúng.")
                return
            encryption = pdf_ops.keep_password(d, pw, auth)

        # Với file Office, đường dẫn lưu là None: "Lưu" sẽ hỏi nơi lưu file PDF
        view = DocumentView(self, d, None if temp_dir else path, label)
        view.temp_dir = temp_dir
        view.source_path = path
        view.encryption = encryption
        view.owner_only = auth == 4
        view.changed_state.connect(lambda v=view: self.on_view_state(v))
        i = self.tabs.addTab(view, view.tab_title())
        self.tabs.setCurrentIndex(i)
        self.remember(path)
        state = last_view(path)
        if state:
            view.restore_state(state)
        if view.page_idx > 0:
            self.statusBar().showMessage(f"Đã mở: {path} (trang {view.page_idx + 1}, đang xem lần trước)")
        else:
            self.statusBar().showMessage(f"Đã mở: {path}")

    def save_views(self):
        """Ghi nhớ trang, zoom và vị trí cuộn của mọi file đang mở, để lần sau mở lại đúng chỗ đó."""
        self._views_timer.stop()
        views = [self.tabs.widget(i) for i in range(self.tabs.count())]
        remember_views([(v.path or v.source_path, v.view_state()) for v in views
                        if isinstance(v, DocumentView) and (v.path or v.source_path)])

    def remember(self, path):
        """Đưa file lên đầu danh sách Gần đây của trang Bắt đầu."""
        add_recent(path)
        self.start_page.refresh()

    def confirm_discard(self, view):
        """True nếu được phép đóng tab (đã lưu hoặc bỏ qua thay đổi)."""
        if not view.dirty:
            return True
        r = QMessageBox.question(
            self, APP_NAME, f"'{view.name()}' có thay đổi chưa lưu. Lưu trước khi đóng?",
            QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
        if r == QMessageBox.Cancel:
            return False
        if r == QMessageBox.Yes:
            return view.save()
        return True

    def close_tab(self, i):
        w = self.tabs.widget(i)
        if not isinstance(w, DocumentView):
            return  # tab Bắt đầu không đóng
        if not self.confirm_discard(w):
            return
        self.save_views()
        self.tabs.removeTab(i)
        w.close_doc()
        w.deleteLater()

    def export_dialog(self):
        BatchExportDialog(self).exec()

    def merge_dialog(self):
        dlg = MergePdfDialog(self, current=self.cur())
        dlg.exec()
        v = self.cur()
        if v is not None and dlg.rb_into.isChecked() and dlg.result() == QDialog.DialogCode.Accepted:
            self.statusBar().showMessage(f"Đã nối vào file đang mở: giờ có {v.doc.page_count} trang. "
                                         "Ctrl+S để lưu, Ctrl+Z để hoàn tác.")

    # ================= in =================
    def print_current(self):
        v = self.cur()
        if v is None:
            self.statusBar().showMessage("Hãy mở một file trước (Ctrl+O).")
            return
        dlg = PrintDialog(self, v.doc, v.page_idx, v.visible_rect(), parse_pages, v.name())
        if dlg.exec():
            self.statusBar().showMessage(f"Đã gửi {dlg.sent} tờ tới máy in.")

    def add_network_printer(self):
        """Mở trình hướng dẫn 'Thêm máy in' của Windows (máy in mạng LAN: nhập \\\\tên-máy\\tên-máy-in hoặc IP)."""
        if os.name != "nt":
            QMessageBox.information(self, APP_NAME, "Chức năng này chỉ dùng trên Windows.")
            return
        try:
            subprocess.Popen(["rundll32", "printui.dll,PrintUIEntry", "/il"])
        except OSError as e:
            QMessageBox.critical(self, APP_NAME, f"Không mở được trình thêm máy in:\n{e}")

    # ================= kéo thả và đóng cửa sổ =================
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            p = u.toLocalFile()
            if Path(p).suffix.lower() in converter.SUPPORTED:
                self.open_path(p)

    def closeEvent(self, e):
        views = [self.tabs.widget(i) for i in range(self.tabs.count())]
        for w in views:
            if isinstance(w, DocumentView) and not self.confirm_discard(w):
                e.ignore()
                return
        self.save_views()
        for w in views:
            if isinstance(w, DocumentView):
                w.close_doc()
        fast_render.pool().shutdown()
        e.accept()


# --- Một phiên bản duy nhất -------------------------------------------------
# Khi Chao Editor đang mở mà người dùng bấm đúp file PDF khác, phiên bản mới chỉ
# gửi đường dẫn sang cửa sổ đang chạy (mở thành tab mới) rồi tự thoát.
INSTANCE_KEY = "ChaoEditor-" + re.sub(r"[^\w.-]", "_", os.environ.get("USERNAME") or os.environ.get("USER") or "user")


def files_from_args(args):
    return [os.path.abspath(a) for a in args
            if Path(a).suffix.lower() in converter.SUPPORTED and os.path.exists(a)]


def send_to_running_instance(paths):
    """Gửi danh sách file cho phiên bản đang chạy. Trả về True nếu đã gửi được."""
    sock = QLocalSocket()
    sock.connectToServer(INSTANCE_KEY)
    if not sock.waitForConnected(500):
        return False
    if os.name == "nt":     # cho phép cửa sổ đang chạy tự đưa lên trước
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    sock.write(("\n".join(paths) + "\n").encode("utf-8"))
    sock.flush()
    sock.waitForBytesWritten(1000)
    sock.disconnectFromServer()
    if sock.state() != QLocalSocket.UnconnectedState:
        sock.waitForDisconnected(1000)
    return True


def start_instance_server(win):
    QLocalServer.removeServer(INSTANCE_KEY)     # dọn tên cũ nếu lần trước bị tắt đột ngột
    server = QLocalServer(win)
    if not server.listen(INSTANCE_KEY):
        return None

    def on_connection():
        while server.hasPendingConnections():
            sock = server.nextPendingConnection()
            buf = bytearray()
            sock.readyRead.connect(lambda s=sock, b=buf: b.extend(bytes(s.readAll())))

            def on_done(s=sock, b=buf):
                b.extend(bytes(s.readAll()))
                s.deleteLater()
                if win.isMinimized():
                    win.showNormal()
                win.raise_()
                win.activateWindow()
                for path in files_from_args(b.decode("utf-8", "replace").splitlines()):
                    win.open_path(path)
            sock.disconnected.connect(on_done)
            if sock.state() == QLocalSocket.UnconnectedState:     # bên gửi đã ngắt trước khi kịp nối tín hiệu
                sock.disconnected.disconnect(on_done)
                on_done()

    server.newConnection.connect(on_connection)
    return server


def main():
    # Dùng đúng tỉ lệ hiển thị của Windows (125%, 150%, 175%...) không làm tròn, để mỗi điểm ảnh
    # của trang PDF trùng một điểm ảnh thật của màn hình (nét nhất trên màn 2K/4K)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    if send_to_running_instance(files_from_args(sys.argv[1:])):
        sys.exit(0)
    if os.name == "nt":     # để thanh taskbar dùng biểu tượng của phần mềm, không dùng của Python
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ChaoEditor.App")
    icon = logo_icon()
    if icon:
        app.setWindowIcon(icon)
    # Khởi động nhanh: đã đăng nhập thì mở cửa sổ và file ngay, còn kiểm tra quyền sử dụng và
    # tìm bản cập nhật (cần mạng, có thể mất vài giây) chạy song song ở nền.
    deferred = licensing.can_defer()
    if not deferred and not licensing.ensure_licensed(APP_NAME):
        sys.exit(0)
    win = MainWindow()
    win.show()
    win._instance_server = start_instance_server(win)
    for path in files_from_args(sys.argv[1:]):
        win.open_path(path)
    checks = StartupChecks(win, deferred)
    win._startup_checks = checks
    QTimer.singleShot(0, checks.start)
    sys.exit(app.exec())


class StartupChecks(QObject):
    """Kiểm tra quyền sử dụng và bản cập nhật ở luồng nền, rồi xử lý kết quả ở luồng giao diện."""
    finished = Signal(object, object)

    def __init__(self, win, check_license):
        super().__init__(win)
        self.win, self.check_license = win, check_license
        self.finished.connect(self.on_finished)

    def start(self):
        def work():
            verdict = "ok"
            info = None
            try:
                if self.check_license:
                    verdict = licensing.background_check()
            except Exception:  # noqa: BLE001
                verdict = "ok"     # lỗi bất ngờ: không chặn người dùng, lần sau kiểm tra lại
            try:
                if getattr(sys, "frozen", False):
                    info = updater.find_update()
            except Exception:  # noqa: BLE001
                info = None
            self.finished.emit(verdict, info)
        threading.Thread(target=work, daemon=True).start()

    def on_finished(self, verdict, info):
        if self.check_license and not licensing.handle_verdict(APP_NAME, verdict):
            self.quit_app()
            return
        if info and not updater.check_and_update(APP_NAME, info, checked=True):
            self.quit_app()

    def quit_app(self):
        """Thoát (bị chặn / đang cập nhật): vẫn hỏi lưu các file đã sửa."""
        self.win.close()
        if self.win.isVisible():     # người dùng bấm Hủy khi được hỏi lưu: thoát hẳn sau khi lưu xong
            return
        QApplication.instance().quit()


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()  # bắt buộc cho bản .exe (PyInstaller) khi dùng nhiều tiến trình
    main()
