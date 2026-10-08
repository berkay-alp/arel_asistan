"""Kişisel veri koruması.

Duyuru eklerinde sık sık sınav sonuç listeleri, sınıf listeleri, yerleştirme
sonuçları gibi öğrenci adı/numarası içeren dosyalar bulunur. Bunlar indekslenmez.
İki katmanlı kontrol yapılır:

1. **Ad tabanlı**: ekin bağlantı metni, dosya adı veya ait olduğu duyurunun
   başlığı "sonuç", "liste", "asil/yedek", "yerleştirme" gibi ifadeler içeriyorsa
   ek hiç indirilmez.
2. **İçerik tabanlı**: indirilen metinde çok sayıda öğrenci numarasına benzeyen
   sayı ya da "Ad Soyad" başlıklı isim listesi varsa metin indekslenmez; HTML
   sayfalarda bu tür tablolar ayıklanır.
"""

from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

from app.utils.text import ascii_fold

# Ek adında/bağlantı metninde geçerse ek indirilmez.
ATTACHMENT_PII_KEYWORDS = [
    "sonuc", "liste", "kazanan", "asil", "yedek", "yerlestirme", "mulakat", "salon",
    "sinav yer", "katilimci", "not durum", "ogrenci no", "ogrenci numara",
    "basarili olan", "on degerlendirme", "results", "list",
]
# Duyuru başlığında geçerse duyurunun hiçbir eki indirilmez (duyurunun kendisi indekslenebilir).
PARENT_PII_KEYWORDS = [
    "sonuc", "liste", "kazanan", "asil", "yedek", "yerlestirme", "mulakat", "salon",
    "sinav yerleri", "results", "class list",
]

_STUDENT_NO_RE = re.compile(r"\b\d{9,12}\b")
_MASKED_NAME_RE = re.compile(r"\b[A-ZÇĞİÖŞÜ][A-Za-zÇĞİÖŞÜçğıöşü]{0,3}\*{2,}")
_NAME_HEADER_RE = re.compile(r"ad[ıi]?\s*-?\s*soyad|ogrenci\s*(no|numara)|t\.?c\.?\s*kimlik")
_NAME_LINE_RE = re.compile(r"^(?:\d+\s*[.)-]?\s*)?[A-ZÇĞİÖŞÜ][a-zçğıöşü]+(?:\s+[A-ZÇĞİÖŞÜ][a-zçğıöşü]+){0,2}\s+[A-ZÇĞİÖŞÜ]{2,}\b")


def _fold(text: str) -> str:
    return ascii_fold(text).replace("_", " ").replace("-", " ")


def is_pii_attachment(link_text: str, url: str, parent_title: str | None = None) -> bool:
    """Ek, adından ötürü kişisel veri içerme riski taşıyor mu?"""
    filename = unquote(urlsplit(url).path.rsplit("/", 1)[-1])
    haystack = _fold(f"{link_text} {filename}")
    if any(_fold(k) in haystack for k in ATTACHMENT_PII_KEYWORDS):
        return True
    if parent_title:
        parent = _fold(parent_title)
        if any(_fold(k) in parent for k in PARENT_PII_KEYWORDS):
            return True
    return False


def looks_like_personal_data(text: str) -> bool:
    """Metin öğrenci adı/numarası listesi gibi görünüyor mu?"""
    if not text:
        return False
    if len(_STUDENT_NO_RE.findall(text)) >= 5:
        return True
    if len(_MASKED_NAME_RE.findall(text)) >= 5:
        return True
    folded = ascii_fold(text)
    if _NAME_HEADER_RE.search(folded):
        name_lines = sum(1 for line in text.splitlines() if _NAME_LINE_RE.match(line.strip()))
        if name_lines >= 8:
            return True
    return False
