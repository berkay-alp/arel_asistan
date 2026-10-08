"""PDF'den sayfa sayfa metin çıkarma.

* Metin PyMuPDF ile blok blok (konum sıralı) çıkarılır.
* Çizgili tablolar pdfplumber ile bulunur; tablo alanına düşen metin blokları
  atılır ve tablo "Sütun: değer | ..." biçiminde aynı konuma yerleştirilir.
* Metin katmanı olmayan (taranmış) sayfalar OCR'a gönderilir.
* Sayfa numaraları ve tekrar eden üst/alt bilgiler temizlenir, NFC uygulanır.
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass, field

import pymupdf

from app.processing.cleaner import prepare_pdf_pages
from app.processing.ocr import ocr_page
from app.utils.text import collapse_ws

logger = logging.getLogger(__name__)


@dataclass
class PdfExtraction:
    pages: list[tuple[int, str]]  # (sayfa_no, metin)
    page_count: int
    method: str  # pdf | pdf+ocr | ocr
    title: str = ""
    ocr_pages: list[int] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n\n".join(t for _, t in self.pages if t)


def _rows_to_text(rows: list[list[str | None]]) -> str:
    clean_rows = [[collapse_ws(c or "") for c in row] for row in rows]
    clean_rows = [r for r in clean_rows if any(r)]
    if not clean_rows:
        return ""
    header = clean_rows[0]
    has_header = len([c for c in header if c]) >= 2 and all(len(c) <= 40 for c in header if c)
    lines = []
    for i, row in enumerate(clean_rows):
        filled = [c for c in row if c]
        if has_header and i > 0 and len(row) == len(header) and len(filled) > 1:
            lines.append(" | ".join(f"{h}: {c}" if h else c for h, c in zip(header, row) if c))
        else:
            lines.append(" | ".join(filled))
    return "\n".join(lines)


def _page_items(page, plumber_page) -> list[tuple[float, float, str]]:
    """Sayfadaki metin bloklarını ve tabloları (y, x, metin) olarak döndürür."""
    tables: list[tuple[tuple[float, float, float, float], str]] = []
    if plumber_page is not None:
        try:
            for table in plumber_page.find_tables():
                rows = table.extract()
                if len(rows) >= 2 and max(len(r) for r in rows) >= 2:
                    text = _rows_to_text(rows)
                    if text:
                        tables.append((table.bbox, text))
        except Exception as exc:  # pragma: no cover - pdfplumber hatası metni engellememeli
            logger.debug("tablo çıkarılamadı", extra={"error": str(exc)})

    def inside_table(x0, y0, x1, y1) -> bool:
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        return any(bx0 <= cx <= bx1 and btop <= cy <= bbottom for (bx0, btop, bx1, bbottom), _ in tables)

    items: list[tuple[float, float, str]] = []
    for block in page.get_text("blocks", sort=True):
        x0, y0, x1, y1, text, _no, block_type = block[:7]
        if block_type != 0 or not text.strip():
            continue
        if tables and inside_table(x0, y0, x1, y1):
            continue
        items.append((y0, x0, text.rstrip()))
    for (bx0, btop, _bx1, _bbottom), text in tables:
        items.append((btop, bx0, text))
    items.sort(key=lambda it: (round(it[0], 1), it[1]))
    return items


def extract_pdf(
    data: bytes,
    *,
    ocr_enabled: bool = True,
    ocr_lang: str = "tur",
    tesseract_cmd: str | None = None,
    min_chars_per_page: int = 25,
    detect_tables: bool = True,
) -> PdfExtraction:
    """PDF baytlarından sayfa metinlerini çıkarır."""
    doc = pymupdf.open(stream=data, filetype="pdf")
    plumber_doc = None
    if detect_tables:
        try:
            import pdfplumber

            plumber_doc = pdfplumber.open(io.BytesIO(data))
        except Exception as exc:  # pragma: no cover
            logger.debug("pdfplumber açılamadı", extra={"error": str(exc)})

    raw_pages: list[str] = []
    ocr_pages: list[int] = []
    warnings: list[str] = []
    try:
        for index, page in enumerate(doc):
            plumber_page = None
            # Tablo arama pahalıdır; yalnızca çizgi (vektör çizim) içeren sayfalarda yapılır.
            if plumber_doc is not None:
                try:
                    if len(page.get_drawings()) >= 6:
                        plumber_page = plumber_doc.pages[index]
                except Exception:  # pragma: no cover
                    plumber_page = None
            items = _page_items(page, plumber_page)
            text = "\n".join(t for _, _, t in items)
            if len(text.strip()) < min_chars_per_page and ocr_enabled and page.get_images():
                ocr_text = ocr_page(page, lang=ocr_lang, tesseract_cmd=tesseract_cmd)
                if len(ocr_text.strip()) > len(text.strip()):
                    text = ocr_text
                    ocr_pages.append(index + 1)
                elif not ocr_text:
                    warnings.append(f"s.{index + 1}: metin yok ve OCR yapılamadı")
            raw_pages.append(text)
        title = (doc.metadata or {}).get("title") or ""
        page_count = doc.page_count
    finally:
        doc.close()
        if plumber_doc is not None:
            plumber_doc.close()

    cleaned = prepare_pdf_pages(raw_pages)
    pages = [(i + 1, t) for i, t in enumerate(cleaned)]
    if ocr_pages and len(ocr_pages) == page_count:
        method = "ocr"
    elif ocr_pages:
        method = "pdf+ocr"
    else:
        method = "pdf"
    return PdfExtraction(pages=pages, page_count=page_count, method=method, title=collapse_ws(title),
                         ocr_pages=ocr_pages, warnings=warnings)
