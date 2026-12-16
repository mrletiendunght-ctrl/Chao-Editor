"""Đánh dấu chữ, hình vẽ, chèn ảnh, và các biểu tượng cho thanh công cụ.

Mọi tọa độ nhận vào là tọa độ hiển thị (đã tính trang xoay); hàm tự đổi về tọa độ gốc của trang.
"""
import pymupdf as fitz
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QIconEngine, QPainter, QPainterPath, QPen, QPixmap


DARK = False   # nền tối: đổi màu nét chữ / viền icon cho dễ nhìn (theme.py đặt giá trị này)


def _ink():
    return "#e8eaed" if DARK else "#263238"


def _edge():
    return "#b0bec5" if DARK else "#546e7a"


# Các loại công cụ
MARKUP_MODES = ("hl", "ul", "so")                 # tô sáng, gạch chân, gạch ngang chữ
SHAPE_MODES = ("rect", "oval", "arrow", "cloud")  # khung, elip, mũi tên, đám mây
PLACE_MODES = ("image",)                          # đặt ảnh
COLOR_MODES = MARKUP_MODES + SHAPE_MODES

DEFAULT_COLORS = {
    "hl": (1.0, 0.86, 0.0), "ul": (0.0, 0.35, 0.85), "so": (0.85, 0.1, 0.1),
    "rect": (0.85, 0.1, 0.1), "oval": (0.85, 0.1, 0.1), "arrow": (0.85, 0.1, 0.1), "cloud": (0.1, 0.3, 0.85),
}


# ================= tô sáng / gạch chân / gạch ngang =================
def text_quads(page, rect):
    """Khung từng dòng chữ nằm trong vùng rect (tọa độ hiển thị), theo tọa độ gốc của trang."""
    ru = rect * page.derotation_matrix
    lines = {}
    for w in page.get_text("words"):
        wr = fitz.Rect(w[:4])
        inter = wr & ru
        # Chỉ lấy từ bị vùng chọn phủ đáng kể (tránh dính dòng trên / dưới khi kéo hơi lệch)
        if inter.is_empty or inter.height < wr.height * 0.4 or inter.width < wr.width * 0.3:
            continue
        key = (w[5], w[6])
        lines[key] = lines[key] | wr if key in lines else wr
    return [r.quad for r in lines.values()]


def markup_on(page, quads, kind, color):
    add = {"hl": page.add_highlight_annot, "ul": page.add_underline_annot,
           "so": page.add_strikeout_annot}[kind]
    a = add(quads=quads)
    a.set_colors(stroke=color)
    a.update()


# ================= hình vẽ =================
def shape_on(page, kind, p1, p2, color, width=1.5):
    """Vẽ khung / elip / mũi tên / đám mây từ p1 tới p2 (tọa độ hiển thị) dưới dạng chú thích PDF."""
    m = page.derotation_matrix
    a, b = fitz.Point(p1) * m, fitz.Point(p2) * m
    if kind == "arrow":
        an = page.add_line_annot(a, b)
        an.set_line_ends(fitz.PDF_ANNOT_LE_NONE, fitz.PDF_ANNOT_LE_OPEN_ARROW)
    else:
        r = fitz.Rect(a, b).normalize()
        an = page.add_circle_annot(r) if kind == "oval" else page.add_rect_annot(r)
        if kind == "cloud":
            an.set_border(width=width, clouds=1)
    an.set_colors(stroke=color)
    if kind != "cloud":
        an.set_border(width=width)
    an.update()


# ================= ảnh =================
def image_size(data):
    """Kích thước (rộng, cao) điểm ảnh của ảnh."""
    pix = fitz.Pixmap(data)
    return pix.width, pix.height


def place_on(page, rect, item):
    """Đặt ảnh (item kind 'image') hoặc trang PDF nhỏ (kind 'pdf') vào vùng rect (tọa độ hiển thị)."""
    r = fitz.Rect(rect) * page.derotation_matrix
    if item["kind"] == "pdf":
        page.show_pdf_page(r, item["doc"], 0, rotate=page.rotation)
    else:
        page.insert_image(r, stream=item["data"], rotate=page.rotation)


