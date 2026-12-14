"""Đăng nhập bằng mã gửi về email và kiểm tra quyền sử dụng qua Google Sheet.

Phần mềm không bao giờ hỏi mật khẩu email.
Máy chủ là Apps Script (server/Code.gs). Kết quả đăng nhập lưu trên máy, mã hóa bằng Windows DPAPI.
"""
import json
import os
import platform
import re
import threading
import time
import urllib.request
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout,
)

import license_config as config
from version import VERSION

OFFLINE_DAYS = 7
STATE_FILE = Path(os.environ.get("APPDATA", Path.home())) / "ChaoEditor" / "license.dat"


def configured():
    return bool(config.SERVER_URL)


# ================= lưu trên máy =================
def _protect(data):
    import win32crypt
    return win32crypt.CryptProtectData(data, "ChaoEditor", None, None, None, 0)


def _unprotect(data):
    import win32crypt
    return win32crypt.CryptUnprotectData(data, None, None, None, 0)[1]


def load_state():
    try:
        return json.loads(_unprotect(STATE_FILE.read_bytes()).decode("utf-8"))
    except Exception:       # chưa có, bị sửa tay hoặc chép từ máy khác: coi như chưa đăng nhập
        return None


def save_state(state):
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_bytes(_protect(json.dumps(state).encode("utf-8")))
    except Exception:
        pass                # không lưu được thì lần sau đăng nhập lại


# ================= máy chủ =================
def call_server(payload):
    """Gửi yêu cầu tới Apps Script. Trả về dict, hoặc None nếu không liên lạc được."""
    payload = dict(payload, machine=platform.node(), version=VERSION)
    request = urllib.request.Request(config.SERVER_URL, data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "text/plain;charset=utf-8"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            result = json.loads(response.read().decode("utf-8"))
        return result if result.get("status") in ("ok", "blocked", "invalid", "error") else None
    except Exception:
        return None


# ================= đăng nhập =================
class LoginDialog(QDialog):
    """Nhập email, nhận mã 6 số trong hộp thư, nhập mã. Gọi máy chủ ở luồng riêng để không treo."""

    def __init__(self, app_name):
        super().__init__()
        self.setWindowTitle(f"{app_name} - Đăng nhập")
        self.setMinimumWidth(460)
        self.state = None
        self._job = None            # (tên bước, hộp chứa kết quả)
        v = QVBoxLayout(self)
        title = QLabel(f"Đăng nhập để dùng {app_name}")
        title.setStyleSheet("font-size:18px; font-weight:bold;")
        v.addWidget(title)
        note = QLabel("Nhập email của bạn, phần mềm gửi mã 6 số vào hộp thư. Không cần mật khẩu email.\n\n"
                      "Dữ liệu cá nhân được thu thập: địa chỉ email, tên máy tính, phiên bản và thời điểm "
                      "mở phần mềm. Mục đích duy nhất: xác nhận và quản lý quyền sử dụng phần mềm (giới hạn "
                      "số máy, khóa tài khoản vi phạm). Dữ liệu lưu trên Google Sheet của người quản lý phần "
                      "mềm, không bán hay chia sẻ cho bên khác và không dùng để gửi quảng cáo.\n\n"
                      "Muốn xem, sửa hoặc xóa dữ liệu của mình, hãy trả lời thư chứa mã đăng nhập. "
                      "Khi xóa, tài khoản sẽ không dùng được nữa.\n\n"
                      "Bấm \"Gửi mã\" nghĩa là bạn đồng ý với việc xử lý dữ liệu nêu trên.")
        note.setWordWrap(True)
        v.addWidget(note)

        row = QHBoxLayout()
        self.ed_email = QLineEdit()
        self.ed_email.setPlaceholderText("Email của bạn")
        self.btn_send = QPushButton("Gửi mã")
        self.btn_send.clicked.connect(self.send_code)
        row.addWidget(self.ed_email, 1)
        row.addWidget(self.btn_send)
        v.addLayout(row)

        row = QHBoxLayout()
        self.ed_code = QLineEdit()
        self.ed_code.setPlaceholderText("Mã 6 số trong thư")
        self.ed_code.setMaxLength(6)
        self.btn_ok = QPushButton("Xác nhận")
        self.btn_ok.clicked.connect(self.confirm)
        row.addWidget(self.ed_code, 1)
        row.addWidget(self.btn_ok)
        v.addLayout(row)
        self.ed_email.returnPressed.connect(self.send_code)
        self.ed_code.returnPressed.connect(self.confirm)
        for b in (self.btn_send, self.btn_ok):
            b.setAutoDefault(False)

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color:#1a73e8;")
        v.addWidget(self.status)
        row = QHBoxLayout()
        row.addStretch()
        btn_quit = QPushButton("Thoát")
        btn_quit.setAutoDefault(False)
        btn_quit.clicked.connect(self.reject)
        row.addWidget(btn_quit)
        v.addLayout(row)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)

    def email(self):
        return self.ed_email.text().strip().lower()

    def _start(self, step, payload, message):
        if self._job:
            return
        box = []
        self._job = (step, box)
        threading.Thread(target=lambda: box.append(call_server(payload)), daemon=True).start()
        self.btn_send.setEnabled(False)
        self.btn_ok.setEnabled(False)
        self.status.setText(message)
        self.timer.start(200)

    def send_code(self):
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", self.email()):
            self.status.setText("Hãy nhập địa chỉ email hợp lệ.")
            return
        self._start("code", {"action": "code", "email": self.email()}, "Đang gửi mã…")

    def confirm(self):
        code = self.ed_code.text().strip()
        if not self.email() or not re.fullmatch(r"\d{6}", code):
            self.status.setText("Hãy nhập email và mã gồm 6 chữ số.")
            return
        self._start("register", {"action": "register", "email": self.email(), "code": code}, "Đang kiểm tra mã…")

    def poll(self):
        step, box = self._job
        if not box:
            return
        self.timer.stop()
        self._job = None
        self.btn_send.setEnabled(True)
        self.btn_ok.setEnabled(True)
        result = box[0]
        if result is None:
            self.status.setText("Không liên lạc được máy chủ quản lý. Hãy kiểm tra mạng và thử lại.")
        elif result["status"] == "blocked":
            self.status.setText(f"Tài khoản {self.email()} đã bị chặn. Hãy liên hệ người quản lý phần mềm.")
        elif result["status"] != "ok":
            self.status.setText(result.get("message") or "Máy chủ không chấp nhận yêu cầu.")
        elif step == "code":
            self.status.setText("Đã gửi mã. Hãy mở hộp thư (kể cả mục Spam) rồi nhập mã vào ô thứ hai.")
            self.ed_code.setFocus()
        else:
            now = time.time()
            self.state = {"email": result["email"], "token": result["token"],
                          "last_ok": now, "last_seen": now}
            self.accept()

    def done(self, result):
        self.timer.stop()
        super().done(result)


