"""HTML'den ana içerik çıkarma.

İki tür HTML işlenir:

1. **arel.edu.tr (WordPress) sayfaları**: Önce `trafilatura` ile ana içerik
   çıkarılır. Sonuç kontrol edilir: menü/yan blok metni sızmışsa ("HIZLI ERİŞİM",
   "Arel Duyurular"...) veya tablo gibi içerikler kaybolmuşsa, BeautifulSoup ile
   temanın ana içerik alanı (`div.post_text_inner`, `div.full_width_inner`)
   hedeflenerek temiz metin üretilir. Menü, footer, "Arel Duyurular" yan bloğu ve
   bağlantı yoğun gezinme listeleri atılır.

2. **Mevzuat metinleri** (mevzuat.gov.tr iframe'i, Resmî Gazete): Word'den dışa
   aktarılmış HTML'dir; her `<p>` bir paragraftır. Paragraf düzeyinde çıkarılır.

Tablolar okunabilir metne dönüştürülür; başlık satırı varsa her satır
"Sütun: değer | Sütun: değer" biçiminde yazılır (akademik takvim gibi tablolarda
her satır kendi başına anlamlı kalır).
"""

from __future__ import annotations

import copy
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime

from bs4 import BeautifulSoup, NavigableString, Tag

from app.processing.privacy import looks_like_personal_data
from app.utils.dates import parse_iso
from app.utils.text import clean_text, collapse_ws
from app.utils.urls import normalize_url

logger = logging.getLogger(__name__)

CONTENT_SELECTORS = (
    "div.post_text_inner", "div.full_width_inner", "div.content_inner",
    "article", "main", "div.entry-content", "div.content",
)
BOILERPLATE_SELECTORS = (
    "header", "footer", "nav", "aside", "script", "style", "noscript", "form", "iframe",
    "svg", "button", ".sidebar", ".widget", ".title_holder", ".breadcrumb", ".breadcrumbs",
    ".social_share_holder", ".blog_share", ".qode_social_share", "#respond", ".comment_holder",
    ".comments", ".post_info", ".blog_like", ".post_comments", ".latest_post_holder",
    ".blog_holder.masonry", ".qode-advanced-tabs-nav", ".vc_tta-tabs-list", ".screen-reader-text",
)
# Bu ifadeler ana içerikte görülürse menü/yan blok sızmış demektir.
LEAK_MARKERS = (
    "HIZLI ERİŞİM", "AKADEMİK PORTAL", "Arel Duyurular", "Tüm Duyurular İçin Tıklayın",
    "Tüm Etkinlikler İçin Tıklayın", "Tüm Basın Haberleri", "Arel’de Yaşam >", "Üniversite Hakkında >",
)
BLOCK_TAGS = {
    "p", "div", "section", "article", "ul", "ol", "li", "table", "tr", "blockquote", "pre",
    "h1", "h2", "h3", "h4", "h5", "h6", "dl", "dt", "dd", "figure", "figcaption", "header",
    "footer", "main", "hr", "address", "details", "summary",
}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
TITLE_SUFFIX_RE = re.compile(r"\s*[|–\-]\s*(İstanbul\s+)?Arel\s+Üniversitesi.*$", re.IGNORECASE)


@dataclass
class LinkInfo:
    url: str
    text: str


@dataclass
class HtmlExtraction:
    title: str
    text: str
    method: str
    published_at: datetime | None = None
    modified_at: datetime | None = None
    links: list[LinkInfo] = field(default_factory=list)
    removed_pii_tables: int = 0


# ---------------------------------------------------------------------------- yardımcılar
def table_to_text(table: Tag) -> str:
    """HTML tablosunu okunabilir metne çevirir."""
    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells = [collapse_ws(td.get_text(" ")) for td in tr.find_all(["td", "th"], recursive=False)]
        if not cells:
            cells = [collapse_ws(td.get_text(" ")) for td in tr.find_all(["td", "th"])]
        if any(cells):
            rows.append(cells)
    if not rows:
        return ""
    # Başlık satırı: en az iki dolu ve kısa hücreden oluşan ilk satır
    header_idx = None
    for i, row in enumerate(rows[:6]):
        filled = [c for c in row if c]
        if len(filled) >= 2 and len(filled) == len(row) and all(len(c) <= 40 for c in filled):
            header_idx = i
            break
    lines: list[str] = []
    for i, row in enumerate(rows):
        filled = [c for c in row if c]
        if not filled:
            continue
        if header_idx is not None and i > header_idx and len(row) == len(rows[header_idx]) and len(filled) > 1:
            header = rows[header_idx]
            lines.append(" | ".join(f"{h}: {c}" if h else c for h, c in zip(header, row) if c))
        else:
            lines.append(" | ".join(filled))
    return "\n".join(lines)


