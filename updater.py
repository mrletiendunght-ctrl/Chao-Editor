"""Tự cập nhật qua GitHub Releases.

Mỗi bản phát hành có thẻ dạng v1.2 và đính kèm file Chao-Editor-Setup.exe. Phần mềm chỉ cài file
tải về khi mã SHA-256 của nó khớp với mã GitHub công bố. Ghi [bắt buộc] trong mô tả bản phát hành
để người dùng không bỏ qua được.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog

import version

API_URL = "https://api.github.com/repos/{repo}/releases/latest"
SETUP_NAME = "Chao-Editor-Setup.exe"
MANDATORY_MARK = "[bắt buộc]"


def parse_version(text):
    """'v1.10' -> (1, 10). Không đọc được thì trả về ()."""
    m = re.fullmatch(r"\s*[vV]?(\d+(?:\.\d+)*)\s*", text or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def find_update(current=None):
    """Thông tin bản mới hơn, hoặc None (không có bản mới, mất mạng, bản phát hành thiếu file)."""
    if not version.UPDATE_REPO:
        return None
    request = urllib.request.Request(API_URL.format(repo=version.UPDATE_REPO), headers={
        "Accept": "application/vnd.github+json", "User-Agent": "ChaoEditor-Updater"})
    try:
        with urllib.request.urlopen(request, timeout=6) as response:
            release = json.loads(response.read().decode("utf-8"))
        latest = parse_version(release.get("tag_name"))
        if not latest or latest <= parse_version(current or version.VERSION):
            return None
        for asset in release.get("assets", []):
            digest = asset.get("digest") or ""
            if asset.get("name") == SETUP_NAME and digest.startswith("sha256:"):
                notes = release.get("body") or ""
                return {"version": release["tag_name"].lstrip("vV"), "url": asset["browser_download_url"],
                        "sha256": digest[7:].lower(), "size": asset.get("size", 0), "notes": notes,
                        "mandatory": MANDATORY_MARK in notes.lower()}
    except Exception:
        return None
    return None


def download(info, progress=None):
    """Tải file cài đặt vào thư mục tạm và kiểm tra mã. Trả về đường dẫn, None nếu người dùng dừng."""
    folder = tempfile.mkdtemp(prefix="chaoeditor_update_")
    path = os.path.join(folder, SETUP_NAME)
    digest, done = hashlib.sha256(), 0
    request = urllib.request.Request(info["url"], headers={"User-Agent": "ChaoEditor-Updater"})
    with urllib.request.urlopen(request, timeout=30) as response, open(path, "wb") as f:
        while True:
            chunk = response.read(256 * 1024)
            if not chunk:
                break
            f.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if progress and not progress(done, info["size"]):
                f.close()
                os.remove(path)
                return None
    if digest.hexdigest() != info["sha256"]:
        os.remove(path)
        raise RuntimeError("File tải về không đúng mã kiểm tra, không cài đặt.")
    return path


def run_installer(path):
    """Chạy file cài đặt ở chế độ gọn; cài xong nó tự mở lại phần mềm."""
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")   # để bản mới không thừa hưởng bản cũ
    subprocess.Popen([path, "/SILENT", "/CLOSEAPPLICATIONS", "/NORESTART"], env=env)


def check_and_update(app_name):
    """Gọi khi mở phần mềm. Trả về False nếu phần mềm phải thoát (đang cập nhật, hoặc từ chối bản bắt buộc)."""
    if not getattr(sys, "frozen", False):       # chạy từ mã nguồn thì không tự cập nhật
        return True
    info = find_update()
    if not info:
        return True
    notes = info["notes"].strip()[:600]
    box = QMessageBox(QMessageBox.Information, app_name,
                      f"Có bản mới {info['version']} (đang dùng {version.VERSION})."
                      + (f"\n\n{notes}" if notes else ""))
    yes = box.addButton("Cập nhật ngay", QMessageBox.AcceptRole)
    box.addButton("Thoát" if info["mandatory"] else "Để sau", QMessageBox.RejectRole)
    box.exec()
    if box.clickedButton() is not yes:
        return not info["mandatory"]

    bar = QProgressDialog("Đang tải bản cập nhật…", "Dừng", 0, 100)
    bar.setWindowTitle(app_name)
    bar.setWindowModality(Qt.ApplicationModal)
    bar.setMinimumDuration(0)
    bar.setAutoClose(False)

    def progress(done, total):
        if total:
            bar.setValue(min(99, done * 100 // total))
        QApplication.processEvents()
        return not bar.wasCanceled()

    try:
        path = download(info, progress)
        if path:
            run_installer(path)
            bar.close()
            return False
    except Exception as e:
        bar.close()
        QMessageBox.warning(None, app_name, f"Không cập nhật được:\n{e}")
    bar.close()
    return not info["mandatory"]
