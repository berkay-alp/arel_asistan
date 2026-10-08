"""WordPress keşif yardımcıları: site haritası ve REST API.

Değişiklik tespiti için iki kaynak desteklenir:

1. **WordPress REST API** (`/wp-json/wp/v2/pages`, `/wp-json/wp/v2/posts`):
   erişilebiliyorsa her sayfa/yazının `modified_gmt` alanı kullanılır.
2. **Site haritası** (`/sitemap_index.xml`, `/sitemap.xml`, `/wp-sitemap.xml`,
   ayrıca robots.txt'deki `Sitemap:` satırları): her URL'nin `lastmod` alanı.

arel.edu.tr'de REST API kapalı (404) olduğundan pratikte Yoast site haritası
kullanılır; kod iki durumu da destekler. Site haritası ayrıca bir URL'nin
"sayfa" mı (page) yoksa "yazı" mı (post: duyuru, haber...) olduğunu söyler.
"""

from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime

from app.crawler.fetcher import Fetcher
from app.utils.dates import parse_iso
from app.utils.urls import normalize_url

logger = logging.getLogger(__name__)

SITEMAP_CANDIDATES = ("/sitemap_index.xml", "/sitemap.xml", "/wp-sitemap.xml")
_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


@dataclass
class SitemapEntry:
    url: str
    lastmod: datetime | None
    kind: str  # page | post | other


@dataclass
class WordPressIndex:
    """URL -> (lastmod, tür) eşlemesi."""

    entries: dict[str, SitemapEntry] = field(default_factory=dict)
    source: str = "none"  # rest | sitemap | none

    def lastmod(self, url: str) -> datetime | None:
        entry = self.entries.get(normalize_url(url))
        return entry.lastmod if entry else None

    def kind(self, url: str) -> str | None:
        entry = self.entries.get(normalize_url(url))
        return entry.kind if entry else None

    def is_page(self, url: str) -> bool:
        return self.kind(url) == "page"

    def is_post(self, url: str) -> bool:
        return self.kind(url) == "post"

    def __len__(self) -> int:
        return len(self.entries)


def _kind_from_sitemap_name(sitemap_url: str) -> str:
    name = sitemap_url.rsplit("/", 1)[-1].lower()
    if name.startswith("page-sitemap") or "posts-page" in name:
        return "page"
    if name.startswith("post-sitemap") or "posts-post" in name:
        return "post"
    return "other"


