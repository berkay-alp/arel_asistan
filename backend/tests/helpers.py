"""Test yardımcıları: sahte web sitesi, sahte LLM/reranker ve örnek belge üreticileri.

Testler internete bağlanmaz: tüm HTTP istekleri `httpx.MockTransport` ile bu
dosyadaki `MockSite` tarafından cevaplanır.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import AsyncIterator
from html import escape
from pathlib import Path

import httpx
import pymupdf

from app.indexing.types import SearchHit
from app.llm.base import ChatMessage, LLMProvider
from app.utils.text import tokenize_tr

FIXTURES = Path(__file__).parent / "fixtures"
SEED_URL = "https://arel.edu.tr/universite-hakkinda-yonetmelik-ve-yonergeler/"
MEVZUAT_LINK = "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=99999&MevzuatTur=8&MevzuatTertip=5"
MEVZUAT_IFRAME = ("https://www.mevzuat.gov.tr/anasayfa/MevzuatFihristDetayIframe"
                  "?MevzuatTur=8&MevzuatNo=99999&MevzuatTertip=5")
PDF_CIFT_ANADAL = "https://arel.edu.tr/wp-content/uploads/2026/09/Ornek-Cift-Anadal-Yonergesi.pdf"
PDF_ERASMUS = "https://arel.edu.tr/wp-content/uploads/2026/09/Ornek-Erasmus-Yonergesi.pdf"


def sample_regulation_text() -> str:
    return (FIXTURES / "ornek_yonetmelik.txt").read_text(encoding="utf-8")


def make_pdf(paragraphs: list[str]) -> bytes:
    """Türkçe karakterli basit bir PDF üretir (her paragraf ayrı satır bloğu)."""
    doc = pymupdf.open()
    page = doc.new_page()
    html = "".join(f"<p>{escape(p)}</p>" for p in paragraphs)
    page.insert_htmlbox(pymupdf.Rect(50, 50, 545, 800), html)
    data = doc.tobytes()
    doc.close()
    return data


def cift_anadal_pdf(extra: str | None = None) -> bytes:
    paragraphs = [
        "T.C. İSTANBUL AREL ÜNİVERSİTESİ ÖRNEK ÇİFT ANADAL YÖNERGESİ",
        "Amaç",
        "MADDE 1 – (1) Bu Yönergenin amacı çift anadal programlarına ilişkin esasları düzenlemektir.",
        "Başvuru koşulları",
        "MADDE 2 – (1) Çift anadal programına başvurabilmek için öğrencinin genel ağırlıklı not ortalamasının "
        "(GANO) 4,00 üzerinden en az 3,00 olması gerekir.",
        "Yürürlük",
        "MADDE 3 – (1) Bu Yönerge Senato kararıyla yürürlüğe girer.",
    ]
    if extra:
        paragraphs.insert(5, extra)
    return make_pdf(paragraphs)


def erasmus_pdf() -> bytes:
    return make_pdf([
        "ÖRNEK ERASMUS+ PROGRAM UYGULAMA YÖNERGESİ",
        "Amaç",
        "MADDE 1 – (1) Bu yönerge Erasmus+ öğrenim hareketliliğinin esaslarını düzenler.",
        "Öğrenci seçimi",
        "MADDE 2 – (1) Erasmus başvurusu yapabilmek için lisans öğrencilerinin akademik not ortalamasının "
        "en az 2,20 olması gerekir.",
        "Yürürlük",
        "MADDE 3 – (1) Bu yönerge Senato kararıyla yürürlüğe girer.",
    ])


def mevzuat_iframe_html(extra_whitespace: bool = False) -> str:
    """Word çıktısını taklit eden, tek hücreli yerleşim tablosuna sarılmış yönetmelik HTML'i."""
    lines = sample_regulation_text().strip().split("\n")
    body = "\n".join(f"<p class=MsoNormal>{escape(line)}</p>" for line in lines)
    spacer = "\n\n   " if extra_whitespace else ""
    return (f"<html><head><meta charset='utf-8'></head><body><div class=WordSection1>{spacer}"
            f"<table class=MsoNormalTable><tr><td>{body}</td></tr></table></div></body></html>")


def seed_page_html(include_erasmus: bool = True, sidebar_note: str = "") -> str:
    erasmus = (f'<li><a href="{PDF_ERASMUS.replace("https://", "http://www.")}">Örnek Erasmus Yönergesi</a></li>'
               if include_erasmus else "")
    return f"""<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8">
<title>Yönetmelik ve Yönergeler – İstanbul Arel Üniversitesi</title></head><body>
<header><nav><ul class="menu"><li class="menu-item"><a href="#">HIZLI ERİŞİM</a></li></ul></nav></header>
<div class="content"><div class="content_inner"><div class="title_holder"><h1>Yönetmelik ve Yönergeler</h1></div>
<div class="full_width"><div class="full_width_inner">
<h5>ÜNİVERSİTE HAKKINDA</h5><a href="/wp-content/uploads/2024/12/Stratejik-Plan.pdf">Stratejik Plan</a>
<h3>Yönetmelikler</h3>
<ul><li><a href="{MEVZUAT_LINK.replace('&', '&amp;')}">İstanbul Arel Üniversitesi Örnek Eğitim-Öğretim ve Sınav Yönetmeliği</a></li></ul>
<h3>Yönergeler</h3>
<ul><li><a href="{PDF_CIFT_ANADAL}">Örnek Çift Anadal Yönergesi</a></li>{erasmus}</ul>
<h3>Prosedürler</h3><ul></ul>
</div></div></div></div>
<aside class="sidebar"><h1>Arel Duyurular</h1><a href="/duyuru-1/">Duyuru 1 {escape(sidebar_note)}</a></aside>
<footer>Üniversite Hakkında &gt; Kalite</footer></body></html>"""


