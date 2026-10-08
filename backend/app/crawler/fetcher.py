"""Nazik, asenkron HTTP istemcisi.

Kurallar:
  * açıklayıcı User-Agent (alan adına göre geçersiz kılınabilir),
  * alan adı başına en fazla `requests_per_second` istek (varsayılan 1/sn),
  * toplam eşzamanlılık en fazla `max_concurrency` (varsayılan 2),
  * zaman aşımı + üstel geri çekilmeli yeniden deneme (ağ hataları, 429, 5xx),
  * koşullu GET (If-None-Match / If-Modified-Since) -> 304 ise içerik indirilmez,
  * 4xx/5xx yanıtları yapılandırılmış olarak loglanır,
  * robots.txt kontrolü.
"""

from __future__ import annotations

import asyncio
import logging
import random
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import httpx

from app.config import Settings
from app.crawler.robots import RobotsCache
from app.utils.urls import host_matches, url_host

logger = logging.getLogger(__name__)

RETRY_STATUSES = {408, 425, 429, 500, 502, 503, 504}
_META_CHARSET_RE = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?([A-Za-z0-9_\-]+)""", re.IGNORECASE)
# Web uygulama güvenlik duvarı (WAF) doğrulama/CAPTCHA sayfalarının imzaları. Bu sayfalar 200
# koduyla döner; gerçek içerik sanılıp indekslenmemeleri gerekir.
WAF_SIGNATURES = (
    b"User validation required", b"captcha_resp", b"<title>Validation request",
    b"Attention Required! | Cloudflare", b"cf-chl-", b"Request Rejected", b"The requested URL was rejected",
)
WAF_STATUS = 499  # dahili kod: WAF doğrulama sayfası


def looks_like_waf_challenge(content: bytes, content_type: str) -> bool:
    if not content or len(content) > 30_000 or "html" not in content_type:
        return False
    head = content[:30_000]
    return any(sig in head for sig in WAF_SIGNATURES)


@dataclass
class FetchResult:
    """Bir HTTP isteğinin sonucu."""

    url: str
    final_url: str
    status: int  # 0 = ağ hatası / robots engeli
    content: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)
    error: str | None = None
    not_modified: bool = False
    elapsed_ms: int = 0

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "").split(";")[0].strip().lower()

    @property
    def etag(self) -> str | None:
        return self.headers.get("etag")

    @property
    def last_modified(self) -> str | None:
        return self.headers.get("last-modified")

    @property
    def is_pdf(self) -> bool:
        return self.content_type == "application/pdf" or self.content[:5] == b"%PDF-"

    def text(self) -> str:
        """İçeriği doğru karakter kodlamasıyla çözer (başlık -> meta etiketi -> utf-8 -> cp1254)."""
        charset = None
        match = re.search(r"charset=([\w\-]+)", self.headers.get("content-type", ""), re.IGNORECASE)
        if match:
            charset = match.group(1)
        if not charset:
            meta = _META_CHARSET_RE.search(self.content[:4096])
            if meta:
                charset = meta.group(1).decode("ascii", "ignore")
        candidates = [c for c in (charset, "utf-8", "cp1254") if c]
        for enc in candidates:
            try:
                return self.content.decode(enc)
            except (LookupError, UnicodeDecodeError):
                continue
        return self.content.decode("utf-8", errors="replace")


class DomainRateLimiter:
    """Alan adı başına istekler arasında en az `1/rps` saniye bekletir.

    Ayrıca her `pause_every` istekte bir `pause_seconds` saniyelik mola verir: bazı güvenlik
    duvarları (arel.edu.tr'deki gibi) hız düşük olsa bile kısa sürede çok sayıda isteği tarama
    olarak işaretler; molalar zaman penceresindeki toplam istek sayısını sınırlar.
    """

    def __init__(self, requests_per_second: float, pause_every: int = 0, pause_seconds: float = 0.0) -> None:
        self.min_interval = 1.0 / max(requests_per_second, 0.01)
        self.pause_every = pause_every
        self.pause_seconds = pause_seconds
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._last: dict[str, float] = {}
        self._counts: dict[str, int] = defaultdict(int)

    async def wait(self, domain: str, extra_delay: float | None = None) -> None:
        interval = max(self.min_interval, extra_delay or 0.0)
        async with self._locks[domain]:
            self._counts[domain] += 1
            if self.pause_every and self._counts[domain] > 1 and (self._counts[domain] - 1) % self.pause_every == 0:
                logger.info("nazik tarama molası", extra={"domain": domain, "seconds": self.pause_seconds,
                                                         "requests": self._counts[domain] - 1})
                await asyncio.sleep(self.pause_seconds)
            now = time.monotonic()
            wait_for = self._last.get(domain, 0.0) + interval - now
            if wait_for > 0:
                await asyncio.sleep(wait_for)
            self._last[domain] = time.monotonic()


class Fetcher:
    """Tarama boyunca paylaşılan HTTP istemcisi (bir tarama turu için oluşturulur)."""

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.settings = settings
        self.client = httpx.AsyncClient(
            follow_redirects=True,
            timeout=httpx.Timeout(settings.request_timeout, connect=15.0),
            transport=transport,
            headers={
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/pdf,*/*;q=0.8",
                "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.5",
            },
        )
        self.semaphore = asyncio.Semaphore(settings.max_concurrency)
        self.rate_limiter = DomainRateLimiter(settings.requests_per_second, settings.crawl_pause_every,
                                              settings.crawl_pause_seconds)
        self.robots = RobotsCache(self) if settings.respect_robots else None
        self._cache: dict[str, FetchResult] = {}
        self.stats: Counter[str] = Counter()
        # Devre kesici: WAF doğrulama sayfası dönen alan adlarına bu turda başka istek gönderilmez.
        self.blocked_domains: set[str] = set()

    async def __aenter__(self) -> "Fetcher":
        return self

    async def __aexit__(self, *exc) -> None:
        await self.close()

    async def close(self) -> None:
        await self.client.aclose()

    def user_agent_for(self, url: str) -> str:
        host = url_host(url)
        for domain, agent in self.settings.user_agent_overrides.items():
            if host_matches(host, domain):
                return agent
        return self.settings.user_agent

    def cached(self, url: str) -> FetchResult | None:
        return self._cache.get(url)

    async def fetch(
        self,
        url: str,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
        use_cache: bool = True,
        check_robots: bool = True,
    ) -> FetchResult:
        """URL'yi indirir. Koşullu başlıklar verilirse ve içerik değişmemişse 304 döner."""
        conditional = bool(etag or last_modified)
        if use_cache and not conditional and url in self._cache:
            self.stats["cache_hit"] += 1
            return self._cache[url]

        domain = url_host(url)
        if domain in self.blocked_domains:
            self.stats["waf_skipped"] += 1
            return FetchResult(url=url, final_url=url, status=WAF_STATUS,
                               error="WAF doğrulaması nedeniyle bu turda istek gönderilmedi")
        agent = self.user_agent_for(url)
        crawl_delay = None
        if check_robots and self.robots is not None:
            if not await self.robots.allowed(url, agent):
                self.stats["robots_blocked"] += 1
                logger.warning("robots.txt engeli", extra={"url": url})
                return FetchResult(url=url, final_url=url, status=0, error="robots.txt tarafından engellendi")
            crawl_delay = await self.robots.crawl_delay(url, agent)

        headers = {"User-Agent": agent}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified

        max_bytes = self.settings.max_download_mb * 1024 * 1024
        last_error = "bilinmeyen hata"
        for attempt in range(self.settings.max_retries + 1):
            retry_after: float | None = None
            async with self.semaphore:
                await self.rate_limiter.wait(domain, crawl_delay)
                started = time.monotonic()
                try:
                    response = await self.client.get(url, headers=headers)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    last_error = f"{type(exc).__name__}: {exc}"
                    self.stats["network_error"] += 1
                    logger.warning("ağ hatası", extra={"url": url, "attempt": attempt + 1, "error": last_error})
                else:
                    elapsed = int((time.monotonic() - started) * 1000)
                    resp_headers = {k.lower(): v for k, v in response.headers.items()}
                    status = response.status_code
                    self.stats[f"status_{status}"] += 1
                    if status == 304:
                        return FetchResult(url=url, final_url=str(response.url), status=304,
                                           headers=resp_headers, not_modified=True, elapsed_ms=elapsed)
                    if status in RETRY_STATUSES and attempt < self.settings.max_retries:
                        last_error = f"HTTP {status}"
                        retry_after = _parse_retry_after(resp_headers.get("retry-after"))
                        logger.warning("geçici HTTP hatası, yeniden denenecek",
                                       extra={"url": url, "status": status, "attempt": attempt + 1})
                    elif status >= 400:
                        logger.warning("HTTP hatası", extra={"url": url, "status": status})
                        return FetchResult(url=url, final_url=str(response.url), status=status,
                                           headers=resp_headers, error=f"HTTP {status}", elapsed_ms=elapsed)
                    else:
                        content = response.content
                        if looks_like_waf_challenge(content, resp_headers.get("content-type", "")):
                            # Sunucu bizi doğrulamaya aldı: içerik indekslenmez, alan adı bu turda bırakılır.
                            self.blocked_domains.add(domain)
                            self.stats["waf_challenge"] += 1
                            logger.error("WAF doğrulama sayfası alındı; bu alan adına bu turda başka istek gönderilmeyecek",
                                         extra={"url": url, "domain": domain})
                            return FetchResult(url=url, final_url=str(response.url), status=WAF_STATUS,
                                               headers=resp_headers, error="WAF doğrulama (CAPTCHA) sayfası")
                        if len(content) > max_bytes:
                            logger.warning("dosya çok büyük, atlandı", extra={"url": url, "bytes": len(content)})
                            return FetchResult(url=url, final_url=str(response.url), status=413,
                                               headers=resp_headers, error="dosya boyutu sınırı aşıldı")
                        result = FetchResult(url=url, final_url=str(response.url), status=status,
                                             content=content, headers=resp_headers, elapsed_ms=elapsed)
                        if not conditional:
                            self._cache[url] = result
                        return result
            # Üstel geri çekilme (+ küçük rastgele sapma)
            delay = retry_after or (self.settings.retry_backoff_base * (2 ** attempt) + random.uniform(0, 0.5))
            await asyncio.sleep(min(delay, 60.0))

        logger.error("istek başarısız", extra={"url": url, "error": last_error})
        return FetchResult(url=url, final_url=url, status=0, error=last_error)


class OfflineFetcher:
    """Daha önce kaydedilmiş ham dosyalardan (data/raw/files) içerik sunar; ağa çıkmaz.

    Çıkarıcı/parçalayıcı iyileştirildiğinde siteyi yeniden taramadan belgeleri yeniden işlemek
    için kullanılır (`python -m app.cli reprocess`).
    """

    def __init__(self, files: dict[str, "object"]) -> None:
        self.files = files  # indirme adresi -> Path
        self.stats: Counter[str] = Counter()
        self.blocked_domains: set[str] = set()
        self.robots = None

    async def __aenter__(self) -> "OfflineFetcher":
        return self

    async def __aexit__(self, *exc) -> None:
        return None

    async def fetch(self, url: str, **_kwargs) -> FetchResult:
        path = self.files.get(url)
        if path is None:
            self.stats["offline_missing"] += 1
            return FetchResult(url=url, final_url=url, status=0, error="ham dosya bulunamadı (çevrimdışı mod)")
        data = path.read_bytes()
        content_type = "application/pdf" if path.suffix == ".pdf" else "text/html; charset=utf-8"
        self.stats["offline_hit"] += 1
        return FetchResult(url=url, final_url=url, status=200, content=data, headers={"content-type": content_type})


def _parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None
