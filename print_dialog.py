"""Hộp thoại in: chọn máy in, phạm vi trang, kiểu xử lý trang và xem trước.

Cách làm: build_sheets() tính vị trí từng trang trên từng tờ giấy (đơn vị point, 1/72 inch),
draw_sheet() vẽ một tờ. Xem trước và in thật dùng chung hai hàm này nên kết quả giống nhau.
"""
import math
import os
import subprocess
from dataclasses import dataclass, field

import pymupdf as fitz
from PySide6.QtCore import QRectF, QSizeF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPageLayout, QPageSize, QPainter, QPen, QPixmap
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QGridLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressDialog, QPushButton,
    QRadioButton, QSlider, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

MM = 72 / 25.4          # point trên mỗi mm
MAX_DPI = 300.0
MAX_PIXELS = 40e6       # giới hạn số pixel một ảnh để không tràn bộ nhớ (khổ lớn)
GRIDS = {2: (2, 1), 4: (2, 2), 6: (3, 2), 9: (3, 3), 16: (4, 4)}


# ================= tính bố cục =================
@dataclass
class Item:
    page: int
    clip: fitz.Rect         # phần trang PDF được in
    dest: tuple             # (x, y, rộng, cao) trên giấy, point
    rotate: bool = False
    border: bool = False


@dataclass
class Sheet:
    landscape: bool
    items: list = field(default_factory=list)
    scale: float = 1.0


@dataclass
class Options:
    mode: str = "scale"             # scale | tile | multi | booklet
    scale_mode: str = "fit"         # none | fit | reduce | custom
    custom: float = 100.0
    tile_scale: float = 100.0
    overlap_mm: float = 5.0
    per_sheet: int = 4
    border: bool = False
    booklet_side: str = "both"      # both | front | back
    orientation: str = "auto"       # auto | portrait | landscape
    auto_rotate: bool = True
    center: bool = True


def _fit(w, h, bw, bh):
    return min(bw / w, bh / h)


def _place(page, clip, scale, box, center, rotate, border=False):
    """Đặt vùng clip của trang vào khung box (x, y, rộng, cao); phần tràn ra ngoài bị cắt bỏ."""
    bx, by, bw, bh = box
    max_w, max_h = (bh, bw) if rotate else (bw, bh)       # kích thước tối đa theo trục của trang
    vw, vh = min(clip.width, max_w / scale), min(clip.height, max_h / scale)
    x0 = clip.x0 + ((clip.width - vw) / 2 if center else 0)
    y0 = clip.y0 + ((clip.height - vh) / 2 if center else 0)
    visible = fitz.Rect(x0, y0, x0 + vw, y0 + vh)
    w, h = (vh * scale, vw * scale) if rotate else (vw * scale, vh * scale)
    x = bx + ((bw - w) / 2 if center else 0)
    y = by + ((bh - h) / 2 if center else 0)
    return Item(page, visible, (x, y, w, h), rotate, border)


def _orientations(opt):
    return {"portrait": [False], "landscape": [True]}.get(opt.orientation, [False, True])


def _scale_sheet(pno, clip, areas, opt):
    w, h = clip.width, clip.height
    if opt.orientation == "auto":
        landscape = w > h
    else:
        landscape = opt.orientation == "landscape"
    box = areas[landscape]
    rotate = False
    if opt.auto_rotate and opt.orientation != "auto":
        rotate = _fit(h, w, box[2], box[3]) > _fit(w, h, box[2], box[3]) + 1e-6
    fit = _fit(h, w, box[2], box[3]) if rotate else _fit(w, h, box[2], box[3])
    scale = {"none": 1.0, "fit": fit, "reduce": min(1.0, fit),
             "custom": opt.custom / 100}[opt.scale_mode]
    return Sheet(landscape, [_place(pno, clip, scale, box, opt.center, rotate)], scale)