def is_layout_table(table: Tag) -> bool:
    """Tablo veri tablosu değil de sayfa yerleşimi için mi kullanılmış?

    Word'den dışa aktarılan mevzuat metinlerinde tüm yönetmelik çoğu zaman tek hücreli
    bir tablonun içindedir; böyle tablolar normal içerik gibi dolaşılmalıdır.
    """
    cells = table.find_all(["td", "th"])
    if len(cells) <= 2:
        return True
    longest = max((len(collapse_ws(c.get_text(" "))) for c in cells), default=0)
    return longest > 1200


def html_to_text(root: Tag) -> str:
    """Blok yapısını koruyarak düz metne çevirir (paragraflar arası boş satır)."""
    parts: list[str] = []

    def walk(node) -> None:
        if isinstance(node, NavigableString):
            if type(node).__name__ in ("Comment", "Doctype", "Declaration", "ProcessingInstruction"):
                return
            # HTML'de metin düğümündeki satır sonu yalnızca boşluktur.
            parts.append(str(node).replace("\n", " "))
            return
        if not isinstance(node, Tag):
            return
        name = node.name
        if name in ("script", "style", "noscript", "template"):
            return
        if name == "table" and not is_layout_table(node):
            text = table_to_text(node)
            if text:
                parts.append("\n\n" + text + "\n\n")
            return
        if name == "br":
            parts.append("\n")
            return
        if name in HEADING_TAGS:
            # Başlıklar "## " ile işaretlenir; parçalayıcı bölüm adını buradan alır.
            parts.append("\n\n## " if name in ("h1", "h2", "h3", "h4") else "\n\n")
        elif name == "li":
            parts.append("\n• ")
        elif name in BLOCK_TAGS:
            parts.append("\n\n" if name == "p" else "\n")
        for child in node.children:
            walk(child)
        if name in HEADING_TAGS or name == "p":
            parts.append("\n\n")
        elif name in BLOCK_TAGS:
            parts.append("\n")

    walk(root)
    raw = "".join(parts)
    lines = [collapse_ws(line) for line in raw.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"•\s*\n+", "• ", text)
    return clean_text(text)


def _link_density(el: Tag) -> tuple[float, int]:
    text_len = len(collapse_ws(el.get_text(" ")))
    if text_len == 0:
        return 0.0, 0
    links = el.find_all("a")
    link_len = sum(len(collapse_ws(a.get_text(" "))) for a in links)
    return link_len / text_len, len(links)


def remove_link_lists(root: Tag, min_links: int = 4, threshold: float = 0.75) -> None:
    """Bağlantı yoğun blokları (gezinme menüleri, yıl listeleri) siler."""
    for el in list(root.find_all(["ul", "ol", "nav", "div", "section", "p"])):
        if getattr(el, "decomposed", False) or el is root or el.parent is None:
            continue
        density, n_links = _link_density(el)
        if n_links >= min_links and density >= threshold:
            el.decompose()


def extract_links(root: Tag, base_url: str) -> list[LinkInfo]:
    links: list[LinkInfo] = []
    seen: set[str] = set()
    for a in root.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        try:
            url = normalize_url(href, base=base_url)
        except ValueError:
            continue
        if url in seen:
            continue
        seen.add(url)
        links.append(LinkInfo(url=url, text=collapse_ws(a.get_text(" ")) or a.get("title", "")))
    return links


def page_title(soup: BeautifulSoup) -> str:
    for selector in ("div.title_holder h1", "h1.entry-title", "h1"):
        el = soup.select_one(selector)
        if el and collapse_ws(el.get_text(" ")):
            return collapse_ws(el.get_text(" "))
    og = soup.find("meta", attrs={"property": "og:title"})
    if og and og.get("content"):
        return TITLE_SUFFIX_RE.sub("", collapse_ws(og["content"]))
    if soup.title and soup.title.string:
        return TITLE_SUFFIX_RE.sub("", collapse_ws(soup.title.string))
    return ""


def page_dates(soup: BeautifulSoup) -> tuple[datetime | None, datetime | None]:
    published = soup.find("meta", attrs={"property": "article:published_time"})
    modified = soup.find("meta", attrs={"property": "article:modified_time"})
    pub = parse_iso(published.get("content")) if published else None
    mod = parse_iso(modified.get("content")) if modified else None
    if pub is None:
        # Yoast JSON-LD yedeği
        for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
            try:
                data = json.loads(script.string or "{}")
            except ValueError:
                continue
            for node in data.get("@graph", [data]) if isinstance(data, dict) else []:
                if isinstance(node, dict) and node.get("datePublished"):
                    pub = parse_iso(node.get("datePublished"))
                    mod = mod or parse_iso(node.get("dateModified"))
                    break
    return pub, mod


