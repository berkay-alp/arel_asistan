"""Metin temizleme yardımcıları.

PDF'lerden çıkan metin; tekrar eden üst/alt bilgiler, sayfa numaraları, iki
satıra bölünmüş "MADDE" / "1 – (1)" ifadeleri ve iki yana yaslı metin yüzünden
kelime kelime kırılmış satırlar içerir. Bu modül:

  * Unicode NFC normalizasyonu ve Türkçe karakter onarımı (`clean_text`),
  * sayfalar arasında tekrar eden üst/alt bilgilerin atılması,
  * bölünmüş madde/fıkra işaretlerinin birleştirilmesi,
  * satırların paragraflara yeniden akıtılması (`reflow`)

işlemlerini yapar.
"""

from __future__ import annotations

import re
from collections import Counter

from app.utils.text import clean_text, collapse_ws, tr_upper

# Madde başlangıcı: "MADDE 1 –", "MADDE 2-", "MADDE-1---(1)", "MADDE-15 Metin", "MADDE 5 (1)",
# "Madde 1:", "GEÇİCİ MADDE 1 –". Büyük harfli MADDE güçlü bir işarettir; "Madde" yazımında ise
# numaradan sonra ayraç (-, –, :, .) ya da fıkra "(" beklenir (metin içi atıfları elemek için).
ARTICLE_START_RE = re.compile(
    r"^\s*(?P<kind>(?:GEÇİCİ|Geçici|GEÇICI|EK|Ek)\s+)?"
    r"(?:MADDE\s*[-–—]*\s*(?P<no>\d{1,3})(?![\d'’‘])"
    r"|Madde\s*[-–—]*\s*(?P<no2>\d{1,3})(?:\s*/\s*[A-Za-z])?\s*(?:[-–—:.]+|(?=\()|$))"
)


def article_number(match: re.Match) -> int:
    """ARTICLE_START_RE eşleşmesinden madde numarasını döndürür."""
    return int(match.group("no") or match.group("no2"))
LONE_ARTICLE_WORD_RE = re.compile(r"^\s*(?:(?:GEÇİCİ|Geçici|EK|Ek)\s+)?(?:MADDE|Madde)\s*[-–—]?\s*$")
# Fıkra: (1) (2) ... — OCR'da "(l)" olarak da görülebilir.
PARAGRAPH_MARK_RE = re.compile(r"^\s*\(\s*(?:\d{1,2}|l)\s*\)")
# Bent: a) b) (a) a. a- ç) ...
ITEM_MARK_RE = re.compile(r"^\s*(?:\(?[a-zçğıöşü]\)|[a-zçğıöşü][.\-]\s)")
BULLET_RE = re.compile(r"^\s*(?:[•●▪◦■□➢►\-–*]\s+|\d{1,2}[.)]\s+)")
PAGE_NUMBER_RE = re.compile(r"^\s*(?:sayfa\s*)?[-–]?\s*\d{1,3}\s*[-–]?\s*(?:/\s*\d{1,3})?\s*$", re.IGNORECASE)
SECTION_RE = re.compile(
    r"^\s*(?:(?:ON|YİRMİ)\s+)?(?:BİRİNCİ|İKİNCİ|ÜÇÜNCÜ|DÖRDÜNCÜ|BEŞİNCİ|ALTINCI|YEDİNCİ|SEKİZİNCİ|"
    r"DOKUZUNCU|ONUNCU|YİRMİNCİ)\s+(?:BÖLÜM|KISIM)\b"
)


def is_article_start(line: str) -> bool:
    return bool(ARTICLE_START_RE.match(line))


def is_section_heading(line: str) -> bool:
    return bool(SECTION_RE.match(tr_upper(line.strip())))


def is_all_caps_heading(line: str) -> bool:
    """Büyük harfli başlık satırı mı? (ör. 'YAZ OKULU', 'İKİNCİ BÖLÜM')"""
    s = line.strip()
    letters = [c for c in s if c.isalpha()]
    if is_article_start(s) or PARAGRAPH_MARK_RE.match(s):
        return False
    return 3 <= len(s) <= 90 and len(letters) >= 3 and s == tr_upper(s)


HEADING_MARK_RE = re.compile(r"^#{1,6}\s+")


def is_table_row(line: str) -> bool:
    """Tablo dönüştürücüsünün ürettiği "Sütun: değer | Sütun: değer" satırı mı?"""
    return " | " in line


