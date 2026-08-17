"""
Media — Upload & ekstraksi teks dari file (PDF / DOCX / PPTX / TXT / MD).

Ekstraksi teks membuat isi file bisa DICARI (seperti catatan) dan ikut
terekspor. Untuk PDF hasil scan (tanpa lapisan teks), dipakai OCR via
pytesseract — tetapi hanya jika binary `tesseract` terpasang di OS,
jika tidak akan muncul pesan error yang jelas.
"""

from __future__ import annotations

import logging
import os
import re
import uuid
from datetime import datetime

log = logging.getLogger(__name__)

# Ekstensi yang diizinkan upload + jalur ekstraksinya
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".doc", ".pptx", ".txt", ".md"}
# Ekstensi teks biasa (dibaca langsung)
_PLAIN_EXTENSIONS = {".txt", ".md"}

MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB
_MAX_OCR_PAGES = 20                   # batas halaman OCR agar tidak terlalu lama


class UnsupportedFileError(ValueError):
    pass


def allowed_extension(filename: str) -> bool:
    return os.path.splitext(filename or "")[1].lower() in ALLOWED_EXTENSIONS


def _secure_name(original: str) -> str:
    """Nama file aman di server: asli disanitasi + prefix timestamp/uuid."""
    base, ext = os.path.splitext(os.path.basename(original or ""))
    clean = re.sub(r"[^A-Za-z0-9_.-]+", "_", base).strip("._")
    if not clean:
        clean = "file"
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    return f"{stamp}_{uuid.uuid4().hex[:8]}_{clean}{ext.lower()}"


def save_upload(file_storage, upload_dir: str, max_bytes: int = MAX_UPLOAD_BYTES) -> tuple[str, str]:
    """Simpan file upload dengan nama unik. Returns (path_abs, nama_asli).

    file_storage = object flask dengan atribut `.filename` & metode `.save(path)`.
    """
    original = os.path.basename(file_storage.filename or "")
    ext = os.path.splitext(original)[1].lower()
    if not ext or ext not in ALLOWED_EXTENSIONS:
        izinkan = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise UnsupportedFileError(
            f"Tipe file tidak didukung: '{ext or '(tanpa ekstensi)'}'. "
            f"Yang diizinkan: {izinkan}"
        )
    os.makedirs(upload_dir, exist_ok=True)
    dest = os.path.join(upload_dir, _secure_name(original))
    file_storage.save(dest)
    size = os.path.getsize(dest)
    if size > max_bytes:
        os.remove(dest)
        raise UnsupportedFileError(
            f"File terlalu besar ({size / 1048576:.1f} MB). Maks {max_bytes / 1048576:.0f} MB."
        )
    return dest, original


def extract_text(path: str) -> str:
    """Ekstrak teks dari file berdasarkan ekstensinya."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        return _extract_pdf(path)
    if ext == ".docx":
        return _extract_docx(path)
    if ext == ".pptx":
        return _extract_pptx(path)
    if ext in _PLAIN_EXTENSIONS:
        return _extract_plain(path)
    raise UnsupportedFileError(f"Ekstraksi belum didukung untuk {ext or '(tanpa ekstensi)'}")

# ------------------------------------------------------------------ #
# PDF (PyMuPDF) — teks dulu, lalu OCR bila PDF hasil scan
# ------------------------------------------------------------------ #
def _extract_pdf(path: str) -> str:
    import pymupdf as fitz  # PyMuPDF (alias lama: fitz)

    doc = fitz.open(path)
    try:
        parts = []
        for page in doc:
            t = page.get_text("text").strip()
            if t:
                parts.append(t)
        full = "\n".join(parts).strip()
        if full:
            return full
        # Tidak ada lapisan teks → kemungkinan PDF hasil scan → OCR
        return _ocr_pdf(doc)
    finally:
        doc.close()


def _ocr_pdf(doc) -> str:
    import shutil

    if shutil.which("tesseract") is None:
        raise UnsupportedFileError(
            "PDF ini hasil scan (tanpa teks) dan Tesseract (OCR) tidak "
            "terpasang di sistem. Install tesseract lalu coba lagi, "
            "atau gunakan PDF dengan lapisan teks."
        )
    try:
        import pytesseract
        from PIL import Image
    except ImportError:
        raise UnsupportedFileError(
            "pytesseract/Pillow belum terpasang untuk OCR. "
            "Jalankan: pip install pytesseract Pillow"
        )

    parts: list[str] = []
    for i, page in enumerate(doc):
        pix = page.get_pixmap(dpi=200)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        try:
            txt = pytesseract.image_to_string(img, lang="ind")
        except Exception:
            # Bahasa 'ind' belum terpasang → pakai default Tesseract (eng)
            txt = pytesseract.image_to_string(img)
        t = txt.strip()
        if t:
            parts.append(t)
        if i + 1 >= _MAX_OCR_PAGES:
            parts.append(
                f"[OCR hanya memproses {_MAX_OCR_PAGES} halaman pertama; "
                "sisanya dipotong demi kecepatan.]"
            )
            break
    return "\n".join(parts).strip()


# ------------------------------------------------------------------ #
# DOCX / PPTX / teks biasa
# ------------------------------------------------------------------ #
def _extract_docx(path: str) -> str:
    from docx import Document

    doc = Document(path)
    parts = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _extract_pptx(path: str) -> str:
    from pptx import Presentation

    prs = Presentation(path)
    parts: list[str] = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    t = "".join(run.text for run in para.runs).strip()
                    if t:
                        parts.append(t)
            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    cells = [c.text.strip() for c in row.cells]
                    if any(cells):
                        parts.append(" | ".join(cells))
    return "\n".join(parts)


def _extract_plain(path: str) -> str:
    for enc in ("utf-8", "latin-1"):
        try:
            with open(path, encoding=enc) as f:
                return f.read().strip()
        except UnicodeDecodeError:
            continue
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read().strip()

