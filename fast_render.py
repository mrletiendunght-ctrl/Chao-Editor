"""Bộ render PDF nhanh cho Chao Editor.

- Render trong nhiều tiến trình con (mỗi tiến trình một nhân CPU), giao diện không bao giờ bị treo.
  PyMuPDF không an toàn khi chạy đa luồng nên dùng đa tiến trình theo khuyến nghị của PyMuPDF.
- Mỗi tiến trình con giữ sẵn tài liệu và "display list" của các trang vừa xem,
  nên phóng to / kéo trang chỉ còn bước vẽ điểm ảnh, không phải đọc lại trang.
- Trang được vẽ theo đúng mức zoom và độ phân giải màn hình (DPI), phần đang nhìn thấy
  được vẽ riêng ở độ nét đầy đủ, nên zoom lớn vẫn nét mà không tốn bộ nhớ.
"""
import functools
import itertools
import multiprocessing as mp
import os
import shutil
import tempfile
import time
from collections import OrderedDict, deque
from concurrent.futures import ProcessPoolExecutor

import pymupdf as fitz

# Nét mảnh (PDF xuất từ CAD thường có nét 0,05–0,35 pt) nhỏ hơn 1 điểm ảnh màn hình sẽ bị
# khử răng cưa thành màu xám nhạt. Giống Foxit / Acrobat ("làm đậm nét mảnh"), vẽ mọi nét
# tối thiểu 1 điểm ảnh để bản vẽ rõ và đậm như khi xem trên CAD. Đặt ở cấp module để áp dụng
# cả cho giao diện lẫn mọi tiến trình render con (chúng đều import module này).
MIN_LINE_PX = 1.0
fitz.TOOLS.set_graphics_min_line_width(MIN_LINE_PX)

# ======================= phần chạy trong tiến trình con =======================
_DOCS = OrderedDict()    # token -> Document
_DLISTS = OrderedDict()  # (token, chỉ số trang) -> (DisplayList, Page)
MAX_DOCS = 3
MAX_DLISTS = 8


def _doc(src, token):
    d = _DOCS.get(token)
    if d is not None:
        _DOCS.move_to_end(token)
        return d
    # Đọc cả file vào bộ nhớ rồi đóng ngay: không giữ khóa file của người dùng
    with open(src, "rb") as f:
        data = f.read()
    d = fitz.open(stream=data, filetype="pdf")
    _DOCS[token] = d
    while len(_DOCS) > MAX_DOCS:
        old_tok, old = _DOCS.popitem(last=False)
        for k in [k for k in _DLISTS if k[0] == old_tok]:
            del _DLISTS[k]
        try:
            old.close()
        except Exception:
            pass
    return d


def _dlist(src, token, idx):
    key = (token, idx)
    v = _DLISTS.get(key)
    if v is not None:
        _DLISTS.move_to_end(key)
        return v[0]
    page = _doc(src, token)[idx]
    v = (page.get_displaylist(), page)
    _DLISTS[key] = v
    while len(_DLISTS) > MAX_DLISTS:
        _DLISTS.popitem(last=False)
    return v[0]


def _pack(pix):
    return pix.width, pix.height, pix.stride, bytes(pix.samples)


def job_warm():
    return os.getpid()


def job_render(src, token, idx, scale, clip=None):
    """Vẽ trang (hoặc một vùng clip theo tọa độ trang) ở tỉ lệ scale."""
    dl = _dlist(src, token, idx)
    pix = dl.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False,
                        clip=fitz.Rect(clip) if clip else None)
    return _pack(pix)


def job_thumb(src, token, idx, box_w, box_h):
    """Vẽ thumbnail vừa khung box_w x box_h điểm ảnh."""
    page = _doc(src, token)[idx]
    r = page.rect
    s = min(box_w / max(r.width, 1), box_h / max(r.height, 1))
    return _pack(page.get_pixmap(matrix=fitz.Matrix(s, s), alpha=False))


# ======================= phần chạy trong giao diện =======================
from PySide6.QtCore import QObject, Signal  # noqa: E402
from PySide6.QtGui import QIcon, QImage, QPixmap  # noqa: E402

_TOKENS = itertools.count(1)


def new_token():
    return next(_TOKENS)


def to_pixmap(res, dpr=1.0):
    w, h, stride, data = res
    img = QImage(data, w, h, stride, QImage.Format_RGB888)
    pm = QPixmap.fromImage(img)  # sao chép dữ liệu, chuyển sang định dạng vẽ nhanh
    pm.setDevicePixelRatio(dpr)
    return pm


