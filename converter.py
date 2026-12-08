"""Chuyển Word / Excel / CSV / PowerPoint sang PDF.

Ưu tiên Microsoft Office (qua COM, giữ đúng định dạng).
Nếu máy không có Office thì dùng LibreOffice (chạy dạng dòng lệnh, ẩn cửa sổ).
"""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

WORD_EXT = {'.doc', '.docx', '.docm', '.rtf', '.odt', '.dot', '.dotx'}
EXCEL_EXT = {'.xls', '.xlsx', '.xlsm', '.xlsb', '.csv', '.ods'}
PPT_EXT = {'.ppt', '.pptx', '.pptm', '.pps', '.ppsx', '.odp'}
CONVERTIBLE = WORD_EXT | EXCEL_EXT | PPT_EXT
SUPPORTED = CONVERTIBLE | {'.pdf'}

_NO_WINDOW = 0x08000000 if os.name == 'nt' else 0  # CREATE_NO_WINDOW


def _find_libreoffice():
    candidates = [
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return shutil.which("soffice")


def _office_convert(src, dst):
    """Dùng Word/Excel/PowerPoint đã cài trên máy. Trả về True nếu thành công."""
    try:
        import win32com.client  # pywin32
    except ImportError:
        return False

    src = os.path.abspath(src)
    dst = os.path.abspath(dst)
    ext = Path(src).suffix.lower()
    try:
        if ext in WORD_EXT:
            app = win32com.client.DispatchEx("Word.Application")
            app.Visible = False
            app.DisplayAlerts = 0
            try:
                # Open(FileName, ConfirmConversions, ReadOnly, AddToRecentFiles)
                doc = app.Documents.Open(src, False, True, False)
                doc.ExportAsFixedFormat(dst, 17)  # 17 = wdExportFormatPDF
                doc.Close(0)
            finally:
                app.Quit()
        elif ext in PPT_EXT:
            # PowerPoint chỉ chạy một phiên: chỉ thoát nếu người dùng không đang mở file nào
            app = win32com.client.DispatchEx("PowerPoint.Application")
            try:
                # Open(FileName, ReadOnly, Untitled, WithWindow)
                deck = app.Presentations.Open(src, True, False, False)
                try:
                    deck.SaveAs(dst, 32)  # 32 = ppSaveAsPDF
                finally:
                    deck.Close()
            finally:
                if app.Presentations.Count == 0:
                    app.Quit()
        else:
            app = win32com.client.DispatchEx("Excel.Application")
            app.Visible = False
            app.DisplayAlerts = False
            try:
                # Open(Filename, UpdateLinks, ReadOnly)
                wb = app.Workbooks.Open(src, 0, True)
                wb.ExportAsFixedFormat(0, dst)  # 0 = xlTypePDF
                wb.Close(False)
            finally:
                app.Quit()
        return os.path.exists(dst)
    except Exception:
        return False


def _libre_convert(src, dst):
    so = _find_libreoffice()
    if not so:
        return False
    tmp = tempfile.mkdtemp(prefix="pdfed_")
    try:
        subprocess.run(
            [so, "--headless", "--convert-to", "pdf", "--outdir", tmp, os.path.abspath(src)],
            capture_output=True, timeout=300, creationflags=_NO_WINDOW,
        )
        made = next(Path(tmp).glob("*.pdf"), None)
        if made is None:
            return False
        shutil.move(str(made), dst)
        return True
    except Exception:
        return False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def to_pdf(src, dst):
    """Tạo file PDF tại dst từ src. Ném RuntimeError nếu không chuyển được."""
    if Path(src).suffix.lower() == '.pdf':
        shutil.copyfile(src, dst)
        return
    if _office_convert(src, dst) or _libre_convert(src, dst):
        return
    raise RuntimeError("Máy chưa có Microsoft Office hoặc LibreOffice để chuyển file này.")
