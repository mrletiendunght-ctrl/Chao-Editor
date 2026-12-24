"""Trang Bắt đầu: danh sách file đã mở bên trái, bốn thẻ chức năng chính bên phải."""
import json
import math
import os

from PySide6.QtCore import QPointF, QRectF, QSettings, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QMenu, QMessageBox, QPushButton, QToolButton, QVBoxLayout, QWidget,
)

RECENT_LIMIT = 30
LAST_VIEW_LIMIT = 300     # số file được ghi nhớ chỗ đang xem
APP_DIR = os.path.dirname(os.path.abspath(__file__))


def logo_icon():
    """Logo phần mềm: file logo.ico hoặc logo.png đặt cùng thư mục. Không có thì trả về None."""
    for name in ("logo.ico", "logo.png", "logo.jpg"):
        path = os.path.join(APP_DIR, name)
        if os.path.exists(path):
            icon = QIcon(path)
            if not icon.pixmap(64, 64).isNull():
                return icon
    return None


# ================= danh sách file đã mở =================
def app_settings():
    return QSettings("ChaoEditor", "ChaoEditor")


def recent_files():
    value = app_settings().value("recent", [])
    if isinstance(value, str):      # Qt trả về chuỗi khi danh sách chỉ có một phần tử
        value = [value]
    return [p for p in (value or []) if p]


def _store(paths):
    s = app_settings()
    s.setValue("recent", paths[:RECENT_LIMIT])
    s.sync()


def _key(path):
    return os.path.normcase(os.path.abspath(path))


def add_recent(path):
    path = os.path.abspath(path)
    _store([path] + [p for p in recent_files() if _key(p) != _key(path)])


def remove_recent(path):
    _store([p for p in recent_files() if _key(p) != _key(path)])
    views = _last_views()
    if views.pop(_key(path), None) is not None:
        _store_last_views(views)


def clear_recent():
    _store([])
    _store_last_views({})