def starts_new_block(line: str) -> bool:
    """Bu satır yeni bir paragraf/blok başlatıyor mu?"""
    return bool(
        HEADING_MARK_RE.match(line)
        or is_table_row(line)
        or is_article_start(line)
        or PARAGRAPH_MARK_RE.match(line)
        or ITEM_MARK_RE.match(line)
        or BULLET_RE.match(line)
        or is_section_heading(line)
        or is_all_caps_heading(line)
    )


def join_split_markers(lines: list[str]) -> list[str]:
    """'MADDE' + '1 – (1)' ve '(b)' + 'metin' gibi bölünmüş satırları birleştirir."""
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        nxt = lines[i + 1].strip() if i + 1 < len(lines) else ""
        if LONE_ARTICLE_WORD_RE.match(stripped) and re.match(r"^[-–—]*\s*\d", nxt):
            out.append(f"{stripped} {nxt}")
            i += 2
            continue
        # Yalnızca işaretten oluşan satır: "(b)", "a)", "a.", "(1)"
        if re.fullmatch(r"\(?\s*(?:\d{1,2}|[a-zçğıöşü])\s*[).]", stripped) and nxt and not starts_new_block(nxt):
            out.append(f"{stripped} {nxt}")
            i += 2
            continue
        out.append(line)
        i += 1
    return out


def _header_footer_key(line: str) -> str:
    return re.sub(r"\d+", "#", collapse_ws(line).lower())


def remove_repeated_lines(pages: list[list[str]], edge: int = 3, min_ratio: float = 0.5) -> list[list[str]]:
    """Sayfaların başında/sonunda tekrar eden satırları (üst/alt bilgi) ve sayfa numaralarını atar."""
    if len(pages) >= 3:
        counter: Counter[str] = Counter()
        for lines in pages:
            nonempty = [l for l in lines if l.strip()]
            candidates = set(nonempty[:edge] + nonempty[-edge:])
            for l in candidates:
                key = _header_footer_key(l)
                if len(key) >= 4 and not is_article_start(l) and not PARAGRAPH_MARK_RE.match(l):
                    counter[key] += 1
        threshold = max(3, int(len(pages) * min_ratio))
        repeated = {k for k, c in counter.items() if c >= threshold}
    else:
        repeated = set()
    cleaned: list[list[str]] = []
    for lines in pages:
        nonempty_idx = [i for i, l in enumerate(lines) if l.strip()]
        edge_idx = set(nonempty_idx[:edge] + nonempty_idx[-edge:])
        kept = []
        for i, l in enumerate(lines):
            if i in edge_idx and (PAGE_NUMBER_RE.match(l) or _header_footer_key(l) in repeated):
                continue
            kept.append(l)
        cleaned.append(kept)
    return cleaned


def reflow(text: str) -> str:
    """Kırık satırları paragraflara birleştirir; madde/fıkra/bent ve başlık sınırlarını korur."""
    lines = [l.strip() for l in text.split("\n")]
    out: list[str] = []
    prev_was_heading = False
    for idx, line in enumerate(lines):
        if not line:
            if out and out[-1] != "":
                out.append("")
            prev_was_heading = False
            continue
        nxt = next((l for l in lines[idx + 1: idx + 3] if l), "")
        # Bir sonraki satır madde başlangıcıysa bu kısa satır büyük olasılıkla madde başlığıdır.
        is_title_line = len(line) <= 90 and is_article_start(nxt) and not line.endswith((".", ",", ";"))
        new_block = starts_new_block(line) or is_title_line or prev_was_heading
        if out and out[-1] and not new_block:
            out[-1] = f"{out[-1]} {line}"
        else:
            out.append(line)
        prev_was_heading = (bool(HEADING_MARK_RE.match(line)) or is_all_caps_heading(line)
                            or is_title_line or is_section_heading(line) or is_table_row(line))
    text = "\n".join(out)
    text = re.sub(r"\n{2,}", "\n\n", text)
    return re.sub(r"[ ]{2,}", " ", text).strip()


def prepare_pdf_pages(pages: list[str]) -> list[str]:
    """PDF sayfa metinlerini temizler: NFC, üst/alt bilgi, bölünmüş işaretler."""
    split_pages = [clean_text(p).split("\n") for p in pages]
    split_pages = remove_repeated_lines(split_pages)
    return ["\n".join(join_split_markers(lines)).strip() for lines in split_pages]


__all__ = [
    "ARTICLE_START_RE", "PARAGRAPH_MARK_RE", "ITEM_MARK_RE", "SECTION_RE",
    "clean_text", "is_article_start", "is_section_heading", "is_all_caps_heading",
    "starts_new_block", "join_split_markers", "remove_repeated_lines", "reflow", "prepare_pdf_pages",
]
