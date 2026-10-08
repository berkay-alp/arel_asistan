"""Nazik fetcher testleri: hız sınırı molası, User-Agent seçimi, WAF algılama, koşullu GET."""

from __future__ import annotations

import asyncio
import time

import httpx

from app.config import Settings
from app.crawler.fetcher import WAF_STATUS, DomainRateLimiter, Fetcher, looks_like_waf_challenge
from app.crawler.robots import UNREACHABLE_STATUSES


def test_her_n_istekte_bir_mola_verilir():
    async def scenario() -> float:
        limiter = DomainRateLimiter(1000, pause_every=2, pause_seconds=0.2)
        started = time.monotonic()
        for _ in range(5):  # 2. ve 4. istekten sonra mola
            await limiter.wait("arel.edu.tr")
        return time.monotonic() - started

    assert asyncio.run(scenario()) >= 0.4


def test_alan_adina_gore_user_agent():
    fetcher = Fetcher(Settings(_env_file=None))
    try:
        assert "Bot" in fetcher.user_agent_for("https://arel.edu.tr/akademik-takvim/")
        assert "Bot" not in fetcher.user_agent_for("https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=1")
        assert fetcher.user_agent_for("https://resmigazete.gov.tr/eskiler/x.htm").startswith("AREL-Asistan/1.0")
    finally:
        asyncio.run(fetcher.close())


def test_waf_dogrulama_sayfasi_algilanir():
    captcha = b"<html><title>Validation request</title><h3>User validation required to continue..</h3></html>"
    assert looks_like_waf_challenge(captcha, "text/html")
    assert not looks_like_waf_challenge(b"<html><title>Akademik Takvim</title></html>", "text/html")
    assert not looks_like_waf_challenge(captcha, "application/pdf")


def test_kosullu_get_304_ve_waf_devre_kesici(tmp_path):
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path == "/belge.pdf":
            if request.headers.get("if-none-match") == '"v1"':
                return httpx.Response(304)
            return httpx.Response(200, content=b"%PDF-1.4", headers={"etag": '"v1"', "content-type": "application/pdf"})
        return httpx.Response(200, text="<title>Validation request</title>User validation required",
                              headers={"content-type": "text/html"})

    async def scenario():
        settings = Settings(_env_file=None, data_dir=tmp_path, requests_per_second=1000, max_retries=0,
                            crawl_pause_every=0)
        async with Fetcher(settings, transport=httpx.MockTransport(handler)) as fetcher:
            first = await fetcher.fetch("https://arel.edu.tr/belge.pdf")
            again = await fetcher.fetch("https://arel.edu.tr/belge.pdf", etag=first.etag)
            blocked = await fetcher.fetch("https://arel.edu.tr/sayfa/")
            skipped = await fetcher.fetch("https://arel.edu.tr/baska-sayfa/")
            return first, again, blocked, skipped, fetcher.blocked_domains

    first, again, blocked, skipped, blocked_domains = asyncio.run(scenario())
    assert first.ok and first.etag == '"v1"'
    assert again.not_modified and again.status == 304
    assert blocked.status == WAF_STATUS and blocked_domains == {"arel.edu.tr"}
    assert skipped.status == WAF_STATUS
    assert "https://arel.edu.tr/baska-sayfa/" not in calls  # devre kesici: istek hiç gönderilmedi


def test_robots_erisilemezse_alan_adi_taranmaz(tmp_path):
    """WAF doğrulama sayfası veya 429 dönen robots.txt "yok" değil "erişilemez" sayılır (RFC 9309: tamamen yasak)."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "arel.edu.tr":
            return httpx.Response(200, text="<title>Validation request</title>User validation required",
                                  headers={"content-type": "text/html"})
        if request.url.host == "www.mevzuat.gov.tr":
            return httpx.Response(429)
        return httpx.Response(404)  # robots.txt gerçekten yok -> her şeye izin

    async def scenario() -> list[bool]:
        settings = Settings(_env_file=None, data_dir=tmp_path, requests_per_second=1000, max_retries=0,
                            crawl_pause_every=0)
        async with Fetcher(settings, transport=httpx.MockTransport(handler)) as fetcher:
            urls = ("https://arel.edu.tr/akademik-takvim/", "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=1",
                    "https://resmigazete.gov.tr/eskiler/x.htm")
            return [await fetcher.robots.allowed(url, settings.user_agent) for url in urls]

    assert asyncio.run(scenario()) == [False, False, True]
    assert WAF_STATUS in UNREACHABLE_STATUSES