# ================= chỗ đang xem của từng file =================
def _last_views():
    """{file: [trang, zoom, x, y]}, file xem gần nhất nằm cuối."""
    try:
        value = json.loads(app_settings().value("last_views", "") or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _store_last_views(views):
    s = app_settings()
    s.setValue("last_views", json.dumps(dict(list(views.items())[-LAST_VIEW_LIMIT:]), ensure_ascii=False))
    s.sync()


def last_view(path):
    """[chỉ số trang (từ 0), zoom %, x, y] khi đóng file lần trước; None nếu chưa có.
    x, y: góc trên trái của khung nhìn so với góc trang, theo đơn vị điểm PDF."""
    v = _last_views().get(_key(path))
    if (isinstance(v, list) and len(v) == 4 and all(type(n) in (int, float) and math.isfinite(n) for n in v)
            and isinstance(v[0], int) and v[0] >= 0):
        return v
    return None


def remember_views(items):
    """Ghi nhớ chỗ đang xem. items: danh sách (đường dẫn, [trang, zoom, x, y])."""
    old = _last_views()
    views = dict(old)
    for path, state in items:
        key = _key(path)
        if views.get(key) != state:
            views.pop(key, None)       # đưa xuống cuối: file vừa xem được giữ lâu nhất
            views[key] = state
    if views != old:
        _store_last_views(views)


# ================= giao diện sáng / tối =================
DARK = False   # đổi bằng StartPage.apply_theme


def _sheet_css(dark, accent):
    """Kiểu chữ / nền của trang Bắt đầu theo chế độ sáng hoặc tối."""
    if dark:
        bg, panel, border, text, sub, hover = "#1b1d21", "#25282d", "#3a3f47", "#e8eaed", "#9aa3ae", "#33373e"
    else:
        bg, panel, border, text, sub, hover = "#eceef2", "#ffffff", "#dde1e8", "#1f2733", "#6b7482", "#e3ecfb"
    return f"""
QWidget#startpage {{ background:{bg}; }}
QLabel#sp_title {{ font-size:28px; font-weight:bold; color:{text}; padding-left:8px; }}
QLabel#sp_hint {{ font-size:13px; color:{sub}; padding-left:8px; }}
QFrame#recent {{ background:{panel}; border:1px solid {border}; border-radius:10px; }}
QLabel#sp_head {{ font-size:15px; font-weight:bold; color:#d9531e; padding:2px 6px; }}
QPushButton#sp_flat {{ text-align:left; border:none; background:transparent; padding:7px 8px; color:{text}; }}
QPushButton#sp_flat:hover {{ background:{hover}; border-radius:4px; }}
QPushButton#sp_flat:disabled {{ color:#7d8590; }}
QListWidget#sp_list {{ background:{panel}; border:none; outline:none; }}
QListWidget#sp_list::item {{ border-radius:5px; }}
QListWidget#sp_list::item:hover, QListWidget#sp_list::item:selected {{ background:{hover}; }}
QLabel#sp_name {{ font-size:13px; color:{text}; background:transparent; }}
QLabel#sp_folder, QLabel#sp_empty {{ font-size:11px; color:{sub}; background:transparent; padding:0 2px; }}
"""


# ================= thẻ chức năng =================
class FeatureCard(QAbstractButton):
    """Thẻ lớn bấm được. Rê chuột vào thì thẻ nhấc lên, bóng đậm hơn, hình minh họa xòe ra."""

    def __init__(self, title, text, action, colors, art):
        super().__init__()
        self.title, self.text_, self.action_ = title, text, action
        self.accent, self.tint = QColor(colors[0]), QColor(colors[1])
        self.art = art                  # "open" | "office" | "merge" | "convert"
        self.hover = 0.0
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName(title)
        self.setMinimumSize(280, 220)
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(160)
        self.anim.valueChanged.connect(self._step)

    def sizeHint(self):
        return QSize(420, 270)

    def _step(self, value):
        self.hover = value
        self.update()

    def _animate(self, to):
        self.anim.stop()
        self.anim.setStartValue(self.hover)
        self.anim.setEndValue(float(to))
        self.anim.start()

    def enterEvent(self, e):
        self._animate(1)

    def leaveEvent(self, e):
        self._animate(0)

    def focusInEvent(self, e):
        self._animate(1)
        super().focusInEvent(e)

    def focusOutEvent(self, e):
        self._animate(0)
        super().focusOutEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.hover
        box = QRectF(8, 10 - 5 * h, self.width() - 16, self.height() - 20)

        p.setPen(Qt.NoPen)
        for i in range(6, 0, -1):       # bóng đổ mềm
            shade = QColor(self.accent)
            shade.setAlpha(int(5 + 9 * h))
            p.setBrush(shade)
            p.drawRoundedRect(box.adjusted(-i, -i + 5, i, i + 3), 14 + i, 14 + i)

        grad = QLinearGradient(box.topLeft(), box.bottomRight())
        if DARK:
            grad.setColorAt(0, QColor("#26292f"))
            grad.setColorAt(1, QColor("#1f2227"))
        else:
            grad.setColorAt(0, QColor("#ffffff"))
            grad.setColorAt(1, self.tint)
        p.setBrush(grad)
        p.setPen(QPen(self.accent, 1.5) if h > 0.01 else QPen(QColor("#3a3f47" if DARK else "#dde1e8"), 1))
        p.drawRoundedRect(box, 14, 14)

        clip = QPainterPath()
        clip.addRoundedRect(box, 14, 14)
        p.save()
        p.setClipPath(clip)
        # Thẻ rộng: hình nằm bên phải. Thẻ hẹp: thu nhỏ, đưa xuống góc dưới phải để không đè chữ.
        wide = box.width() >= 640
        scale = 1.0 if wide else 0.62
        center = QPointF(box.right() - 100, box.center().y() + 8) if wide else QPointF(box.right() - 72, box.bottom() - 50)
        p.translate(center)
        p.scale(scale, scale)
        self._paint_art(p, h)
        p.restore()

        x, y = box.x() + 24, box.y() + 22
        text_w = box.width() * 0.62 - 24 if wide else box.width() - 48

        def font(size, bold=False):
            f = QFont(self.font())
            f.setPixelSize(size)
            f.setBold(bold)
            return f

        p.setFont(font(24, True))
        p.setPen(self.accent.lighter(150) if DARK else self.accent)
        p.drawText(QRectF(x, y, box.width() - 48, 34), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setFont(font(14))
        p.setPen(QColor("#b5bcc6" if DARK else "#555f6d"))
        p.drawText(QRectF(x, y + 44, text_w, box.height() - 130), Qt.AlignLeft | Qt.TextWordWrap, self.text_)

        p.setFont(font(14, True))
        bw = p.fontMetrics().horizontalAdvance(self.action_) + 52
        button = QRectF(x, box.bottom() - 62, bw + 8 * h, 40)
        p.setPen(Qt.NoPen)
        p.setBrush(self.accent.darker(100 + int(12 * h)))
        p.drawRoundedRect(button, 8, 8)
        p.setPen(QColor("#ffffff"))
        p.drawText(button, Qt.AlignCenter, f"{self.action_}  →")

    def _sheet(self, p, center, angle, label="", color=None):
        """Một tờ giấy minh họa."""
        p.save()
        p.translate(center)
        p.rotate(angle)
        r = QRectF(-38, -50, 76, 100)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 22))
        p.drawRoundedRect(r.translated(3, 5), 6, 6)
        p.setBrush(QColor("#ffffff"))
        p.setPen(QPen(QColor("#d5dae2"), 1))
        p.drawRoundedRect(r, 6, 6)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#d9dee6"))
        for i, w in enumerate((50, 58, 44, 54)):
            p.drawRoundedRect(QRectF(-29, -36 + i * 12, w, 5), 2, 2)
        if label:
            tag = QRectF(-29, 18, 58, 22)
            p.setBrush(color or self.accent)
            p.drawRoundedRect(tag, 4, 4)
            f = QFont(self.font())
            f.setPixelSize(13)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor("#ffffff"))
            p.drawText(tag, Qt.AlignCenter, label)
        p.restore()

    def _paint_art(self, p, h):
        c = QPointF(0, 0)       # tâm hình, người gọi đã dịch và thu phóng sẵn
        halo = QColor(self.accent)
        halo.setAlpha(22)
        p.setPen(Qt.NoPen)
        p.setBrush(halo)
        p.drawEllipse(c, 98 + 10 * h, 98 + 10 * h)
        spread = 1 + 0.5 * h
        if self.art == "open":
            self._sheet(p, c + QPointF(-34 * spread, 6), -12 * spread)
            self._sheet(p, c + QPointF(34 * spread, 6), 12 * spread)
            self._sheet(p, c + QPointF(0, -6 * h), 0, "PDF")
        elif self.art == "office":
            self._sheet(p, c + QPointF(-34 * spread, 4), -10 * spread, "DOC", QColor("#2b6cd4"))
            self._sheet(p, c + QPointF(34 * spread, 4), 10 * spread, "PPT", QColor("#d9431e"))
            self._sheet(p, c + QPointF(0, -6 * h), 0, "XLS", QColor("#1e8e55"))
        elif self.art == "merge":
            self._sheet(p, c + QPointF(-30 * spread, -14), -9, "1")
            self._sheet(p, c + QPointF(0, 0), 0, "2")
            self._sheet(p, c + QPointF(30 * spread, 14), 9, "3")
        else:
            self._sheet(p, c + QPointF(-34 * spread, -18), -10, "DOC", QColor("#2b6cd4"))
            self._sheet(p, c + QPointF(-14 * spread, 20), -2, "XLS", QColor("#1e8e55"))
            self._sheet(p, c + QPointF(38 * spread, 0), 8, "PDF", QColor("#d9431e"))