class MockSite:
    """Bellekte çalışan sahte web sitesi (ETag ile koşullu GET destekler)."""

    def __init__(self) -> None:
        self.pages: dict[str, tuple[int, bytes, dict[str, str]]] = {}
        self.log: list[tuple[str, int]] = []

    def set(self, url: str, body: bytes | str, *, status: int = 200,
            content_type: str = "text/html; charset=utf-8", etag: bool = True) -> None:
        data = body.encode("utf-8") if isinstance(body, str) else body
        headers = {"content-type": content_type}
        if etag:
            headers["etag"] = '"' + hashlib.md5(data).hexdigest()[:12] + '"'
        self.pages[url] = (status, data, headers)

    def remove(self, url: str) -> None:
        self.pages.pop(url, None)

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        entry = self.pages.get(url)
        if entry is None:
            self.log.append((url, 404))
            return httpx.Response(404, text="bulunamadı", request=request)
        status, data, headers = entry
        if headers.get("etag") and request.headers.get("if-none-match") == headers["etag"]:
            self.log.append((url, 304))
            return httpx.Response(304, headers=headers, request=request)
        self.log.append((url, status))
        return httpx.Response(status, content=data, headers=headers, request=request)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)

    def statuses_for(self, url: str) -> list[int]:
        return [s for u, s in self.log if u == url]


def build_default_site() -> MockSite:
    """Katman 1 keşfi için yeterli küçük bir site."""
    site = MockSite()
    site.set("https://arel.edu.tr/robots.txt", "User-agent: *\nDisallow: /wp-admin/\n", content_type="text/plain")
    site.set(SEED_URL, seed_page_html(), etag=False)  # WordPress HTML'de ETag yok
    site.set(MEVZUAT_IFRAME, mevzuat_iframe_html(), etag=False)
    site.set(PDF_CIFT_ANADAL, cift_anadal_pdf(), content_type="application/pdf")
    site.set(PDF_ERASMUS, erasmus_pdf(), content_type="application/pdf")
    return site


class FakeLLM(LLMProvider):
    """Bağlamdaki ilk kaynak etiketini alıntılayan deterministik sahte LLM."""

    name = "fake"

    def __init__(self, condensed: str | None = None) -> None:
        super().__init__("fake-model")
        self.calls: list[list[ChatMessage]] = []
        self.condensed = condensed

    def available(self) -> tuple[bool, str]:
        return True, "hazır"

    async def astream(self, messages: list[ChatMessage]) -> AsyncIterator[str]:
        self.calls.append(messages)
        prompt = messages[-1].content
        if prompt.rstrip().endswith("Bağımsız soru:"):
            yield self.condensed or re.search(r"Yeni (?:soru|mesaj): (.*)", prompt).group(1)
            return
        if prompt.rstrip().endswith("Turkish:"):
            yield "Bütünleme sınavına kimler girebilir?"
            return
        if prompt.rstrip().endswith("Sorgu:"):
            yield re.search(r"Soru: (.*)", prompt).group(1)
            return
        if prompt.rstrip().endswith("Özet:"):  # değişiklik özeti: farktaki ilk maddeyi anar
            label = re.search(r"^(\S.*?) (?:\(|—)", prompt.split("Değişiklikler:")[1].strip(), re.MULTILINE)
            yield f"- {label.group(1) if label else 'Belge'}: kural güncellendi."
            return
        citation = re.search(r"Kaynak gösterimi: (\[.*?\])", prompt)
        parts = ["Yönetmeliğe göre ", "genel kural şudur ", citation.group(1) if citation else "[?]", "."]
        if "<<ONERILER>>" in prompt:  # öneriler cevabın sonunda, parçalara bölünmüş işaretle
            parts += ["\n\n<<ONER", "ILER>> Raporlu günler devamsızlıktan sayılır mı? | ", "Yaz öğretiminde devam zorunlu mu?"]
        for part in parts:
            yield part


class FakeReranker:
    """Sorgu-metin kelime örtüşmesine göre 0-1 skor veren sahte reranker."""

    name = "fake-reranker"

    def rerank(self, query: str, hits: list[SearchHit], top_n: int | None = None,
               extra_queries: list[str] | None = None) -> list[SearchHit]:
        q = set(tokenize_tr(query))
        for hit in hits:
            overlap = len(q & set(tokenize_tr(hit.text))) / max(len(q), 1)
            hit.rerank_score = overlap
            hit.score = overlap
        ranked = sorted(hits, key=lambda h: h.score, reverse=True)
        return ranked[:top_n] if top_n else ranked
