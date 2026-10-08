"""robots.txt kurallarına uyum.

Her alan adı için robots.txt bir kez indirilir ve önbelleğe alınır. Davranış
RFC 9309'a göredir:
  * 2xx  -> kurallar ayrıştırılır ve uygulanır,
  * 4xx  -> robots.txt yok kabul edilir, her şeye izin verilir,
  * 5xx / ağ hatası / 429 / WAF doğrulama sayfası -> sunucuya ulaşılamadığı için bu
    çalıştırmada o alan adı taranmaz (tamamen yasak kabul edilir).
`Crawl-delay` belirtilmişse fetcher bu bekleme süresine de uyar.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

if TYPE_CHECKING:  # pragma: no cover
    from app.crawler.fetcher import Fetcher

logger = logging.getLogger(__name__)

# 4xx aralığında olsa da "dosya yok" değil "erişilemez" anlamına gelen kodlar: 429 (çok fazla istek) ve
# fetcher'ın WAF doğrulama sayfası için kullandığı dahili 499 kodu (fetcher.WAF_STATUS).
UNREACHABLE_STATUSES = frozenset({429, 499})


def _agent_token(user_agent: str) -> str:
    """'Mozilla/5.0 (compatible; X/1.0)' gibi değerlerden robots eşleşmesinde kullanılacak ürün adını çıkarır."""
    return user_agent.split("/")[0].strip() or user_agent


class RobotsCache:
    """Alan adı başına robots.txt ayrıştırıcılarını tutar."""

    def __init__(self, fetcher: "Fetcher") -> None:
        self._fetcher = fetcher
        self._parsers: dict[str, RobotFileParser] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    @staticmethod
    def _origin(url: str) -> str:
        parts = urlsplit(url)
        return f"{parts.scheme}://{parts.netloc}"

    async def _parser_for(self, url: str) -> RobotFileParser:
        origin = self._origin(url)
        if origin in self._parsers:
            return self._parsers[origin]
        lock = self._locks.setdefault(origin, asyncio.Lock())
        async with lock:
            if origin in self._parsers:
                return self._parsers[origin]
            robots_url = origin + "/robots.txt"
            parser = RobotFileParser(robots_url)
            result = await self._fetcher.fetch(robots_url, check_robots=False, use_cache=False)
            if result.ok:
                parser.parse(result.text().splitlines())
                logger.info("robots.txt okundu", extra={"origin": origin})
            elif 400 <= result.status < 500 and result.status not in UNREACHABLE_STATUSES:
                parser.allow_all = True
                logger.info("robots.txt bulunamadı, tüm yollara izin var",
                            extra={"origin": origin, "status": result.status})
            else:
                parser.disallow_all = True
                logger.warning("robots.txt alınamadı; bu alan adı bu turda taranmayacak",
                               extra={"origin": origin, "status": result.status, "error": result.error})
            self._parsers[origin] = parser
            return parser

    async def allowed(self, url: str, user_agent: str) -> bool:
        parser = await self._parser_for(url)
        return parser.can_fetch(_agent_token(user_agent), url)

    async def crawl_delay(self, url: str, user_agent: str) -> float | None:
        parser = await self._parser_for(url)
        delay = parser.crawl_delay(_agent_token(user_agent))
        return float(delay) if delay else None

    async def sitemaps(self, url: str) -> list[str]:
        parser = await self._parser_for(url)
        return list(parser.site_maps() or [])
