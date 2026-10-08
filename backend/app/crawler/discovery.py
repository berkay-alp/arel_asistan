"""Katmanlı URL keşfi.

Keşif grupları (her biri bir zamanlayıcı işine ve bir "katmana" karşılık gelir):

    mevzuat   (Katman 1)  Yönetmelik ve Yönergeler sayfası: "Yönetmelikler" bölümündeki
                          mevzuat.gov.tr / resmigazete.gov.tr bağlantıları ile "Yönergeler",
                          "Prosedürler", "İlkeler" bölümlerindeki tüm PDF'ler
    takvim    (Katman 2)  Akademik takvim sayfası ve güncel + önceki akademik yılın takvimleri
    ogrenci   (Katman 2)  ÖĞRENCİ menüsündeki el kitabı/kılavuz PDF'leri, Öğrenci İşleri Ofisi
                          ve alt sayfaları, Öğrenci Dekanlığı, ulaşım, yerleşkeler, kafe-restoran,
                          sağlık hizmetleri sayfaları
    duyuru    (Katman 3)  /duyurular/ listesindeki son N aylık duyurular (sayfalama destekli)
    akademik  (Katman 4)  Fakülte, enstitü ve yüksekokul ana sayfaları ile bölüm alt sayfaları

Kapsam dışı: giriş gerektiren sistemler (obs, webmail, arelnakit, akademisyen portalı),
görsel/video/sosyal medya, haberler ve "Basında Arel", İngilizce (/en/) sayfalar.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime

from bs4 import BeautifulSoup, Tag

from app.config import Settings
from app.crawler.fetcher import Fetcher
from app.crawler.mevzuat import is_legislation_url, resolve_fetch_url
from app.crawler.wordpress import WordPressIndex
from app.processing.html_extract import find_content_root
from app.processing.privacy import is_pii_attachment
from app.utils.dates import academic_year_start, months_ago, parse_turkish_date
from app.utils.text import ascii_fold, collapse_ws
from app.utils.urls import (
    is_document_url,
    is_pdf_url,
    is_same_site,
    is_skippable_asset,
    normalize_url,
    url_host,
)

logger = logging.getLogger(__name__)

GROUP_TIERS = {"mevzuat": 1, "takvim": 2, "ogrenci": 2, "duyuru": 3, "akademik": 4}
TIER_GROUPS = {1: ["mevzuat"], 2: ["takvim", "ogrenci"], 3: ["duyuru"], 4: ["akademik"]}
ALL_GROUPS = ["mevzuat", "takvim", "ogrenci", "duyuru", "akademik"]

BLOCKED_HOSTS = (
    "obs.arel.edu.tr", "webmail.arel.edu.tr", "arelnakit.arel.edu.tr", "akademisyen.arel.edu.tr",
    "uzem.arel.edu.tr", "areluzem.arel.edu.tr", "arelim.arel.edu.tr", "mail.arel.edu.tr",
)
EXCLUDED_PATH_RE = re.compile(
    r"^/(en|tr/en)/|/wp-admin|/wp-login|/wp-json|/feed/?$|/tag/|/category/|/author/|/page/\d+|"
    r"/haberler|/basinda-arel|/arel-medya|/arel-etkinlikler|/360-sanal-tur|/webmail|/iletisim/?$|"
    r"/galeri|/album|/video",
    re.IGNORECASE,
)
SOCIAL_HOSTS = ("facebook.com", "twitter.com", "x.com", "instagram.com", "youtube.com", "linkedin.com",
                "tiktok.com", "t.me", "wa.me", "flickr.com", "spotify.com")
# Akademik birim alt sayfalarında gürültü yaratan (kişi listesi vb.) sayfalar
ACADEMIC_NOISE_RE = re.compile(r"kadro|kurulu|temsilci|organizasyon|dekan-yardimci|yonetim-kadrosu|danisma-kurulu",
                               re.IGNORECASE)
SECTION_TYPES = (("yönetmelik", "yonetmelik"), ("yönerge", "yonerge"), ("prosedür", "prosedur"), ("ilke", "ilke"))
STUDENT_PAGE_KEYWORDS = {
    "ulasim": ("ulaşım", "/ulasim"),
    "yerleske": ("yerleşke", "/yerleskeler"),
    "kafe": ("kafe", "/kafeler"),
    "saglik": ("sağlık hizmetleri", "/saglik-hizmetleri"),
}
STUDENT_PAGE_FALLBACKS = [
    "https://arel.edu.tr/ogrenci-isleri-ofisi/",
    "https://arel.edu.tr/ogrenci-dekanligi/",
    "https://arel.edu.tr/ulasim-hizmetleri-iett-saatleri/",
    "https://arel.edu.tr/yerleskeler/",
    "https://arel.edu.tr/kafeler-ve-restoranlar-yemek_kafe_ve_restoran_hizmetleri/",
    "https://arel.edu.tr/saglik-hizmetleri/",
]
ACADEMIC_FALLBACKS = [
    "https://arel.edu.tr/tipfakultesi/", "https://arel.edu.tr/fen-edebiyat-fakultesi/",
    "https://arel.edu.tr/guzel-sanatlar-fakultesi/", "https://arel.edu.tr/iktisadi-ve-idari-bilimler-fakultesi/",
    "https://arel.edu.tr/iletisim-fakultesi/", "https://arel.edu.tr/mimarlik-fakultesi/",
    "https://arel.edu.tr/muhendislik-fakultesi/", "https://arel.edu.tr/saglik-bilimleri-fakultesi/",
    "https://arel.edu.tr/lisansustu-egitim-enstitusu/", "https://arel.edu.tr/yabanci-diller-yuksekokulu/",
    "https://arel.edu.tr/meslek-yuksekokulu/",
]
HANDBOOK_RE = re.compile(r"kitab|kılavuz|klavuz|rehber|broşür|brosur|katalog", re.IGNORECASE)


@dataclass
class DiscoveredDoc:
    """Keşfedilen, işlenecek bir belge."""

    url: str  # kanonik URL (tekilleştirme anahtarı)
    title: str
    source_type: str
    tier: int
    group: str
    kind: str = "html"  # html | pdf | mevzuat
    fetch_url: str | None = None
    parent_url: str | None = None
    published_at: datetime | None = None
    wp_modified: datetime | None = None
    follow_attachments: bool = False  # ana içerikteki PDF ekleri de indekslensin mi?
    parent_title: str | None = None

    @property
    def download_url(self) -> str:
        return self.fetch_url or self.url


@dataclass
class DiscoveryResult:
    docs: list[DiscoveredDoc] = field(default_factory=list)
    # Grubun başlangıç sayfası başarıyla okunduysa True; kaldırma tespiti yalnızca bu durumda yapılır.
    group_ok: dict[str, bool] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


def is_allowed_url(url: str) -> bool:
    """URL taranabilir mi? (alan adı, giriş sistemleri, dil, medya ve haber filtreleri)"""
    host = url_host(url)
    if not host:
        return False
    if any(host == h or host.endswith("." + h) for h in SOCIAL_HOSTS):
        return False
    if host in BLOCKED_HOSTS:
        return False
    if is_skippable_asset(url):
        return False
    path = re.sub(r"^https?://[^/]+", "", url)
    if is_same_site(url) and EXCLUDED_PATH_RE.search(path):
        return False
    # Ana site dışındaki *.arel.edu.tr alt alan adlarından yalnızca belge (PDF) kabul edilir.
    if host.endswith(".arel.edu.tr") and not is_document_url(url):
        return False
    return True


def classify_section(heading: str) -> str | None:
    folded = heading.lower()
    for keyword, source_type in SECTION_TYPES:
        if keyword in folded or ascii_fold(keyword) in ascii_fold(heading):
            return source_type
    return None


def upload_date_key(url: str) -> tuple[int, int]:
    """wp-content/uploads/YYYY/MM yolundan (yıl, ay) döndürür (yeni sürümü seçmek için)."""
    match = re.search(r"/uploads/(\d{4})/(\d{2})/", url)
    return (int(match.group(1)), int(match.group(2))) if match else (0, 0)


class Discoverer:
    """Keşif gruplarını çalıştırır."""

    def __init__(self, settings: Settings, fetcher: Fetcher, wp_index: WordPressIndex) -> None:
        self.settings = settings
        self.fetcher = fetcher
        self.wp = wp_index
        self.base = settings.site_base_url.rstrip("/")
        self._home_soup: BeautifulSoup | None = None

    # ------------------------------------------------------------------ ortak yardımcılar
    async def _soup(self, url: str) -> BeautifulSoup | None:
        result = await self.fetcher.fetch(url)
        if not result.ok:
            logger.warning("keşif sayfası okunamadı", extra={"url": url, "status": result.status})
            return None
        return BeautifulSoup(result.text(), "lxml")

    async def _home(self) -> BeautifulSoup | None:
        if self._home_soup is None:
            self._home_soup = await self._soup(self.base + "/")
        return self._home_soup

    def _menu_children(self, soup: BeautifulSoup, label_keyword: str) -> list[tuple[str, str]]:
        """Ana menüde etiketi `label_keyword` içeren öğenin alt bağlantıları (metin, url)."""
        key = ascii_fold(label_keyword)
        results: list[tuple[str, str]] = []
        seen: set[str] = set()
        for li in soup.select("li.menu-item"):
            anchor = li.find("a", recursive=False)
            if not anchor or ascii_fold(collapse_ws(anchor.get_text(" "))) != key:
                continue
            for a in li.select("ul a[href]"):
                href = a["href"].strip()
                if href.startswith("#"):
                    continue
                url = normalize_url(href, base=self.base + "/")
                if url not in seen:
                    seen.add(url)
                    results.append((collapse_ws(a.get_text(" ")), url))
        return results

    def _content_links(self, soup: BeautifulSoup, base_url: str) -> list[tuple[str, str]]:
        root = find_content_root(soup)
        links: list[tuple[str, str]] = []
        seen: set[str] = set()
        for a in root.find_all("a", href=True):
            href = a["href"].strip()
            if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
                continue
            url = normalize_url(href, base=base_url)
            if url in seen:
                continue
            seen.add(url)
            links.append((collapse_ws(a.get_text(" ")), url))
        return links

    def _doc(self, url: str, title: str, source_type: str, group: str, **kwargs) -> DiscoveredDoc:
        kind = kwargs.pop("kind", None) or ("pdf" if is_pdf_url(url) else "html")
        return DiscoveredDoc(
            url=url, title=title or url.rsplit("/", 2)[-2], source_type=source_type,
            tier=GROUP_TIERS[group], group=group, kind=kind,
            wp_modified=kwargs.pop("wp_modified", None) or self.wp.lastmod(url), **kwargs,
        )

    # ------------------------------------------------------------------ Katman 1
    async def discover_mevzuat(self) -> tuple[list[DiscoveredDoc], bool]:
        """Yönetmelik ve yönergeler sayfasındaki bölümleri dolaşır."""
        seed = normalize_url(self.settings.seed_url)
        soup = await self._soup(seed)
        if soup is None:
            return [], False
        root = find_content_root(soup)
        docs: dict[str, DiscoveredDoc] = {}
        current_type: str | None = None
        for el in root.descendants:
            if not isinstance(el, Tag):
                continue
            if el.name in ("h1", "h2", "h3", "h4", "h5", "h6"):
                current_type = classify_section(collapse_ws(el.get_text(" ")))
                continue
            if el.name != "a" or current_type is None or not el.get("href"):
                continue
            url = normalize_url(el["href"], base=seed)
            text = collapse_ws(el.get_text(" "))
            if current_type == "yonetmelik":
                if not is_legislation_url(url):
                    continue
                if url in docs:  # aynı bağlantıya bölünmüş metin (ör. "... Merkezi" + "Yönetmeliği")
                    docs[url].title = collapse_ws(f"{docs[url].title} {text}")
                    continue
                docs[url] = self._doc(url, text, "yonetmelik", "mevzuat", kind="mevzuat",
                                      fetch_url=resolve_fetch_url(url), parent_url=seed)
            elif is_pdf_url(url) and is_allowed_url(url):
                if url not in docs:
                    docs[url] = self._doc(url, text, current_type, "mevzuat", parent_url=seed)
        logger.info("mevzuat keşfi", extra={"count": len(docs)})
        return list(docs.values()), bool(docs)

    # ------------------------------------------------------------------ Katman 2: takvim
    async def discover_takvim(self) -> tuple[list[DiscoveredDoc], bool]:
        index_url = normalize_url(self.settings.calendar_url)
        soup = await self._soup(index_url)
        if soup is None:
            return [], False
        current = academic_year_start()
        years = {current - i for i in range(self.settings.calendar_years)}
        docs: dict[str, DiscoveredDoc] = {}
        for text, url in self._content_links(soup, index_url):
            if not is_same_site(url) or "takvim" not in url or not is_allowed_url(url):
                continue
            match = re.search(r"(20\d{2})-(20\d{2})", url)
            if match:
                start_year = int(match.group(1))
                if start_year not in years:
                    continue
                title = f"{match.group(1)}-{match.group(2)} Akademik Takvimi – {text}"
            elif "yaz-okulu" in url:
                title = f"Yaz Okulu Akademik Takvimi – {text}" if text else "Yaz Okulu Akademik Takvimi"
            else:
                continue
            if url not in docs:
                docs[url] = self._doc(url, title, "akademik_takvim", "takvim", parent_url=index_url)
        logger.info("akademik takvim keşfi", extra={"count": len(docs), "years": sorted(years)})
        return list(docs.values()), bool(docs)

    # ------------------------------------------------------------------ Katman 2: öğrenci
    async def discover_ogrenci(self) -> tuple[list[DiscoveredDoc], bool]:
        home = await self._home()
        docs: dict[str, DiscoveredDoc] = {}
        page_urls: list[tuple[str, str]] = []
        if home is not None:
            for text, url in self._menu_children(home, "ÖĞRENCİ"):
                if not is_allowed_url(url):
                    continue
                if is_pdf_url(url):
                    stype = "el_kitabi" if HANDBOOK_RE.search(text) else "sayfa"
                    docs[url] = self._doc(url, text, stype, "ogrenci")
                elif is_same_site(url):
                    page_urls.append((text, url))
            # Ulaşım, yerleşke, kafe ve sağlık sayfaları (menü etiketlerinden)
            for li_a in home.select("li.menu-item > a[href]"):
                text = collapse_ws(li_a.get_text(" "))
                url = normalize_url(li_a["href"], base=self.base + "/")
                for keyword, path_hint in STUDENT_PAGE_KEYWORDS.values():
                    if (keyword in text.lower() or path_hint in url) and is_same_site(url):
                        page_urls.append((text, url))
        for url in STUDENT_PAGE_FALLBACKS:
            page_urls.append(("", normalize_url(url)))

        # Tekilleştirilmiş sayfa listesi
        seen_pages: set[str] = set()
        ordered_pages: list[tuple[str, str]] = []
        for text, url in page_urls:
            if url not in seen_pages and is_allowed_url(url):
                seen_pages.add(url)
                ordered_pages.append((text, url))

        oio_url = normalize_url(STUDENT_PAGE_FALLBACKS[0])
        oio_ok = False
        for text, url in ordered_pages:
            docs.setdefault(url, self._doc(url, text, "sayfa", "ogrenci", follow_attachments=True))
        # Öğrenci İşleri Ofisi alt sayfaları (derinlik 1) + doğrudan bağlantılı PDF'ler
        soup = await self._soup(oio_url)
        if soup is not None:
            oio_ok = True
            for text, url in self._content_links(soup, oio_url):
                if not is_allowed_url(url) or url in docs:
                    continue
                if is_pdf_url(url):
                    if is_pii_attachment(text, url):
                        continue
                    stype = "el_kitabi" if HANDBOOK_RE.search(text) else "sayfa"
                    docs[url] = self._doc(url, text, stype, "ogrenci", parent_url=oio_url)
                elif is_same_site(url) and not self.wp.is_post(url):
                    docs[url] = self._doc(url, text, "sayfa", "ogrenci", parent_url=oio_url,
                                          follow_attachments=True)
        # Aynı adlı el kitaplarından yalnızca en yeni yüklemeyi tut.
        by_title: dict[str, DiscoveredDoc] = {}
        for doc in list(docs.values()):
            if doc.kind != "pdf" or doc.source_type != "el_kitabi":
                continue
            key = ascii_fold(doc.title)
            other = by_title.get(key)
            if other is None:
                by_title[key] = doc
            elif upload_date_key(doc.url) > upload_date_key(other.url):
                docs.pop(other.url, None)
                by_title[key] = doc
            else:
                docs.pop(doc.url, None)
        logger.info("öğrenci sayfaları keşfi", extra={"count": len(docs)})
        # Kaldırma tespiti için hem ana sayfa menüsü hem ÖİO sayfası okunabilmiş olmalı.
        return list(docs.values()), oio_ok and home is not None

    # ------------------------------------------------------------------ Katman 3: duyurular
    async def discover_duyuru(self) -> tuple[list[DiscoveredDoc], bool]:
        list_url = normalize_url(self.settings.announcements_url)
        cutoff = months_ago(self.settings.announcement_months)
        docs: dict[str, DiscoveredDoc] = {}
        page_url: str | None = list_url
        pages_read = 0
        ok = False
        while page_url and pages_read < 50:
            soup = await self._soup(page_url)
            if soup is None:
                break
            pages_read += 1
            items = soup.select("article")
            # Liste sayfası gerçekten duyuru içeriyorsa keşif başarılı sayılır (boş/engelli sayfa
            # yüzünden tüm duyuruların "kaldırıldı" işaretlenmesini önler).
            ok = ok or bool(items)
            newest_on_page: datetime | None = None
            for item in items:
                anchor = None
                heading = item.find(["h2", "h3", "h4", "h5"])
                if heading:
                    anchor = heading.find("a", href=True)
                anchor = anchor or item.find("a", href=True)
                if anchor is None:
                    continue
                url = normalize_url(anchor["href"], base=list_url)
                if not is_same_site(url) or not is_allowed_url(url):
                    continue
                time_el = item.find("time")
                published = parse_turkish_date(time_el.get_text(" ") if time_el else "")
                if published is None:
                    published = self.wp.lastmod(url)
                if published is None or published < cutoff:
                    continue
                newest_on_page = max(newest_on_page or published, published)
                title = collapse_ws((heading or anchor).get_text(" "))
                docs.setdefault(url, self._doc(url, title, "duyuru", "duyuru", published_at=published,
                                               follow_attachments=True, parent_url=list_url))
            # Sayfalama: "sonraki" bağlantısı (bu sayfadaki duyurular hâlâ pencere içindeyse)
            next_link = soup.select_one("a.next, a.next_page, .pagination a[rel=next], li.next a")
            page_url = None
            if next_link and next_link.get("href") and newest_on_page is not None:
                page_url = normalize_url(next_link["href"], base=list_url)
        logger.info("duyuru keşfi", extra={"count": len(docs), "pages": pages_read, "cutoff": cutoff.date().isoformat()})
        return list(docs.values()), ok

    # ------------------------------------------------------------------ Katman 4: akademik birimler
    async def discover_akademik(self) -> tuple[list[DiscoveredDoc], bool]:
        home = await self._home()
        unit_urls: list[tuple[str, str]] = []
        if home is not None:
            for text, url in self._menu_children(home, "AKADEMİK"):
                if is_same_site(url) and is_allowed_url(url) and not is_document_url(url):
                    unit_urls.append((text, url))
        if not unit_urls:
            unit_urls = [("", normalize_url(u)) for u in ACADEMIC_FALLBACKS]
        docs: dict[str, DiscoveredDoc] = {}
        all_ok = home is not None
        for text, unit_url in unit_urls:
            docs.setdefault(unit_url, self._doc(unit_url, text, "sayfa", "akademik"))
            soup = await self._soup(unit_url)
            if soup is None:
                all_ok = False  # bir birim okunamadıysa alt sayfaları eksik keşfedilmiştir
                continue
            for link_text, url in self._content_links(soup, unit_url):
                if url in docs or not is_same_site(url) or not is_allowed_url(url) or is_document_url(url):
                    continue
                # Duyuru/etkinlik/haber widget'larını elemek için yalnızca WordPress "sayfa"ları alınır.
                if self.wp.entries and not self.wp.is_page(url):
                    continue
                if ACADEMIC_NOISE_RE.search(url):
                    continue
                docs[url] = self._doc(url, link_text, "sayfa", "akademik", parent_url=unit_url)
        logger.info("akademik birim keşfi", extra={"count": len(docs), "units": len(unit_urls)})
        return list(docs.values()), all_ok

    # ------------------------------------------------------------------ hepsi
    async def discover(self, groups: list[str]) -> DiscoveryResult:
        result = DiscoveryResult()
        handlers = {
            "mevzuat": self.discover_mevzuat, "takvim": self.discover_takvim,
            "ogrenci": self.discover_ogrenci, "duyuru": self.discover_duyuru,
            "akademik": self.discover_akademik,
        }
        seen: set[str] = set()
        for group in groups:
            try:
                docs, ok = await handlers[group]()
            except Exception as exc:  # bir grubun hatası diğerlerini durdurmamalı
                logger.exception("keşif hatası", extra={"group": group})
                result.errors.append(f"{group}: {exc}")
                docs, ok = [], False
            result.group_ok[group] = ok
            for doc in docs:
                if doc.url not in seen:
                    seen.add(doc.url)
                    result.docs.append(doc)
        return result


def attachment_docs(parent: DiscoveredDoc, links, limit: int) -> tuple[list[DiscoveredDoc], int]:
    """Bir sayfanın ana içeriğindeki PDF eklerini (kişisel veri filtresiyle) belge olarak döndürür.

    Döndürür: (ek belgeleri, kişisel veri nedeniyle atlanan ek sayısı)
    """
    children: list[DiscoveredDoc] = []
    skipped = 0
    for link in links:
        url = link.url
        if not is_pdf_url(url) or not is_allowed_url(url) or url == parent.url:
            continue
        if is_pii_attachment(link.text, url, parent.title if parent.source_type == "duyuru" else None):
            skipped += 1
            continue
        label = link.text if link.text and len(link.text) > 3 and "tıkla" not in link.text.lower() else \
            url.rsplit("/", 1)[-1].rsplit(".", 1)[0].replace("-", " ")
        source_type = parent.source_type
        if parent.source_type == "sayfa" and HANDBOOK_RE.search(label):
            source_type = "el_kitabi"
        title = f"{parent.title} – {label}" if parent.source_type == "duyuru" else label
        children.append(DiscoveredDoc(
            url=url, title=title, source_type=source_type, tier=parent.tier, group=parent.group,
            kind="pdf", parent_url=parent.url, published_at=parent.published_at, parent_title=parent.title,
        ))
        if len(children) >= limit:
            break
    return children, skipped