def _tile_sheets(pno, clip, areas, opt):
    scale = opt.tile_scale / 100
    overlap = opt.overlap_mm * MM

    def count(length, size):
        if length <= size + 0.5:
            return 1
        return 1 + math.ceil((length - size) / (size - overlap) - 1e-6)

    best = None
    for landscape in _orientations(opt):
        _, _, bw, bh = areas[landscape]
        nx, ny = count(clip.width * scale, bw), count(clip.height * scale, bh)
        if best is None or nx * ny < best[0]:
            best = (nx * ny, landscape, nx, ny)
    _, landscape, nx, ny = best
    bx, by, bw, bh = areas[landscape]
    sheets = []
    for j in range(ny):
        for i in range(nx):
            x0 = clip.x0 + i * (bw - overlap) / scale
            y0 = clip.y0 + j * (bh - overlap) / scale
            part = fitz.Rect(x0, y0, min(clip.x1, x0 + bw / scale), min(clip.y1, y0 + bh / scale))
            dest = (bx, by, part.width * scale, part.height * scale)
            sheets.append(Sheet(landscape, [Item(pno, part, dest)], scale))
    return sheets


def _grid_sheet(pages, clips, areas, opt, cols, rows, landscape):
    """Một tờ gồm nhiều ô. pages có thể chứa None (ô trống)."""
    bx, by, bw, bh = areas[landscape]
    cw, ch, gap = bw / cols, bh / rows, 4
    sheet = Sheet(landscape)
    for k, pno in enumerate(pages):
        if pno is None:
            continue
        clip = clips[pno]
        cell = (bx + (k % cols) * cw + gap / 2, by + (k // cols) * ch + gap / 2, cw - gap, ch - gap)
        upright = _fit(clip.width, clip.height, cell[2], cell[3])
        turned = _fit(clip.height, clip.width, cell[2], cell[3])
        rotate = opt.auto_rotate and turned > upright * 1.15
        scale = turned if rotate else upright
        sheet.items.append(_place(pno, clip, scale, cell, opt.center, rotate, opt.border))
        sheet.scale = scale
    return sheet


def _grid_for(clip, areas, opt):
    """Chọn hướng giấy và cách chia cột/hàng để trang in ra lớn nhất."""
    a, b = GRIDS[opt.per_sheet]
    best = None
    for landscape in _orientations(opt):
        _, _, bw, bh = areas[landscape]
        for cols, rows in {(a, b), (b, a)}:
            s = _fit(clip.width, clip.height, bw / cols, bh / rows)
            if best is None or s > best[0] + 1e-9:
                best = (s, cols, rows, landscape)
    return best[1:]


def booklet_order(pages):
    """Thứ tự gấp sách: danh sách mặt giấy (mặt trước, mặt sau xen kẽ), mỗi mặt (trái, phải)."""
    p = list(pages) + [None] * (-len(pages) % 4)
    n, sides = len(p), []
    for i in range(n // 4):
        sides.append((p[n - 1 - 2 * i], p[2 * i]))
        sides.append((p[2 * i + 1], p[n - 2 - 2 * i]))
    return sides


def build_sheets(pages, clips, areas, opt):
    """pages: chỉ số trang cần in; clips: {trang: vùng in}; areas: {landscape: khung in được}."""
    if not pages:
        return []
    if opt.mode == "scale":
        return [_scale_sheet(p, clips[p], areas, opt) for p in pages]
    if opt.mode == "tile":
        return [s for p in pages for s in _tile_sheets(p, clips[p], areas, opt)]
    if opt.mode == "multi":
        cols, rows, landscape = _grid_for(clips[pages[0]], areas, opt)
        n = cols * rows
        return [_grid_sheet(pages[i:i + n], clips, areas, opt, cols, rows, landscape)
                for i in range(0, len(pages), n)]
    sides = booklet_order(pages)
    if opt.booklet_side != "both":
        sides = sides[0 if opt.booklet_side == "front" else 1::2]
    return [_grid_sheet(list(s), clips, areas, opt, 2, 1, True) for s in sides]


# ================= vẽ =================
def draw_sheet(painter, doc, sheet, k, gray=False, annots=True):
    """Vẽ một tờ. k: số đơn vị thiết bị trên mỗi point."""
    for it in sheet.items:
        x, y, w, h = it.dest
        target = QRectF(x * k, y * k, w * k, h * k)
        long_src = it.clip.height if it.rotate else it.clip.width
        zoom = min(target.width() / long_src, w / long_src * MAX_DPI / 72)
        zoom = min(zoom, (MAX_PIXELS / (it.clip.width * it.clip.height)) ** 0.5)
        matrix = fitz.Matrix(zoom, zoom)
        if it.rotate:
            matrix.prerotate(90)
        pix = doc[it.page].get_pixmap(matrix=matrix, clip=it.clip, alpha=False, annots=annots,
                                      colorspace=fitz.csGRAY if gray else fitz.csRGB)
        fmt = QImage.Format_Grayscale8 if gray else QImage.Format_RGB888
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, fmt).copy()
        painter.drawImage(target, img)
        if it.border:
            painter.setPen(QPen(QColor("#000000"), max(1.0, 0.5 * k)))
            painter.drawRect(target)


def printable_areas(printer):
    """Khổ giấy và vùng in được (point) cho giấy dọc (False) và ngang (True)."""
    sizes, areas = {}, {}
    for landscape in (False, True):
        printer.setPageOrientation(QPageLayout.Landscape if landscape else QPageLayout.Portrait)
        layout = printer.pageLayout()
        full = layout.fullRect(QPageLayout.Point)
        paint = layout.paintRect(QPageLayout.Point)
        sizes[landscape] = (full.width(), full.height())
        areas[landscape] = (paint.x(), paint.y(), paint.width(), paint.height())
    return sizes, areas


def print_sheets(printer, doc, sheets, gray=False, annots=True, copies=1, collate=True, tick=None):
    """In các tờ ra máy in. Trả về False nếu người dùng dừng. Ném RuntimeError nếu không mở được máy."""
    if copies > 1 and printer.supportsMultipleCopies():
        printer.setCopyCount(copies)
        printer.setCollateCopies(collate)
        copies = 1
    if collate:
        order = [s for _ in range(copies) for s in sheets]
    else:
        order = [s for s in sheets for _ in range(copies)]
    orient = lambda s: QPageLayout.Landscape if s.landscape else QPageLayout.Portrait
    printer.setFullPage(True)       # tọa độ tính từ mép giấy
    printer.setPageOrientation(orient(order[0]))
    painter = QPainter()
    if not painter.begin(printer):
        raise RuntimeError("Không mở được máy in.")
    try:
        for n, sheet in enumerate(order):
            if tick and not tick(n, len(order)):
                printer.abort()
                return False
            if n:
                printer.setPageOrientation(orient(sheet))
                printer.newPage()
            draw_sheet(painter, doc, sheet, printer.resolution() / 72, gray, annots)
    finally:
        painter.end()
    return True


# ================= thiết lập trong Thuộc tính máy in =================
def _devmode(win32print, handle):
    """Thiết lập đang lưu cho máy in: của người dùng (9), nếu không có thì mặc định (8, 2)."""
    for level in (9, 8, 2):
        try:
            devmode = win32print.GetPrinter(handle, level)["pDevMode"]
        except Exception:
            continue
        if devmode is not None:
            return devmode
    return None


def driver_duplex(name):
    """In hai mặt trong Thuộc tính máy in: 1 = một mặt, 2 = lật cạnh dài, 3 = lật cạnh ngắn.
    None nếu không đọc được."""
    try:
        import win32print  # pywin32
        handle = win32print.OpenPrinter(name)
    except Exception:
        return None
    try:
        devmode = _devmode(win32print, handle)
        return devmode.Duplex if devmode is not None and devmode.Duplex in (1, 2, 3) else None
    except Exception:
        return None
    finally:
        win32print.ClosePrinter(handle)


def driver_paper(name):
    """Khổ giấy đang đặt trong Thuộc tính (Printing Preferences) của máy in.
    Trả về (tên, rộng mm, cao mm), hoặc None nếu không đọc được."""
    try:
        import win32print  # pywin32
        handle = win32print.OpenPrinter(name)
    except Exception:
        return None
    try:
        devmode = _devmode(win32print, handle)
        if devmode is None:
            return None
        port = win32print.GetPrinter(handle, 2)["pPortName"]
        ids, sizes, names = (win32print.DeviceCapabilities(name, port, c) for c in (2, 3, 16))
        if devmode.PaperSize in ids:
            i = ids.index(devmode.PaperSize)
            return (names[i].split("\0")[0].strip(), sizes[i]["x"] / 10, sizes[i]["y"] / 10)
        if devmode.PaperWidth > 0 and devmode.PaperLength > 0:     # khổ tự đặt (Custom)
            w, h = devmode.PaperWidth / 10, devmode.PaperLength / 10
            return (f"Tự đặt {w:.0f} × {h:.0f} mm", w, h)
        return None
    except Exception:
        return None
    finally:
        win32print.ClosePrinter(handle)


# ================= hộp thoại =================
def _spin(lo, hi, value, suffix):
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(1)
    s.setValue(value)
    s.setSuffix(suffix)
    return s


class PrintDialog(QDialog):
    def __init__(self, parent, doc, current_page, view_rect, parse_pages, title=""):
        super().__init__(parent)
        self.setWindowTitle(f"In: {title}" if title else "In")
        self.resize(1080, 680)
        self.doc = doc
        self.current_page = current_page
        self.view_rect = view_rect          # phần đang nhìn thấy của trang hiện tại
        self.parse_pages = parse_pages
        self.sheets, self.paper_sizes, self.sheet_no = [], {}, 0
        self._paper_cache = {}
        self.timer = QTimer(self)           # gộp nhiều thay đổi liên tiếp trước khi vẽ lại
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.refresh)

        root = QHBoxLayout(self)
        left = QVBoxLayout()
        root.addLayout(left, 3)
        left.addWidget(self._printer_box())
        grid = QGridLayout()
        left.addLayout(grid)
        grid.addWidget(self._range_box(), 0, 0)
        grid.addWidget(self._duplex_box(), 0, 1)
        grid.addWidget(self._handling_box(), 1, 0, 2, 1)
        grid.addWidget(self._orientation_box(), 1, 1)
        grid.addWidget(self._what_box(), 2, 1)
        left.addStretch()
        bottom = QHBoxLayout()
        bottom.addStretch()
        ok = QPushButton("In")
        ok.setDefault(True)
        ok.clicked.connect(self.do_print)
        cancel = QPushButton("Hủy")
        cancel.clicked.connect(self.reject)
        bottom.addWidget(ok)
        bottom.addWidget(cancel)
        left.addLayout(bottom)
        root.addWidget(self._preview_box(), 2)

        self.cb_printer.currentTextChanged.connect(self.on_printer_changed)
        for w in self.findChildren(QComboBox):
            if w is not self.cb_printer:
                w.currentIndexChanged.connect(self.schedule)
        for w in self.findChildren(QCheckBox) + self.findChildren(QRadioButton):
            w.toggled.connect(self.schedule)
        for w in self.findChildren(QDoubleSpinBox):
            w.valueChanged.connect(self.schedule)
        self.ed_pages.textChanged.connect(self.schedule)
        self.on_printer_changed()
        # Theo dõi Thuộc tính máy in: đổi khổ giấy ở đó thì ô Khổ giấy đổi theo
        self.watch = QTimer(self)
        self.watch.timeout.connect(self.sync_driver)
        self.watch.start(1000)

    # ---- các nhóm điều khiển ----
    def _printer_box(self):
        box = QGroupBox("Máy in")
        g = QGridLayout(box)
        self.cb_printer = QComboBox()
        self.cb_printer.addItems(QPrinterInfo.availablePrinterNames())
        default = QPrinterInfo.defaultPrinterName()
        if default:
            self.cb_printer.setCurrentText(default)
        btn = QPushButton("Thuộc tính…")
        btn.setToolTip("Mở thiết lập in của Windows cho máy in này")
        btn.clicked.connect(self.open_properties)
        self.cb_paper = QComboBox()
        g.addWidget(QLabel("Tên:"), 0, 0)
        g.addWidget(self.cb_printer, 0, 1)
        g.addWidget(btn, 0, 2)
        g.addWidget(QLabel("Khổ giấy:"), 1, 0)
        g.addWidget(self.cb_paper, 1, 1)
        row = QHBoxLayout()
        row.addWidget(QLabel("Số bản:"))
        self.sp_copies = QSpinBox()
        self.sp_copies.setRange(1, 999)
        self.ck_collate = QCheckBox("In theo bộ")
        self.ck_collate.setChecked(True)
        self.ck_gray = QCheckBox("In đen trắng")
        for w in (self.sp_copies, self.ck_collate, self.ck_gray):
            row.addWidget(w)
        row.addStretch()
        g.addLayout(row, 2, 0, 1, 3)
        g.setColumnStretch(1, 1)
        return box

    def _range_box(self):
        box = QGroupBox("Phạm vi in")
        v = QVBoxLayout(box)
        self.rb_view = QRadioButton("Vùng đang xem")
        self.rb_current = QRadioButton("Trang hiện tại")
        self.rb_all = QRadioButton(f"Tất cả ({self.doc.page_count} trang)")
        self.rb_pages = QRadioButton("Trang:")
        self.rb_all.setChecked(True)
        for w in (self.rb_view, self.rb_current, self.rb_all):
            v.addWidget(w)
        row = QHBoxLayout()
        row.addWidget(self.rb_pages)
        self.ed_pages = QLineEdit()
        self.ed_pages.setPlaceholderText("Ví dụ: 1,5-9,12")
        self.ed_pages.textEdited.connect(lambda *_: self.rb_pages.setChecked(True))
        row.addWidget(self.ed_pages)
        v.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("Lọc:"))
        self.cb_subset = QComboBox()
        self.cb_subset.addItems(["Mọi trang trong phạm vi", "Chỉ trang lẻ", "Chỉ trang chẵn"])
        row.addWidget(self.cb_subset, 1)
        v.addLayout(row)
        self.ck_reverse = QCheckBox("In ngược thứ tự")
        v.addWidget(self.ck_reverse)
        return box

    def _duplex_box(self):
        box = QGroupBox("Mặt giấy và căn chỉnh")
        v = QVBoxLayout(box)
        self.ck_duplex = QCheckBox("In hai mặt")
        v.addWidget(self.ck_duplex)
        self.rb_long = QRadioButton("Lật theo cạnh dài")
        self.rb_short = QRadioButton("Lật theo cạnh ngắn")
        self.rb_long.setChecked(True)
        grp = QButtonGroup(self)
        for w in (self.rb_long, self.rb_short):
            grp.addButton(w)
            v.addWidget(w)
            w.setEnabled(False)
            self.ck_duplex.toggled.connect(w.setEnabled)
        self.ck_rotate = QCheckBox("Tự xoay trang")
        self.ck_center = QCheckBox("Tự căn giữa")
        self.ck_rotate.setChecked(True)
        self.ck_center.setChecked(True)
        v.addWidget(self.ck_rotate)
        v.addWidget(self.ck_center)
        v.addStretch()
        return box

    def _handling_box(self):
        box = QGroupBox("Xử lý trang")
        v = QVBoxLayout(box)
        tabs = QHBoxLayout()
        self.handling = QStackedWidget()
        self.mode_group = QButtonGroup(self)
        for i, text in enumerate(["Tỷ lệ", "Chia nhiều tờ", "Nhiều trang/tờ", "Đóng sách"]):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setStyleSheet("QPushButton:checked { background:#c9dcf8; border-color:#1a73e8; }")
            self.mode_group.addButton(b, i)
            tabs.addWidget(b)
        self.mode_group.button(0).setChecked(True)
        self.mode_group.idClicked.connect(self.on_mode)
        v.addLayout(tabs)
        v.addWidget(self.handling)

        def page():
            w = QWidget()
            lay = QVBoxLayout(w)
            lay.setContentsMargins(0, 4, 0, 0)
            self.handling.addWidget(w)
            return lay

        def labelled(lay, text, widget):
            row = QHBoxLayout()
            row.addWidget(QLabel(text))
            row.addWidget(widget)
            row.addStretch()
            lay.addLayout(row)

        # tỷ lệ
        lay = page()
        self.rb_none = QRadioButton("Kích thước thật (100%)")
        self.rb_fit = QRadioButton("Vừa lề máy in")
        self.rb_reduce = QRadioButton("Chỉ thu nhỏ trang lớn hơn giấy")
        self.rb_custom = QRadioButton("Tỷ lệ tự chọn:")
        self.rb_fit.setChecked(True)
        for w in (self.rb_none, self.rb_fit, self.rb_reduce):
            lay.addWidget(w)
        row = QHBoxLayout()
        row.addWidget(self.rb_custom)
        self.sp_custom = _spin(1, 1000, 100, " %")
        self.sp_custom.valueChanged.connect(lambda *_: self.rb_custom.setChecked(True))
        row.addWidget(self.sp_custom)
        row.addStretch()
        lay.addLayout(row)
        self.ck_paper_by_page = QCheckBox("Chọn khổ giấy theo kích thước trang")
        lay.addWidget(self.ck_paper_by_page)
        lay.addStretch()
        # chia nhiều tờ
        lay = page()
        self.sp_tile = _spin(10, 800, 100, " %")
        self.sp_overlap = _spin(0, 50, 5, " mm")
        labelled(lay, "Tỷ lệ in:", self.sp_tile)
        labelled(lay, "Phần chồng mép:", self.sp_overlap)
        lay.addStretch()
        # nhiều trang một tờ
        lay = page()
        self.cb_per = QComboBox()
        for n in GRIDS:
            self.cb_per.addItem(f"{n} trang", n)
        self.cb_per.setCurrentIndex(1)
        labelled(lay, "Số trang mỗi tờ:", self.cb_per)
        self.ck_border = QCheckBox("Kẻ khung quanh trang")
        lay.addWidget(self.ck_border)
        lay.addStretch()
        # đóng sách
        lay = page()
        self.cb_side = QComboBox()
        for text, key in [("Cả hai mặt", "both"), ("Chỉ mặt trước", "front"), ("Chỉ mặt sau", "back")]:
            self.cb_side.addItem(text, key)
        labelled(lay, "Mặt in:", self.cb_side)
        lay.addWidget(QLabel("In 2 trang mỗi mặt, xếp thứ tự để gấp đôi thành sách."))
        lay.addStretch()
        return box

    def _orientation_box(self):
        box = QGroupBox("Hướng giấy")
        v = QVBoxLayout(box)
        self.cb_orient = QComboBox()
        for text, key in [("Tự động dọc/ngang", "auto"), ("Dọc", "portrait"), ("Ngang", "landscape")]:
            self.cb_orient.addItem(text, key)
        v.addWidget(self.cb_orient)
        return box

    def _what_box(self):
        box = QGroupBox("Nội dung in")
        v = QVBoxLayout(box)
        self.cb_what = QComboBox()
        self.cb_what.addItems(["Tài liệu và ghi chú", "Chỉ tài liệu"])
        v.addWidget(self.cb_what)
        v.addStretch()
        return box

    def _preview_box(self):
        box = QGroupBox("Xem trước")
        v = QVBoxLayout(box)
        self.lbl_info = QLabel()
        self.lbl_info.setWordWrap(True)
        v.addWidget(self.lbl_info)
        self.lbl_preview = QLabel()
        self.lbl_preview.setAlignment(Qt.AlignCenter)
        self.lbl_preview.setFixedSize(380, 460)
        v.addWidget(self.lbl_preview, 1, Qt.AlignCenter)
        row = QHBoxLayout()
        self.btn_prev = QPushButton("<")
        self.btn_next = QPushButton(">")
        self.slider = QSlider(Qt.Horizontal)
        self.lbl_page = QLabel()
        for b, d in ((self.btn_prev, -1), (self.btn_next, 1)):
            b.setAutoDefault(False)
            b.clicked.connect(lambda *_, d=d: self.slider.setValue(self.slider.value() + d))
        self.slider.valueChanged.connect(self.show_sheet)
        for w in (self.btn_prev, self.slider, self.btn_next, self.lbl_page):
            row.addWidget(w)
        v.addLayout(row)
        return box

    # ---- xử lý ----
    def on_mode(self, i):
        self.handling.setCurrentIndex(i)
        if i == 3 and self.ck_duplex.isEnabled():     # đóng sách cần in hai mặt, lật cạnh ngắn
            self.ck_duplex.setChecked(True)
            self.rb_short.setChecked(True)
        self.schedule()

    def on_printer_changed(self, *_):
        info = QPrinterInfo.printerInfo(self.cb_printer.currentText())
        self.cb_paper.blockSignals(True)
        self.cb_paper.clear()
        sizes = info.supportedPageSizes() or [QPageSize(QPageSize.A4)]
        for s in sizes:
            self.cb_paper.addItem(s.name(), s)
        default = info.defaultPageSize()
        i = self.cb_paper.findText(default.name()) if default.isValid() else -1
        if i < 0:
            i = self.cb_paper.findText("A4")
        self.cb_paper.setCurrentIndex(max(0, i))
        self.cb_paper.blockSignals(False)
        self._driver_paper = self._driver_duplex = None
        self.sync_driver()
        modes = info.supportedDuplexModes()
        can = any(m != QPrinter.DuplexNone for m in modes)
        self.ck_duplex.setEnabled(can)
        if not can:
            self.ck_duplex.setChecked(False)
        self._paper_cache.clear()
        self.schedule()

    def sync_driver(self):
        self.sync_paper()
        self.sync_duplex()

    def sync_duplex(self):
        """Đặt ô In hai mặt theo Thuộc tính máy in; chỉ đổi khi thiết lập đó thay đổi."""
        mode = driver_duplex(self.cb_printer.currentText())
        if mode is None or mode == self._driver_duplex:
            return
        self._driver_duplex = mode
        if not self.ck_duplex.isEnabled():
            return
        self.ck_duplex.setChecked(mode != 1)
        if mode != 1:
            (self.rb_long if mode == 2 else self.rb_short).setChecked(True)

    def sync_paper(self):
        """Chọn khổ giấy theo Thuộc tính máy in. Chỉ đổi khi thiết lập đó thay đổi,
        nên khổ người dùng tự chọn trong hộp thoại vẫn được giữ."""
        paper = driver_paper(self.cb_printer.currentText())
        if paper is not None and paper != self._driver_paper:
            self._driver_paper = paper
            self.select_paper(*paper)

    def select_paper(self, name, width, height):
        """Chọn khổ có cùng tên hoặc cùng kích thước (mm); không có thì thêm vào danh sách."""
        want = sorted((width, height))
        found = self.cb_paper.findText(name)
        for i in range(self.cb_paper.count()):
            if found >= 0:
                break
            size = self.cb_paper.itemData(i).size(QPageSize.Millimeter)
            have = sorted((size.width(), size.height()))
            if abs(have[0] - want[0]) <= 1.5 and abs(have[1] - want[1]) <= 1.5:
                found = i
        if found < 0:
            self.cb_paper.addItem(name, QPageSize(QSizeF(width, height), QPageSize.Millimeter, name))
            found = self.cb_paper.count() - 1
        self.cb_paper.setCurrentIndex(found)
        self._paper_cache.clear()
        self.schedule()

    def open_properties(self):
        name = self.cb_printer.currentText()
        if os.name != "nt" or not name:
            return
        try:
            subprocess.Popen(["rundll32", "printui.dll,PrintUIEntry", "/e", "/n", name])
        except OSError as e:
            QMessageBox.critical(self, "In", f"Không mở được thiết lập máy in:\n{e}")
        self._paper_cache.clear()

    def schedule(self, *_):
        self.timer.start(150)

    def selected_pages(self):
        n = self.doc.page_count
        if self.rb_view.isChecked() or self.rb_current.isChecked():
            pages = [self.current_page]
        elif self.rb_all.isChecked():
            pages = list(range(n))
        else:
            pages = self.parse_pages(self.ed_pages.text(), n)
        subset = self.cb_subset.currentIndex()
        if subset:      # 1 = trang lẻ, 2 = trang chẵn (đếm từ 1)
            pages = [p for p in pages if (p + 1) % 2 == (1 if subset == 1 else 0)]
        if self.ck_reverse.isChecked():
            pages.reverse()
        return pages

    def options(self):
        scale_mode = next(k for k, w in (("none", self.rb_none), ("fit", self.rb_fit),
                                         ("reduce", self.rb_reduce), ("custom", self.rb_custom))
                          if w.isChecked())
        return Options(
            mode=("scale", "tile", "multi", "booklet")[self.mode_group.checkedId()],
            scale_mode=scale_mode, custom=self.sp_custom.value(),
            tile_scale=self.sp_tile.value(), overlap_mm=self.sp_overlap.value(),
            per_sheet=self.cb_per.currentData(), border=self.ck_border.isChecked(),
            booklet_side=self.cb_side.currentData(), orientation=self.cb_orient.currentData(),
            auto_rotate=self.ck_rotate.isChecked(), center=self.ck_center.isChecked())

    def make_printer(self, page_size):
        info = QPrinterInfo.printerInfo(self.cb_printer.currentText())
        printer = QPrinter(info, QPrinter.HighResolution) if not info.isNull() \
            else QPrinter(QPrinter.HighResolution)
        printer.setPageSize(page_size)
        return printer

    def paper_for_page(self, clip):
        """Khổ giấy nhỏ nhất chứa được trang; không khổ nào đủ thì lấy khổ lớn nhất."""
        sizes = [self.cb_paper.itemData(i) for i in range(self.cb_paper.count())]
        short, long = sorted((clip.width, clip.height))

        def dims(s):
            return sorted((s.sizePoints().width(), s.sizePoints().height()))

        area = lambda s: dims(s)[0] * dims(s)[1]
        fits = [s for s in sizes if dims(s)[0] >= short - 3 and dims(s)[1] >= long - 3]
        return min(fits, key=area) if fits else max(sizes, key=area)

    def layout_job(self):
        """Trả về (khổ giấy, kích thước tờ, danh sách tờ)."""
        pages = self.selected_pages()
        opt = self.options()
        clips = {p: self.doc[p].rect for p in pages}
        if self.rb_view.isChecked() and pages:
            clips[pages[0]] = self.view_rect
        paper = self.cb_paper.currentData()
        if opt.mode == "scale" and self.ck_paper_by_page.isChecked() and pages:
            paper = self.paper_for_page(clips[pages[0]])
        key = paper.name()
        if key not in self._paper_cache:
            self._paper_cache[key] = printable_areas(self.make_printer(paper))
        sizes, areas = self._paper_cache[key]
        return paper, sizes, build_sheets(pages, clips, areas, opt)

    def refresh(self):
        self.timer.stop()
        self.paper, self.paper_sizes, self.sheets = self.layout_job()
        n = len(self.sheets)
        self.slider.blockSignals(True)
        self.slider.setRange(0, max(0, n - 1))
        self.slider.blockSignals(False)
        self.show_sheet()

    def show_sheet(self, *_):
        n = len(self.sheets)
        if not n:
            self.lbl_preview.setPixmap(QPixmap())
            self.lbl_preview.setText("Không có trang nào để in.")
            self.lbl_info.setText("")
            self.lbl_page.setText("Tờ 0 / 0")
            return
        i = min(self.slider.value(), n - 1)
        sheet = self.sheets[i]
        pw, ph = self.paper_sizes[sheet.landscape]
        k = min((self.lbl_preview.width() - 4) / pw, (self.lbl_preview.height() - 4) / ph)
        pix = QPixmap(max(1, int(pw * k)), max(1, int(ph * k)))
        pix.fill(Qt.white)
        p = QPainter(pix)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        draw_sheet(p, self.doc, sheet, k, self.ck_gray.isChecked(), self.cb_what.currentIndex() == 0)
        p.setPen(QPen(QColor("#666666"), 1))
        p.drawRect(0, 0, pix.width() - 1, pix.height() - 1)
        p.end()
        self.lbl_preview.setPixmap(pix)
        info = f"Thu phóng: {sheet.scale * 100:.1f}%\nGiấy: {self.paper.name()} " \
               f"({pw / MM:.0f} × {ph / MM:.0f} mm)"
        if sheet.items:
            r = self.doc[sheet.items[0].page].rect
            info += f"\nTrang {sheet.items[0].page + 1}: {r.width / MM:.0f} × {r.height / MM:.0f} mm"
        self.lbl_info.setText(info)
        self.lbl_page.setText(f"Tờ {i + 1} / {n}")

    def do_print(self):
        if not self.cb_printer.currentText():
            QMessageBox.warning(self, "In", "Máy tính chưa có máy in nào.")
            return
        self._paper_cache.clear()
        self.refresh()
        if not self.sheets:
            QMessageBox.warning(self, "In", "Không có trang nào để in. Hãy kiểm tra phạm vi trang.")
            return
        printer = self.make_printer(self.paper)
        printer.setColorMode(QPrinter.GrayScale if self.ck_gray.isChecked() else QPrinter.Color)
        if not self.ck_duplex.isChecked():
            printer.setDuplex(QPrinter.DuplexNone)
        else:
            printer.setDuplex(QPrinter.DuplexLongSide if self.rb_long.isChecked()
                              else QPrinter.DuplexShortSide)
        bar = QProgressDialog("Đang gửi tới máy in…", "Dừng", 0, 0, self)
        bar.setWindowModality(Qt.WindowModal)
        bar.setMinimumDuration(500)

        def tick(n, total):
            bar.setMaximum(total)
            bar.setValue(n)
            bar.setLabelText(f"Đang in tờ {n + 1} / {total}…")
            QApplication.processEvents()
            return not bar.wasCanceled()

        try:
            done = print_sheets(printer, self.doc, self.sheets, self.ck_gray.isChecked(),
                                self.cb_what.currentIndex() == 0, self.sp_copies.value(),
                                self.ck_collate.isChecked(), tick)
        except Exception as e:
            bar.close()
            QMessageBox.critical(self, "In", f"Lỗi khi in:\n{e}")
            return
        bar.close()
        if done:
            self.sent = len(self.sheets)
            self.accept()