class RenderPool(QObject):
    """Nhóm tiến trình render dùng chung cho cả ứng dụng."""
    _done = Signal(object, object, object, object)  # callback, (fn, args), kết quả, lỗi

    def __init__(self):
        super().__init__()
        cpus = os.cpu_count() or 2
        # Chừa 1 nhân cho giao diện, tối đa 8 tiến trình
        self.workers = max(2, min(8, cpus - 1))
        self._ctx = mp.get_context("spawn")
        self._ex = None
        self._closed = False
        self._done.connect(self._deliver)

    def _executor(self):
        if self._ex is None:
            self._ex = ProcessPoolExecutor(max_workers=self.workers, mp_context=self._ctx)
        return self._ex

    def warm(self):
        """Khởi động sẵn các tiến trình để lần mở file đầu tiên không phải chờ."""
        for _ in range(self.workers):
            self.submit(job_warm, (), None)

    def submit(self, fn, args, callback):
        if self._closed:
            return
        try:
            fut = self._executor().submit(fn, *args)
        except Exception:
            self._reset()
            try:
                fut = self._executor().submit(fn, *args)
            except Exception:
                self._run_local(fn, args, callback)
                return
        fut.add_done_callback(functools.partial(self._finished, fn, args, callback))

    def _finished(self, fn, args, callback, fut):
        # Chạy ở luồng nền của executor: chỉ chuyển kết quả về luồng giao diện qua signal
        if self._closed:
            return
        try:
            res, err = fut.result(), None
        except BaseException as e:  # noqa: BLE001
            res, err = None, e
        try:
            self._done.emit(callback, (fn, args), res, err)
        except RuntimeError:
            pass

    def _deliver(self, callback, job, res, err):
        if err is not None and type(err).__name__ in ("BrokenProcessPool", "CancelledError"):
            # Tiến trình con bị lỗi (file hỏng...): tạo lại nhóm và vẽ ngay trong tiến trình chính
            if type(err).__name__ == "BrokenProcessPool":
                self._reset()
            self._run_local(job[0], job[1], callback)
            return
        if callback:
            callback(res, err)

    def _run_local(self, fn, args, callback):
        try:
            res, err = fn(*args), None
        except Exception as e:  # noqa: BLE001
            res, err = None, e
        if callback:
            callback(res, err)

    def _reset(self):
        ex, self._ex = self._ex, None
        if ex is not None:
            try:
                ex.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass

    def shutdown(self):
        self._closed = True
        self._reset()


_POOL = None


def pool():
    global _POOL
    if _POOL is None:
        _POOL = RenderPool()
    return _POOL


def cleanup_stale_temp(prefix="chao_render_", age_hours=12):
    """Xóa thư mục tạm cũ do lần chạy trước bị tắt đột ngột để lại."""
    base = tempfile.gettempdir()
    now = time.time()
    try:
        names = os.listdir(base)
    except OSError:
        return
    for n in names:
        if n.startswith(prefix):
            p = os.path.join(base, n)
            try:
                if now - os.path.getmtime(p) > age_hours * 3600:
                    shutil.rmtree(p, ignore_errors=True)
            except OSError:
                pass


class ThumbLoader(QObject):
    """Vẽ thumbnail cho một QListWidget bằng nhiều tiến trình, ưu tiên trang gần trang đang xem."""

    def __init__(self, list_widget, box_w, box_h, parent=None):
        super().__init__(parent)
        self.list = list_widget
        self.box = (box_w, box_h)
        self.gen = 0
        self.queue = deque()
        self.inflight = 0
        self.src = None
        self.token = None
        self.images = {}  # chỉ số trang -> QPixmap (dùng làm ảnh tạm cho khung xem)

    def start(self, src, token, count, first=0, skip=()):
        self.gen += 1
        self.src, self.token = src, token
        self.inflight = 0
        self.images = {}
        skip = set(skip)
        order = sorted((i for i in range(count) if i not in skip), key=lambda i: abs(i - first))
        self.queue = deque(order)
        self._pump()

    def prioritize(self, idx):
        """Người dùng nhảy tới trang idx: vẽ thumbnail quanh trang đó trước."""
        if self.queue:
            self.queue = deque(sorted(self.queue, key=lambda i: abs(i - idx)))

    def stop(self):
        self.gen += 1
        self.queue.clear()

    def _pump(self):
        p = pool()
        limit = max(1, p.workers - 1)  # luôn chừa một tiến trình cho trang đang xem
        try:
            dpr = self.list.devicePixelRatioF()
        except RuntimeError:
            return
        bw, bh = int(self.box[0] * dpr), int(self.box[1] * dpr)
        while self.queue and self.inflight < limit:
            i = self.queue.popleft()
            self.inflight += 1
            p.submit(job_thumb, (self.src, self.token, i, bw, bh),
                     functools.partial(self._got, self.gen, i, dpr))

    def _got(self, gen, i, dpr, res, err):
        if gen != self.gen:
            return
        self.inflight -= 1
        if err is None and res is not None:
            try:
                if i < self.list.count():
                    pm = to_pixmap(res, dpr)
                    self.images[i] = pm
                    self.list.item(i).setIcon(QIcon(pm))
            except RuntimeError:  # danh sách đã bị đóng
                self.stop()
                return
        self._pump()