# ================= cổng kiểm tra khi mở phần mềm =================
def offline_allowed(state, now):
    """Mất mạng: còn trong hạn 7 ngày kể từ lần kiểm tra cuối, và đồng hồ không bị vặn lùi."""
    return (not state.get("blocked")
            and 0 <= now - state.get("last_ok", 0) <= OFFLINE_DAYS * 86400
            and now >= state.get("last_seen", 0) - 3600)


def check_saved(state):
    """Kiểm tra lần đăng nhập đã lưu. Trả về 'ok' | 'blocked' | 'login' | 'offline'."""
    result = call_server({"action": "check", "email": state["email"], "token": state["token"]})
    now = time.time()
    status = result["status"] if result else None
    if status == "ok":
        save_state(dict(state, blocked=False, last_ok=now, last_seen=now))
        return "ok"
    if status == "blocked":
        save_state(dict(state, blocked=True))
        return "blocked"
    if status == "invalid":
        return "login"
    if offline_allowed(state, now):        # không liên lạc được hoặc máy chủ lỗi
        save_state(dict(state, last_seen=max(now, state.get("last_seen", 0))))
        return "ok"
    return "blocked" if state.get("blocked") else "offline"


def can_defer():
    """True nếu được mở phần mềm ngay rồi kiểm tra quyền ở nền (đã đăng nhập, chưa bị chặn,
    còn trong hạn dùng không mạng). Lần đầu đăng nhập hoặc đã quá hạn thì vẫn kiểm tra trước."""
    if not configured():
        return True
    state = load_state()
    return bool(state and "token" in state and offline_allowed(state, time.time()))


def background_check():
    """Chạy ở luồng nền khi mở phần mềm. Trả về 'ok' | 'blocked' | 'login' | 'offline'."""
    if not configured():
        return "ok"
    state = load_state()
    if not state or "token" not in state:
        return "login"
    return check_saved(state)


def handle_verdict(app_name, verdict):
    """Xử lý kết quả kiểm tra nền (ở luồng giao diện). True nếu được dùng tiếp."""
    if verdict == "ok":
        return True
    if verdict == "blocked":
        state = load_state() or {}
        QMessageBox.critical(None, app_name, f"Tài khoản {state.get('email', '')} đã bị chặn.\n"
                             "Hãy liên hệ người quản lý phần mềm.")
        return False
    return ensure_licensed(app_name)   # cần đăng nhập lại / quá hạn: dùng lại quy trình cũ


def ensure_licensed(app_name):
    """True nếu được mở phần mềm."""
    if not configured():
        return True
    while True:
        state = load_state()
        if not state or "token" not in state:
            break
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            verdict = check_saved(state)
        finally:
            QApplication.restoreOverrideCursor()
        if verdict == "ok":
            return True
        if verdict == "login":
            break
        if verdict == "blocked":
            QMessageBox.critical(None, app_name, f"Tài khoản {state['email']} đã bị chặn.\n"
                                 "Hãy liên hệ người quản lý phần mềm.")
            return False
        retry = QMessageBox.warning(
            None, app_name, f"Đã quá {OFFLINE_DAYS} ngày chưa kiểm tra được quyền sử dụng.\n"
            "Hãy kết nối mạng rồi thử lại.", QMessageBox.Retry | QMessageBox.Close)
        if retry != QMessageBox.Retry:
            return False
    dialog = LoginDialog(app_name)
    if dialog.exec() != QDialog.Accepted:
        return False
    save_state(dialog.state)
    return True
