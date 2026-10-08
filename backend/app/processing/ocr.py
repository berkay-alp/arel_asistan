"""Taranmış (metin katmanı olmayan) PDF sayfaları için OCR yedeği.

Tesseract ve Türkçe dil paketi (`tur`) gerekir:
    * Docker imajında: `apt-get install tesseract-ocr tesseract-ocr-tur`
    * Windows: UB-Mannheim Tesseract kurulumu + `tur.traineddata`
Tesseract bulunamazsa OCR atlanır ve bir uyarı loglanır; tarama devam eder.
"""

from __future__ import annotations

import logging
from functools import lru_cache

logger = logging.getLogger(__name__)


@lru_cache(maxsize=4)
def tesseract_status(tesseract_cmd: str | None = None, lang: str = "tur") -> tuple[bool, str]:
    """(kullanılabilir mi, açıklama) döndürür; sonuç önbelleğe alınır."""
    try:
        import pytesseract

        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        version = pytesseract.get_tesseract_version()
        languages = set(pytesseract.get_languages(config=""))
        if lang not in languages:
            return False, f"Tesseract {version} kurulu ama '{lang}' dil paketi yok (mevcut: {sorted(languages)})"
        return True, f"Tesseract {version} ({lang})"
    except Exception as exc:
        return False, f"Tesseract bulunamadı: {type(exc).__name__}"


def ocr_page(page, *, lang: str = "tur", dpi: int = 300, tesseract_cmd: str | None = None) -> str:
    """Bir PyMuPDF sayfasını görüntüye çevirip Tesseract ile okur."""
    available, reason = tesseract_status(tesseract_cmd, lang)
    if not available:
        logger.warning("OCR atlandı", extra={"reason": reason})
        return ""
    import pytesseract
    from PIL import Image

    pix = page.get_pixmap(dpi=dpi)
    mode = "RGBA" if pix.alpha else "RGB"
    image = Image.frombytes(mode, (pix.width, pix.height), pix.samples)
    try:
        return pytesseract.image_to_string(image, lang=lang, config="--psm 3")
    except Exception as exc:  # pragma: no cover
        logger.warning("OCR hatası", extra={"error": str(exc)})
        return ""