def find_content_root(soup: BeautifulSoup) -> Tag:
    for selector in CONTENT_SELECTORS:
        el = soup.select_one(selector)
        if el is not None and len(collapse_ws(el.get_text(" "))) > 40:
            return el
    return soup.body or soup


def _has_leak(text: str) -> bool:
    return any(marker in text for marker in LEAK_MARKERS)


def _trafilatura_extract(html: str, url: str) -> str:
    try:
        import trafilatura

        result = trafilatura.extract(
            html, url=url, include_tables=True, include_comments=False, include_links=False,
            include_images=False, favor_recall=True, deduplicate=False, output_format="txt",
        )
        return clean_text(result or "")
    except Exception as exc:  # pragma: no cover - kütüphane hatası çıkarmayı durdurmamalı
        logger.debug("trafilatura başarısız", extra={"url": url, "error": str(exc)})
        return ""


# ---------------------------------------------------------------------------- ana fonksiyonlar
def extract_wordpress_page(html: str, url: str, *, strip_pii_tables: bool = True) -> HtmlExtraction:
    """arel.edu.tr sayfasının ana içeriğini çıkarır."""
    soup = BeautifulSoup(html, "lxml")
    title = page_title(soup)
    published_at, modified_at = page_dates(soup)

    root = copy.copy(find_content_root(soup))
    for selector in BOILERPLATE_SELECTORS:
        for el in root.select(selector):
            el.decompose()
    links = extract_links(root, url)  # bağlantı listeleri silinmeden önce (ek keşfi için)

    removed_tables = 0
    if strip_pii_tables:
        for table in root.find_all("table"):
            if looks_like_personal_data(table_to_text(table)):
                table.decompose()
                removed_tables += 1
    # Veri tablosu (ör. akademik takvim) içeren sayfalarda BS4 tercih edilir: trafilatura
    # tabloları "| a | b |" biçiminde verir ve satırın hangi sütuna ait olduğu bilgisi kaybolur.
    has_data_table = any(not is_layout_table(t) for t in root.find_all("table"))
    full_root = copy.copy(root)  # bağlantı listeleri silinmeden önceki hal
    remove_link_lists(root)
    bs4_text = html_to_text(root)
    if len(bs4_text) < 150:
        # "Kılavuzlar", "Formlar" gibi içeriği yalnızca belge bağlantılarından oluşan sayfalar:
        # bağlantı metinleri de içeriktir (hangi kılavuzların bulunduğunu söyler).
        bs4_text = html_to_text(full_root)
    bs4_text = re.sub(r"^#{1,6}[ \t]*$", "", bs4_text, flags=re.MULTILINE)  # boş başlık işaretleri
    bs4_text = re.sub(r"\n{3,}", "\n\n", bs4_text).strip()
    for prefix in (f"## {title}", title):
        if title and bs4_text.startswith(prefix):
            bs4_text = bs4_text[len(prefix):].lstrip()
            break

    traf_text = _trafilatura_extract(html, url)
    # trafilatura sonucu temizse ve içeriği kaybetmemişse tercih edilir; aksi halde BS4.
    use_traf = (
        len(traf_text) >= 200
        and not _has_leak(traf_text)
        and len(traf_text) >= 0.6 * len(bs4_text)
        and not removed_tables
        and not has_data_table
    )
    text, method = (traf_text, "trafilatura") if use_traf else (bs4_text, "bs4")
    if _has_leak(text):
        text = "\n".join(line for line in text.split("\n") if not _has_leak(line))
    return HtmlExtraction(
        title=title, text=text, method=method, published_at=published_at,
        modified_at=modified_at, links=links, removed_pii_tables=removed_tables,
    )


def extract_legal_html(html: str, url: str) -> HtmlExtraction:
    """mevzuat.gov.tr iframe'i veya Resmî Gazete sayfasından mevzuat metnini çıkarır."""
    soup = BeautifulSoup(html, "lxml")
    for el in soup(["script", "style", "noscript", "head"]):
        el.decompose()
    root = soup.body or soup
    text = html_to_text(root)
    # Her paragraf (<p>) ayrı bir satır olur; boş satırlar atılır.
    text = "\n".join(line.strip() for line in text.split("\n") if line.strip())
    title = ""
    for line in text.split("\n")[:6]:
        if "YÖNETMELİ" in line.upper() or "YÖNERGE" in line.upper():
            title = collapse_ws(line)
            break
    return HtmlExtraction(title=title, text=clean_text(text), method="legal_html")
