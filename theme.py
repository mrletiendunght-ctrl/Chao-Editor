"""Giao diện: màu nhấn (hiệu ứng nút), màu nền thanh công cụ, chế độ sáng / tối (theo Windows hoặc tự chọn).

Lựa chọn được lưu trong cài đặt của phần mềm và áp dụng lại mỗi lần mở.
"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication

from startpage import app_settings

# (khóa, tên hiển thị, màu nhấn)
PRESETS = [
    ("blue", "Xanh dương", "#1a73e8"),
    ("green", "Xanh lá", "#1e8e3e"),
    ("teal", "Xanh ngọc", "#00897b"),
    ("purple", "Tím", "#8e24aa"),
    ("orange", "Cam", "#ef6c00"),
    ("pink", "Hồng", "#d81b60"),
    ("red", "Đỏ", "#d93025"),
    ("graphite", "Xám than", "#5f6368"),
]
MODES = [("auto", "Theo Windows"), ("light", "Sáng"), ("dark", "Tối")]


class Theme:
    def __init__(self):
        s = app_settings()
        self.mode = s.value("theme/mode", "auto")
        self.accent = s.value("theme/accent", PRESETS[0][2])
        self.toolbar = s.value("theme/toolbar", "") or ""   # "" = mặc định theo sáng / tối
        if self.mode not in dict(MODES):
            self.mode = "auto"
        if not QColor(self.accent).isValid():
            self.accent = PRESETS[0][2]

    def save(self):
        s = app_settings()
        s.setValue("theme/mode", self.mode)
        s.setValue("theme/accent", self.accent)
        s.setValue("theme/toolbar", self.toolbar)

    def reset(self):
        self.mode, self.accent, self.toolbar = "auto", PRESETS[0][2], ""

    def is_dark(self):
        if self.mode == "dark":
            return True
        if self.mode == "light":
            return False
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark

    def apply_scheme(self):
        """Báo cho Qt dùng bảng màu sáng / tối (hộp thoại, thanh cuộn, ô nhập vẽ theo đó)."""
        hints = QGuiApplication.styleHints()
        if not hasattr(hints, "setColorScheme"):   # Qt < 6.8: chỉ theo Windows
            return
        want = {"light": Qt.ColorScheme.Light, "dark": Qt.ColorScheme.Dark}.get(self.mode, Qt.ColorScheme.Unknown)
        hints.setColorScheme(want)


def _mix(a, b, t):
    """Trộn màu a với b, t = tỉ lệ của b (0..1)."""
    a, b = QColor(a), QColor(b)
    return QColor(round(a.red() + (b.red() - a.red()) * t), round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t)).name()


def _on(bg):
    """Màu chữ đọc rõ trên nền bg."""
    return "#ffffff" if QColor(bg).lightnessF() < 0.55 else "#1f2733"


def build_css(theme):
    dark = theme.is_dark()
    a = QColor(theme.accent).name()
    if dark:
        win, panel, text, sub, border = "#1e2024", "#2a2d33", "#e8eaed", "#9aa3ae", "#3c4048"
        page_area, thumbs = "#16181b", "#202328"
        hover_top, hover_bot = _mix(panel, a, 0.30), _mix(panel, a, 0.48)
        press_top, press_bot = _mix(panel, a, 0.62), _mix(panel, a, 0.42)
        chk_top, chk_bot = _mix(panel, a, 0.45), _mix(panel, a, 0.62)
        accent_text = QColor(a).lighter(160).name()
        btn, btn_hover = "#30343a", _mix("#30343a", a, 0.35)
    else:
        win, panel, text, sub, border = "#f3f4f6", "#ffffff", "#1f2733", "#6b7482", "#d0d4da"
        page_area, thumbs = "#e4e6ea", "#e9ebef"
        hover_top, hover_bot = _mix(a, "#ffffff", 0.93), _mix(a, "#ffffff", 0.78)
        press_top, press_bot = _mix(a, "#ffffff", 0.55), _mix(a, "#ffffff", 0.80)
        chk_top, chk_bot = _mix(a, "#ffffff", 0.82), _mix(a, "#ffffff", 0.62)
        accent_text = QColor(a).darker(125).name()
        btn, btn_hover = "#ffffff", _mix(a, "#ffffff", 0.88)
    tb = theme.toolbar or panel
    tb_text = _on(tb) if theme.toolbar else text
    tb_top, tb_bot = _mix(tb, "#ffffff", 0.10 if not dark else 0.04), tb
    edge = _mix(a, "#ffffff", 0.45) if not dark else a
    return f"""
QMainWindow, QDialog {{ background: {win}; color: {text}; }}
QToolBar {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {tb_top}, stop:1 {tb_bot});
            border: none; border-bottom: 1px solid {border}; spacing: 4px; padding: 3px; }}
QToolBar QToolButton {{ color: {tb_text}; }}
QToolBar::separator {{ background: {border}; width: 1px; margin: 6px 4px; }}
QToolButton {{ padding: 3px 7px; border: 1px solid transparent; border-radius: 6px; color: {text}; }}
QToolButton:hover {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {hover_top}, stop:1 {hover_bot});
                    border: 1px solid {edge}; color: {accent_text}; }}
QToolButton:pressed {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {press_top}, stop:1 {press_bot});
                      border: 1px solid {a}; padding-top: 5px; padding-bottom: 1px; }}
QToolButton:checked {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {chk_top}, stop:1 {chk_bot});
                      border: 1px solid {a}; color: {accent_text}; }}
QToolButton::menu-indicator {{ subcontrol-position: bottom right; }}
QMenuBar {{ background: {panel}; color: {text}; }}
QMenuBar::item:selected {{ background: {hover_bot}; color: {accent_text}; border-radius: 4px; }}
QMenu {{ background: {panel}; color: {text}; border: 1px solid {border}; padding: 4px; }}
QMenu::item {{ padding: 5px 26px 5px 28px; border-radius: 4px; }}
QMenu::item:selected {{ background: {hover_bot}; color: {accent_text}; }}
QMenu::item:disabled {{ color: {sub}; }}
QMenu::separator {{ height: 1px; background: {border}; margin: 4px 8px; }}
QPushButton {{ background: {btn}; color: {text}; border: 1px solid {border}; border-radius: 5px; padding: 5px 12px; }}
QPushButton:hover {{ background: {btn_hover}; border-color: {edge}; }}
QPushButton:pressed {{ background: {press_bot}; }}
QPushButton:default {{ background: {a}; color: #ffffff; border-color: {a}; }}
QPushButton:default:hover {{ background: {QColor(a).lighter(112).name()}; }}
QPushButton:disabled {{ color: {sub}; }}
QListWidget {{ background: {thumbs}; color: {text}; border: none; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ padding: 6px 14px; color: {sub}; background: transparent; border: none;
               border-bottom: 2px solid transparent; }}
QTabBar::tab:hover {{ color: {text}; background: {hover_top}; }}
QTabBar::tab:selected {{ color: {accent_text}; font-weight: bold; border-bottom: 2px solid {a}; }}
QStatusBar {{ background: {panel}; color: {text}; border-top: 1px solid {border}; }}
QStatusBar QLabel {{ color: {text}; }}
QWidget#pageViewport {{ background: {page_area}; }}
QScrollArea#pageArea {{ background: {page_area}; border: none; }}
QLabel {{ color: {text}; }}
QCheckBox, QRadioButton {{ color: {text}; }}
QToolTip {{ background: {panel}; color: {text}; border: 1px solid {edge}; padding: 4px; }}
"""