def parse_sitemap_xml(xml_bytes: bytes) -> tuple[list[tuple[str, datetime | None]], list[tuple[str, datetime | None]]]:
    """Site haritası XML'ini ayrıştırır -> (alt site haritaları, URL'ler)."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        logger.warning("site haritası ayrıştırılamadı", extra={"error": str(exc)})
        return [], []
    children: list[tuple[str, datetime | None]] = []
    urls: list[tuple[str, datetime | None]] = []
    tag = root.tag.replace(_NS, "")
    if tag == "sitemapindex":
        for sm in root.iter(f"{_NS}sitemap"):
            loc = (sm.findtext(f"{_NS}loc") or "").strip()
            if loc:
                children.append((loc, parse_iso(sm.findtext(f"{_NS}lastmod"))))
    elif tag == "urlset":
        for u in root.iter(f"{_NS}url"):
            loc = (u.findtext(f"{_NS}loc") or "").strip()
            if loc:
                urls.append((loc, parse_iso(u.findtext(f"{_NS}lastmod"))))
    return children, urls


class WordPressClient:
    """Bir WordPress sitesinin URL ve değişiklik bilgilerini toplar."""

    # Alt site haritası önbelleği: lastmod değişmediyse yeniden indirilmez (süreç ömrü boyunca).
    _child_cache: dict[str, tuple[datetime | None, list[tuple[str, datetime | None]]]] = {}

    def __init__(self, fetcher: Fetcher, base_url: str) -> None:
        self.fetcher = fetcher
        self.base_url = base_url.rstrip("/")

    # ------------------------------------------------------------------ REST API
    async def rest_api_available(self) -> bool:
        result = await self.fetcher.fetch(f"{self.base_url}/wp-json/wp/v2/pages?per_page=1&_fields=link", use_cache=False)
        available = result.ok and result.content_type == "application/json"
        logger.info("WordPress REST API kontrolü", extra={"available": available, "status": result.status})
        return available

    async def load_rest_index(self, max_pages: int = 60) -> dict[str, SitemapEntry]:
        """REST API'den sayfa ve yazıların `modified_gmt` bilgilerini toplar."""
        import json

        entries: dict[str, SitemapEntry] = {}
        for endpoint, kind in (("pages", "page"), ("posts", "post")):
            for page in range(1, max_pages + 1):
                url = (f"{self.base_url}/wp-json/wp/v2/{endpoint}?per_page=100&page={page}"
                       "&_fields=link,modified_gmt,date_gmt")
                result = await self.fetcher.fetch(url, use_cache=False)
                if not result.ok:
                    break
                try:
                    items = json.loads(result.text())
                except ValueError:
                    break
                if not items:
                    break
                for item in items:
                    link = item.get("link")
                    if link:
                        modified = parse_iso((item.get("modified_gmt") or "") + "Z" if item.get("modified_gmt") else None)
                        entries[normalize_url(link)] = SitemapEntry(normalize_url(link), modified, kind)
                if len(items) < 100:
                    break
        return entries

    # ------------------------------------------------------------------ Site haritası
    async def sitemap_roots(self) -> list[str]:
        roots: list[str] = []
        if self.fetcher.robots is not None:
            try:
                roots.extend(await self.fetcher.robots.sitemaps(self.base_url + "/"))
            except Exception:  # pragma: no cover - robots hatası keşfi durdurmamalı
                pass
        roots.extend(self.base_url + c for c in SITEMAP_CANDIDATES)
        seen, ordered = set(), []
        for r in roots:
            if r not in seen:
                seen.add(r)
                ordered.append(r)
        return ordered

    async def load_sitemap_index(self) -> dict[str, SitemapEntry]:
        entries: dict[str, SitemapEntry] = {}
        for root_url in await self.sitemap_roots():
            result = await self.fetcher.fetch(root_url, use_cache=False)
            if not result.ok or b"<" not in result.content[:200]:
                continue
            children, urls = parse_sitemap_xml(result.content)
            for loc, lastmod in urls:
                key = normalize_url(loc)
                entries[key] = SitemapEntry(key, lastmod, _kind_from_sitemap_name(root_url))
            for child_url, child_lastmod in children:
                kind = _kind_from_sitemap_name(child_url)
                if kind == "other":
                    continue  # kategori, etiket, galeri vb. haritalar gerekmez
                cached = self._child_cache.get(child_url)
                if cached and child_lastmod and cached[0] == child_lastmod:
                    child_urls = cached[1]
                else:
                    child_result = await self.fetcher.fetch(child_url, use_cache=False)
                    if not child_result.ok:
                        continue
                    _, child_urls = parse_sitemap_xml(child_result.content)
                    self._child_cache[child_url] = (child_lastmod, child_urls)
                for loc, lastmod in child_urls:
                    key = normalize_url(loc)
                    entries[key] = SitemapEntry(key, lastmod, kind)
            if entries:
                logger.info("site haritası yüklendi", extra={"root": root_url, "url_count": len(entries)})
                break  # ilk çalışan kök yeterli (diğer adaylar genelde aynı haritaya yönlenir)
        return entries

    async def build_index(self) -> WordPressIndex:
        """REST API varsa onu, yoksa site haritasını kullanarak indeks oluşturur."""
        try:
            if await self.rest_api_available():
                entries = await self.load_rest_index()
                if entries:
                    # REST yalnızca sayfa/yazıları verir; site haritası ek bilgi için yine okunur.
                    sitemap_entries = await self.load_sitemap_index()
                    for key, entry in sitemap_entries.items():
                        entries.setdefault(key, entry)
                    return WordPressIndex(entries, "rest")
            entries = await self.load_sitemap_index()
            return WordPressIndex(entries, "sitemap" if entries else "none")
        except Exception as exc:  # pragma: no cover - keşif hatası taramayı durdurmamalı
            logger.exception("WordPress indeksi oluşturulamadı", extra={"error": str(exc)})
            return WordPressIndex({}, "none")
