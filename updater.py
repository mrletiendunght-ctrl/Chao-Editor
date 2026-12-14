"""Tự cập nhật qua GitHub Releases.

Mỗi bản phát hành có thẻ dạng v1.2 và đính kèm file Chao-Editor-Setup.exe. Phần mềm chỉ cài file
tải về khi mã SHA-256 của nó khớp với mã GitHub công bố. Ghi [bắt buộc] trong mô tả bản phát hành
để người dùng không bỏ qua được.

Người dùng bỏ lỡ nhiều bản thì cài thẳng bản mới nhất (không cài lần lượt từng bản), thấy ghi chú
của mọi bản đã bỏ lỡ, và bị bắt buộc nếu một trong các bản đó có [bắt buộc].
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

API_URL = "https://api.github.com/repos/{repo}/releases?per_page=50"
SETUP_NAME = "Chao-Editor-Setup.exe"
MANDATORY_MARK = "[bắt buộc]"


def parse_version(text):
    """'v1.10' -> (1, 10). Không đọc được thì trả về ()."""
    m = re.fullmatch(r"\s*[vV]?(\d+(?:\.\d+)*)\s*", text or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def _setup_asset(release):
    """File cài đặt có mã SHA-256 của một bản phát hành, hoặc None."""
    for asset in release.get("assets", []):
        digest = asset.get("digest") or ""
        if asset.get("name") == SETUP_NAME and digest.startswith("sha256:"):
            return asset
    return None


def pick_update(releases, current):
    """Chọn thẳng bản cao nhất (bỏ qua các bản ở giữa, vì file cài đặt nào cũng là bản đầy đủ).

    Ghi chú gộp của mọi bản bị bỏ qua, mới nhất trước. Bắt buộc nếu bất kỳ bản nào bị bỏ qua có [bắt buộc].
    """
    newer = []
    for release in releases:
        if release.get("draft") or release.get("prerelease"):
            continue
        ver = parse_version(release.get("tag_name"))
        if ver and ver > current:
            newer.append((ver, release))
    if not newer:
        return None
    newer.sort(key=lambda x: x[0], reverse=True)
    target = asset = None
    for ver, release in newer:          # bản cao nhất đã có file cài đặt (bỏ qua bản đang tải file lên dở)
        asset = _setup_asset(release)
        if asset:
            target = ver
            break
    if not asset:
        return None
    skipped = [r for v, r in newer if v <= target]
    mandatory = any(MANDATORY_MARK in (r.get("body") or "").lower() for r in skipped)
    if len(skipped) == 1:
        notes = (skipped[0].get("body") or "").strip()
    else:
        notes = "\n\n".join(f"Bản {r['tag_name'].lstrip('vV')}:\n{(r.get('body') or '').strip()}"
                            for r in skipped if (r.get("body") or "").strip())
    return {"version": skipped[0]["tag_name"].lstrip("vV"), "url": asset["browser_download_url"],
            "sha256": asset["digest"][7:].lower(), "size": asset.get("size", 0), "notes": notes,
            "mandatory": mandatory, "skipped": len(skipped) - 1}


def find_update(current=None):
    """Thông tin bản mới nhất, hoặc None (không có bản mới, mất mạng, bản phát hành thiếu file)."""
    if not version.UPDATE_REPO:
        return None
    request = urllib.request.Request(API_URL.format(repo=version.UPDATE_REPO), headers={
        "Accept": "application/vnd.github+json", "User-Agent": "ChaoEditor-Updater"})
    try:
        with urllib.request.urlopen(request, timeout=6) as response:
            releases = json.loads(response.read().decode("utf-8"))
        return pick_update(releases, parse_version(current or version.VERSION))
    except Exception:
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


def check_and_update(app_name, info=None, checked=False):
    """Gọi khi mở phần mềm. Trả về False nếu phần mềm phải thoát (đang cập nhật, hoặc từ chối bản bắt buộc).
    checked=True: đã tìm bản mới ở luồng nền, info là kết quả (None = không có bản mới)."""
    if not getattr(sys, "frozen", False):       # chạy từ mã nguồn thì không tự cập nhật
        return True
    if not checked:
        info = find_update()
    if not info:
        return True
    notes = info["notes"].strip()
    if len(notes) > 1200:
        notes = notes[:1200].rstrip() + "\n…"
    box = QMessageBox(QMessageBox.Information, app_name,
                      f"Có bản mới {info['version']} (đang dùng {version.VERSION})."
                      + (f" Cài thẳng bản này, không cần cài lần lượt {info['skipped']} bản ở giữa." if info["skipped"] else "")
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