# ================= biểu tượng thanh công cụ =================
def _rgb(c):
    return QColor.fromRgbF(*c) if isinstance(c, tuple) else QColor(c)


class _VectorIcon(QIconEngine):
    """Icon vẽ bằng nét vector đúng kích thước điểm ảnh thật của màn hình (125%, 150%, 4K...),
    nên luôn sắc nét, không bị nhòe do phóng ảnh nhỏ."""

    def __init__(self, kind, color=None):
        super().__init__()
        self.kind, self.color = kind, color

    def clone(self):
        return _VectorIcon(self.kind, self.color)

    def paint(self, painter, rect, mode, state):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        if mode == QIcon.Mode.Disabled:
            painter.setOpacity(0.35)
        side = min(rect.width(), rect.height())
        painter.translate(rect.x() + (rect.width() - side) / 2, rect.y() + (rect.height() - side) / 2)
        painter.scale(side / 64, side / 64)
        _paint_icon(painter, self.kind, self.color)
        painter.restore()

    def pixmap(self, size, mode, state):
        pm = QPixmap(size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        self.paint(p, QRect(QPoint(0, 0), size), mode, state)
        p.end()
        return pm

    def scaledPixmap(self, size, mode, state, scale):
        pm = self.pixmap(QSize(round(size.width() * scale), round(size.height() * scale)), mode, state)
        pm.setDevicePixelRatio(scale)
        return pm


def tool_icon(kind, color=None):
    """Biểu tượng dễ nhận ra cho từng công cụ (vẽ vector, không cần file ảnh)."""
    return QIcon(_VectorIcon(kind, color))


def _paint_icon(p, kind, color=None):
    """Vẽ icon trong khung 64 × 64 đơn vị."""
    S = 64
    red, blue, dark = QColor("#d32f2f"), QColor("#5b9bff" if DARK else "#1a5fd0"), QColor(_ink())

    def pen(c, w=5, style=Qt.SolidLine):
        q = QPen(c, w, style)
        q.setCapStyle(Qt.RoundCap)
        q.setJoinStyle(Qt.RoundJoin)
        return q

    def letters(text, c=dark, size=30, rect=QRectF(0, 0, S, S)):
        f = QFont("Arial", 1)
        f.setPixelSize(size)
        f.setBold(True)
        p.setFont(f)
        p.setPen(c)
        p.drawText(rect, Qt.AlignCenter, text)

    if kind == "hl":
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 214, 0, 235))
        p.drawRoundedRect(QRectF(4, 30, 56, 24), 4, 4)
        letters("ab", dark, 34, QRectF(0, 6, S, 48))
    elif kind == "ul":
        letters("U", dark, 40, QRectF(0, 0, S, 50))
        p.setPen(pen(blue, 6))
        p.drawLine(QPointF(12, 56), QPointF(52, 56))
    elif kind == "so":
        letters("S", dark, 42, QRectF(0, 2, S, S))
        p.setPen(pen(red, 6))
        p.drawLine(QPointF(8, 34), QPointF(56, 34))
    elif kind == "rect":
        p.setPen(pen(red, 5))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(8, 14, 48, 36), 3, 3)
    elif kind == "oval":
        p.setPen(pen(red, 5))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(6, 14, 52, 36))
    elif kind == "arrow":
        p.setPen(pen(red, 6))
        p.drawLine(QPointF(10, 54), QPointF(52, 12))
        p.drawLine(QPointF(52, 12), QPointF(32, 14))
        p.drawLine(QPointF(52, 12), QPointF(50, 32))
    elif kind == "cloud":
        path = QPainterPath()
        for cx, cy, r in ((18, 38, 12), (32, 27, 15), (47, 36, 12), (25, 45, 10), (40, 45, 10)):
            e = QPainterPath()
            e.addEllipse(QPointF(cx, cy), r, r)
            path = path.united(e)     # gộp các vòng tròn thành một viền đám mây
        p.setPen(pen(blue, 4.5))
        p.setBrush(QColor(220, 232, 255))
        p.drawPath(path)
    elif kind == "color":
        p.setPen(pen(QColor("#90a4ae"), 3))
        p.setBrush(_rgb(color or (0.85, 0.1, 0.1)))
        p.drawEllipse(QRectF(10, 10, 44, 44))
    elif kind == "image":
        p.setPen(pen(QColor("#546e7a"), 4))
        p.setBrush(QColor("#e3f2fd"))
        p.drawRoundedRect(QRectF(5, 10, 54, 44), 4, 4)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#fbc02d"))
        p.drawEllipse(QRectF(38, 16, 12, 12))         # mặt trời
        p.setBrush(QColor("#43a047"))
        m = QPainterPath()
        m.moveTo(8, 52)
        m.lineTo(24, 28)
        m.lineTo(36, 44)
        m.lineTo(44, 36)
        m.lineTo(57, 52)
        m.closeSubpath()
        p.drawPath(m)
    elif kind == "theme":
        path = QPainterPath()
        path.addEllipse(QRectF(4, 8, 56, 48))
        hole = QPainterPath()
        hole.addEllipse(QRectF(38, 34, 13, 11))
        p.setPen(pen(QColor("#8d6e63"), 3))
        p.setBrush(QColor("#ffe0b2"))
        p.drawPath(path.subtracted(hole))
        p.setPen(Qt.NoPen)
        for cx, cy, c in ((18, 22, "#e53935"), (32, 17, "#fdd835"), (46, 22, "#43a047"),
                          (15, 37, "#1e88e5"), (25, 47, "#8e24aa")):
            p.setBrush(QColor(c))
            p.drawEllipse(QPointF(cx, cy), 6, 6)
    elif kind.startswith("lay_") or kind.startswith("split"):
        _layout_icon(p, kind)
    else:
        _action_icon(p, kind)