# ================= trang Bắt đầu =================
class _RecentRow(QWidget):
    remove = Signal(str)

    def __init__(self, path):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 4, 4, 4)
        text = QVBoxLayout()
        text.setSpacing(0)
        name = QLabel(os.path.basename(path))
        name.setObjectName("sp_name")
        folder = QLabel(os.path.dirname(path))
        folder.setObjectName("sp_folder")
        for label in (name, folder):
            label.setMinimumWidth(0)
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
            text.addWidget(label)
        row.addLayout(text, 1)
        close = QToolButton()
        close.setText("✕")
        close.setToolTip("Xóa khỏi danh sách (không xóa file trên máy)")
        close.setCursor(Qt.PointingHandCursor)
        close.setStyleSheet("QToolButton { border:none; color:#8a93a1; padding:4px 6px; }"
                            "QToolButton:hover { color:#ffffff; background:#d9431e; border-radius:4px; }")
        close.clicked.connect(lambda *_: self.remove.emit(path))
        row.addWidget(close)


class StartPage(QWidget):
    """open_dialog, open_office, open_path, merge, export: các hàm của cửa sổ chính."""

    def __init__(self, open_dialog, open_office, open_path, merge, export, app_name):
        super().__init__()
        self.open_path = open_path
        self.app_name = app_name
        self.setObjectName("startpage")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet(_sheet_css(False, None))
        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(14)
        root.addWidget(self._recent_panel(open_dialog))

        right = QVBoxLayout()
        right.setSpacing(6)
        title = QLabel(app_name)
        title.setObjectName("sp_title")
        hint = QLabel("Chọn một chức năng bên dưới, hoặc kéo thả file vào cửa sổ để mở.")
        hint.setObjectName("sp_hint")
        head = QHBoxLayout()
        head.setContentsMargins(8, 0, 0, 0)
        icon = logo_icon()
        if icon:
            logo = QLabel()
            logo.setPixmap(icon.pixmap(52, 52))
            head.addWidget(logo)
        head.addWidget(title)
        head.addStretch()
        right.addLayout(head)
        right.addWidget(hint)

        self.cards = [
            FeatureCard("Mở PDF", "Xem và chỉnh sửa PDF: xóa, chèn, xoay trang, sao chép vùng. "
                        "Mỗi file một tab.", "Mở file", ("#8e3fb0", "#f1e3fa"), "open"),
            FeatureCard("Đọc file Office", "Mở và xem Word, Excel, PowerPoint ngay trong phần mềm.",
                        "Mở file Office", ("#1e8e55", "#dcf3e6"), "office"),
            FeatureCard("Nối file PDF", "Gộp nhiều file PDF thành một, sắp xếp thứ tự tùy ý.",
                        "Nối file", ("#e8661a", "#ffeadb"), "merge"),
            FeatureCard("Xuất sang PDF", "Chuyển Word, Excel, PowerPoint sang PDF hàng loạt, "
                        "xuất riêng hoặc nối thành một.", "Chuyển đổi", ("#2563d9", "#dfeaff"), "convert"),
        ]
        for card, slot in zip(self.cards, (open_dialog, open_office, merge, export)):
            card.clicked.connect(lambda *_, f=slot: f())
        grid = QGridLayout()
        grid.setSpacing(6)
        for i, card in enumerate(self.cards):    # lưới 2 × 2
            grid.addWidget(card, i // 2, i % 2)
        for col in (0, 1):
            grid.setColumnStretch(col, 1)
        right.addLayout(grid)
        right.addStretch()
        holder = QWidget()
        holder.setLayout(right)
        holder.setMaximumWidth(1200)
        root.addWidget(holder, 1)
        self.refresh()

    def _recent_panel(self, open_dialog):
        panel = QFrame()
        panel.setObjectName("recent")
        panel.setFixedWidth(300)

        v = QVBoxLayout(panel)
        v.setContentsMargins(10, 10, 10, 10)
        head = QLabel("Gần đây")
        head.setObjectName("sp_head")
        v.addWidget(head)
        btn_open = QPushButton("📂  Mở file…")
        btn_open.setObjectName("sp_flat")
        btn_open.setCursor(Qt.PointingHandCursor)
        btn_open.clicked.connect(lambda *_: open_dialog())
        v.addWidget(btn_open)

        self.list = QListWidget()
        self.list.setObjectName("sp_list")
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(lambda item: self.open_recent(item.data(Qt.UserRole)))
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        v.addWidget(self.list, 1)

        self.lbl_empty = QLabel("Chưa có file nào.")
        self.lbl_empty.setObjectName("sp_empty")
        v.addWidget(self.lbl_empty)
        self.btn_clear = QPushButton("🗑  Xóa tất cả")
        self.btn_clear.setObjectName("sp_flat")
        self.btn_clear.setCursor(Qt.PointingHandCursor)
        self.btn_clear.clicked.connect(lambda *_: self.clear_all())
        v.addWidget(self.btn_clear)
        return panel

    def apply_theme(self, dark, accent=None):
        """Đổi trang Bắt đầu sang nền sáng / tối."""
        global DARK
        DARK = dark
        self.setStyleSheet(_sheet_css(dark, accent))
        for c in self.cards:
            c.update()

    def refresh(self):
        self.list.clear()
        paths = recent_files()
        for path in paths:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, path)
            item.setToolTip(path)
            row = _RecentRow(path)
            row.remove.connect(self.remove, Qt.QueuedConnection)    # xóa sau khi nút xử lý xong
            item.setSizeHint(QSize(0, row.sizeHint().height()))
            self.list.addItem(item)
            self.list.setItemWidget(item, row)
        self.lbl_empty.setVisible(not paths)
        self.btn_clear.setEnabled(bool(paths))

    def open_recent(self, path):
        if os.path.exists(path):
            self.open_path(path)
            return
        r = QMessageBox.question(self, self.app_name,
                                 f"Không tìm thấy file:\n{path}\n\nXóa khỏi danh sách?")
        if r == QMessageBox.Yes:
            self.remove(path)

    def remove(self, path):
        remove_recent(path)
        self.refresh()

    def clear_all(self):
        r = QMessageBox.question(self, self.app_name,
                                 "Xóa toàn bộ danh sách file đã mở?\n(File trên máy vẫn còn nguyên.)")
        if r == QMessageBox.Yes:
            clear_recent()
            self.refresh()

    def _menu(self, pos):
        item = self.list.itemAt(pos)
        if not item:
            return
        path = item.data(Qt.UserRole)
        menu = QMenu(self)
        menu.addAction("Mở", lambda: self.open_recent(path))
        menu.addAction("Xóa khỏi danh sách", lambda: self.remove(path))
        menu.exec(self.list.viewport().mapToGlobal(pos))