def _layout_icon(p, kind):
    """Biểu tượng bố cục trang: các tờ giấy nhỏ xếp theo kiểu xem."""
    edge, fill, blue = QColor(_edge() if DARK else "#455a64"), QColor("#ffffff"), QColor("#1a73e8")

    def sheet(x, y, w, h, hot=False):
        q = QPen(blue if hot else edge, 3.5)
        q.setJoinStyle(Qt.RoundJoin)
        p.setPen(q)
        p.setBrush(QColor("#e3f0ff") if hot else fill)
        p.drawRoundedRect(QRectF(x, y, w, h), 2, 2)
        p.setPen(QPen(QColor("#b0bec5"), 2.5))
        for k in range(1, 4):
            ly = y + h * k / 4.6
            if ly < y + h - 4 and w > 10:
                p.drawLine(QPointF(x + 4, ly), QPointF(x + w - 4, ly))

    if kind == "lay_single":
        sheet(16, 6, 32, 52, True)
    elif kind == "lay_cont":
        sheet(18, 2, 28, 28, True)
        sheet(18, 34, 28, 28)
    elif kind == "lay_facing":
        sheet(4, 10, 26, 44, True)
        sheet(34, 10, 26, 44)
    elif kind == "lay_cfacing":
        for x in (6, 34):
            for y in (2, 34):
                sheet(x, y, 24, 28, (x, y) == (6, 2))
    elif kind == "lay_cover":
        sheet(34, 2, 24, 28, True)
        sheet(6, 34, 24, 28)
        sheet(34, 34, 24, 28)
    elif kind.startswith("split"):
        q = QPen(edge, 4)
        q.setJoinStyle(Qt.RoundJoin)
        p.setPen(q)
        p.setBrush(fill)
        p.drawRoundedRect(QRectF(5, 8, 54, 48), 4, 4)
        p.setPen(QPen(blue, 4))
        if kind == "split_v":
            p.drawLine(QPointF(32, 10), QPointF(32, 54))
        else:
            p.drawLine(QPointF(7, 32), QPointF(57, 32))


# ================= biểu tượng hàng công cụ thứ nhất (tệp, sửa, trang) =================
def _action_icon(p, kind):
    """Biểu tượng nhiều màu, nét đậm, dễ phân biệt cho các lệnh tệp / sửa / trang."""
    def C(h):
        return QColor(h)

    def pen(c, w=4.0):
        q = QPen(C(c) if isinstance(c, str) else c, w)
        q.setCapStyle(Qt.RoundCap)
        q.setJoinStyle(Qt.RoundJoin)
        return q

    def sheet(x, y, w, h, color="#ffffff", edge=None, lines=True):
        """Tờ giấy có góc gấp."""
        f = 11
        edge = _edge() if edge in (None, "#546e7a") else edge
        path = QPainterPath()
        path.moveTo(x, y)
        path.lineTo(x + w - f, y)
        path.lineTo(x + w, y + f)
        path.lineTo(x + w, y + h)
        path.lineTo(x, y + h)
        path.closeSubpath()
        p.setPen(pen(edge, 3))
        p.setBrush(C(color))
        p.drawPath(path)
        fold = QPainterPath()
        fold.moveTo(x + w - f, y)
        fold.lineTo(x + w - f, y + f)
        fold.lineTo(x + w, y + f)
        p.drawPath(fold)
        if lines:
            p.setPen(pen("#b0bec5", 2.5))
            for k in range(3):
                ly = y + 18 + k * 8
                if ly < y + h - 5:
                    p.drawLine(QPointF(x + 6, ly), QPointF(x + w - 7, ly))

    def badge(cx, cy, r, color, sym):
        """Huy hiệu tròn màu có ký hiệu trắng (+, −, ↓, ✓...)."""
        p.setPen(pen("#ffffff", 3))
        p.setBrush(C(color))
        p.drawEllipse(QPointF(cx, cy), r, r)
        p.setPen(pen("#ffffff", 4))
        k = r * 0.5
        if sym in "+-":
            p.drawLine(QPointF(cx - k, cy), QPointF(cx + k, cy))
            if sym == "+":
                p.drawLine(QPointF(cx, cy - k), QPointF(cx, cy + k))
        elif sym == "x":
            p.drawLine(QPointF(cx - k, cy - k), QPointF(cx + k, cy + k))
            p.drawLine(QPointF(cx - k, cy + k), QPointF(cx + k, cy - k))
        elif sym in ("down", "up", "right"):
            if sym == "right":
                p.drawLine(QPointF(cx - k, cy), QPointF(cx + k, cy))
                p.drawLine(QPointF(cx + k, cy), QPointF(cx, cy - k))
                p.drawLine(QPointF(cx + k, cy), QPointF(cx, cy + k))
            else:
                d = 1 if sym == "down" else -1
                p.drawLine(QPointF(cx, cy - k * d), QPointF(cx, cy + k * d))
                p.drawLine(QPointF(cx, cy + k * d), QPointF(cx - k, cy))
                p.drawLine(QPointF(cx, cy + k * d), QPointF(cx + k, cy))

    def arrow(a, b, color, w=6, head=11):
        p.setPen(pen(color, w))
        p.drawLine(a, b)
        dx, dy = b.x() - a.x(), b.y() - a.y()
        n = max((dx * dx + dy * dy) ** 0.5, 1)
        ux, uy = dx / n, dy / n
        for s in (1, -1):
            p.drawLine(b, QPointF(b.x() - head * ux + head * 0.7 * s * uy, b.y() - head * uy - head * 0.7 * s * ux))

    def letters(text, color, size, rect, bold=True, family="Arial"):
        f = QFont(family, 1)
        f.setPixelSize(size)
        f.setBold(bold)
        p.setFont(f)
        p.setPen(C(color))
        p.drawText(rect, Qt.AlignCenter, text)

    if kind == "open":
        p.setPen(pen("#c77c02", 3))
        p.setBrush(C("#ffb300"))
        p.drawRoundedRect(QRectF(4, 14, 50, 40), 4, 4)
        p.drawRoundedRect(QRectF(4, 9, 22, 10), 3, 3)
        p.setBrush(C("#ffd54f"))
        front = QPainterPath()
        front.moveTo(12, 26)
        front.lineTo(60, 26)
        front.lineTo(52, 54)
        front.lineTo(4, 54)
        front.closeSubpath()
        p.drawPath(front)
    elif kind in ("save", "save_as"):
        p.setPen(pen("#0d47a1", 3))
        p.setBrush(C("#1e88e5"))
        p.drawRoundedRect(QRectF(6, 6, 50, 52), 6, 6)
        p.setBrush(C("#e3f2fd"))
        p.drawRect(QRectF(15, 6, 30, 18))
        p.setBrush(C("#ffffff"))
        p.drawRoundedRect(QRectF(14, 34, 34, 24), 3, 3)
        p.setPen(Qt.NoPen)
        p.setBrush(C("#0d47a1"))
        p.drawRect(QRectF(34, 9, 7, 12))
        if kind == "save_as":
            p.setPen(pen("#ffffff", 2.5))
            p.setBrush(C("#fb8c00"))
            path = QPainterPath()
            path.moveTo(40, 58)
            path.lineTo(42, 48)
            path.lineTo(58, 32)
            path.lineTo(64, 38)
            path.lineTo(48, 54)
            path.closeSubpath()
            p.drawPath(path)
    elif kind == "export":
        sheet(4, 6, 34, 48, "#ffffff", "#546e7a")
        p.setPen(Qt.NoPen)
        p.setBrush(C("#e53935"))
        p.drawRoundedRect(QRectF(26, 30, 34, 22), 4, 4)
        letters("PDF", "#ffffff", 14, QRectF(26, 30, 34, 22))
        arrow(QPointF(12, 46), QPointF(24, 34), "#43a047", 4, 7)
    elif kind == "merge":
        sheet(2, 4, 30, 42, "#e3f2fd", "#1e88e5")
        sheet(30, 4, 30, 42, "#fce4ec", "#d81b60")
        badge(32, 48, 13, "#43a047", "+")
    elif kind == "undo":
        p.setPen(pen("#6a1b9a", 7))
        p.setBrush(Qt.NoBrush)
        path = QPainterPath()
        path.moveTo(16, 26)
        path.cubicTo(30, 12, 58, 16, 56, 38)
        path.cubicTo(55, 50, 44, 56, 34, 56)
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(C("#8e24aa"))
        head = QPainterPath()
        head.moveTo(4, 28)
        head.lineTo(24, 12)
        head.lineTo(26, 36)
        head.closeSubpath()
        p.drawPath(head)
    elif kind == "select":
        p.setPen(pen("#1a73e8", 3.5))
        p.setBrush(QColor(26, 115, 232, 40))
        dash = p.pen()
        dash.setStyle(Qt.DashLine)
        p.setPen(dash)
        p.drawRect(QRectF(6, 6, 44, 36))
        p.setPen(pen("#263238", 2.5))
        p.setBrush(C("#ffffff"))
        cur = QPainterPath()
        cur.moveTo(34, 28)
        cur.lineTo(34, 60)
        cur.lineTo(42, 52)
        cur.lineTo(48, 62)
        cur.lineTo(53, 59)
        cur.lineTo(47, 50)
        cur.lineTo(58, 49)
        cur.closeSubpath()
        p.drawPath(cur)
    elif kind == "copy":
        sheet(4, 4, 32, 42, "#e3f2fd", "#1e88e5")
        sheet(26, 18, 32, 42, "#ffffff", "#0d47a1")
    elif kind == "cut":
        p.setPen(pen(_edge(), 5))
        p.drawLine(QPointF(18, 6), QPointF(40, 42))
        p.drawLine(QPointF(46, 6), QPointF(24, 42))
        p.setPen(pen("#e53935", 5))
        p.setBrush(C("#ffebee"))
        p.drawEllipse(QPointF(18, 50), 9, 9)
        p.drawEllipse(QPointF(46, 50), 9, 9)
    elif kind == "paste":
        p.setPen(pen("#6d4c41", 3))
        p.setBrush(C("#a1887f"))
        p.drawRoundedRect(QRectF(6, 10, 40, 50), 5, 5)
        p.setBrush(C("#ffca28"))
        p.drawRoundedRect(QRectF(16, 4, 20, 12), 3, 3)
        sheet(26, 22, 32, 38, "#ffffff", "#1e88e5")
    elif kind == "tsel":   # xóa chữ: chữ Aa có gạch xóa + cục tẩy
        letters("Ab", _ink(), 30, QRectF(0, 4, 44, 36))
        p.setPen(Qt.NoPen)
        p.save()
        p.translate(42, 46)
        p.rotate(-35)
        p.setBrush(C("#ec407a"))
        p.drawRoundedRect(QRectF(-16, -9, 22, 18), 3, 3)
        p.setBrush(C("#90caf9"))
        p.drawRoundedRect(QRectF(4, -9, 14, 18), 3, 3)
        p.restore()
        p.setPen(pen("#e53935", 4))
        p.drawLine(QPointF(4, 24), QPointF(40, 24))
    elif kind == "text":   # chèn chữ: chữ T + dấu cộng
        p.setPen(Qt.NoPen)
        p.setBrush(C("#1e88e5"))
        p.drawRoundedRect(QRectF(6, 6, 40, 9), 2, 2)
        p.drawRoundedRect(QRectF(21, 6, 10, 46), 2, 2)
        badge(48, 46, 12, "#43a047", "+")
    elif kind == "replace":
        p.setPen(pen("#1e88e5", 4))
        p.setBrush(C("#e3f2fd"))
        p.drawRoundedRect(QRectF(3, 4, 26, 22), 4, 4)
        letters("A", "#1e88e5", 18, QRectF(3, 4, 26, 22))
        p.setPen(pen("#43a047", 4))
        p.setBrush(C("#e8f5e9"))
        p.drawRoundedRect(QRectF(35, 38, 26, 22), 4, 4)
        letters("B", "#2e7d32", 18, QRectF(35, 38, 26, 22))
        arrow(QPointF(30, 16), QPointF(50, 32), "#fb8c00", 5, 8)
        arrow(QPointF(34, 48), QPointF(14, 32), "#fb8c00", 5, 8)
    elif kind == "insert_pdf":
        sheet(6, 4, 38, 52, "#ffffff", "#546e7a")
        badge(46, 44, 14, "#43a047", "+")
    elif kind == "delete_page":
        sheet(6, 4, 38, 52, "#ffffff", "#546e7a")
        badge(46, 44, 14, "#e53935", "x")
    elif kind == "extract":
        sheet(4, 4, 34, 48, "#ffffff", "#546e7a")
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 179, 0, 120))
        p.drawRect(QRectF(8, 20, 26, 14))
        badge(46, 44, 14, "#1e88e5", "right")
    elif kind == "tach_pdf":
        sheet(2, 8, 26, 36, "#e3f2fd", "#1e88e5", False)
        sheet(36, 8, 26, 36, "#fff3e0", "#fb8c00", False)
        p.setPen(pen("#e53935", 3.5))
        q = p.pen()
        q.setStyle(Qt.DashLine)
        p.setPen(q)
        p.drawLine(QPointF(32, 2), QPointF(32, 62))
        arrow(QPointF(24, 54), QPointF(8, 54), "#43a047", 4, 6)
        arrow(QPointF(40, 54), QPointF(56, 54), "#43a047", 4, 6)
    elif kind == "rotate":
        sheet(14, 14, 30, 40, "#ffffff", "#546e7a", False)
        p.setPen(pen("#00897b", 6))
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(6, 4, 50, 50), 100 * 16, -150 * 16)
        p.setPen(Qt.NoPen)
        p.setBrush(C("#00897b"))
        head = QPainterPath()
        head.moveTo(46, 44)
        head.lineTo(62, 42)
        head.lineTo(52, 58)
        head.closeSubpath()
        p.drawPath(head)
    elif kind == "reorder":
        sheet(2, 4, 26, 34, "#e3f2fd", "#1e88e5")
        sheet(20, 24, 26, 34, "#fff3e0", "#fb8c00")
        arrow(QPointF(56, 32), QPointF(56, 4), "#7e57c2", 4, 7)
        arrow(QPointF(56, 32), QPointF(56, 60), "#7e57c2", 4, 7)
    elif kind in ("page_up", "page_down"):
        sheet(4, 6, 34, 48, "#ffffff", "#546e7a")
        badge(46, 44 if kind == "page_down" else 20, 14, "#7e57c2", "down" if kind == "page_down" else "up")
