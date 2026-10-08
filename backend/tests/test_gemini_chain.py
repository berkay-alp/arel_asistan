"""Gemini model zinciri: kota/yoğunluk hatalarında yedeğe geçiş ve bekleme listesi; akıştaki önerilerin ayrılması."""

from __future__ import annotations

import asyncio

from app.llm.base import ChatMessage
from app.llm.gemini import GeminiProvider
from app.retrieval.pipeline import SuggestionSplitter


class FakeChat:
    def __init__(self, errors: list[Exception] | None = None, text: str = "cevap") -> None:
        self.errors = list(errors or [])
        self.text = text
        self.calls = 0

    async def astream(self, _messages):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        for word in self.text.split(" "):
            yield type("Chunk", (), {"content": word + " "})()


def _provider(chats: dict[str, FakeChat]) -> GeminiProvider:
    provider = GeminiProvider("model-a", "anahtar", fallback_models=["model-b"])
    provider._chat_for = lambda model: chats[model]  # gerçek API yerine sahte modeller
    return provider


def _run(provider: GeminiProvider) -> str:
    async def collect():
        return "".join([part async for part in provider.astream([ChatMessage("user", "soru")])])
    return asyncio.run(collect())


def test_kotasi_dolan_model_atlanir_ve_yedek_kullanilir():
    quota = Exception("429 RESOURCE_EXHAUSTED Quota exceeded ... 'retryDelay': '3600s'")
    chats = {"model-a": FakeChat([quota]), "model-b": FakeChat(text="yedek cevap")}
    provider = _provider(chats)
    assert _run(provider).strip() == "yedek cevap" and provider.last_model == "model-b"
    _run(provider)  # ikinci soru: kotası dolan model hiç denenmez
    assert chats["model-a"].calls == 1 and chats["model-b"].calls == 2


def test_anlik_yogunlukta_ayni_model_bir_kez_daha_denenir():
    chats = {"model-a": FakeChat([Exception("503 UNAVAILABLE high demand")], text="asıl cevap"),
             "model-b": FakeChat(text="yedek")}
    provider = _provider(chats)
    assert _run(provider).strip() == "asıl cevap" and chats["model-b"].calls == 0


def test_oneriler_cevaptan_ayrilir():
    splitter = SuggestionSplitter()
    parts = ["Teorik derslerde %70 [Yönetmelik, Madde 25].", "\n\n**<<ONE", "RILER>>** Rapor sayılır mı? | Yaz ",
             "okulunda devam zorunlu mu? | NA notu ne?"]
    text = "".join(splitter.feed(p) for p in parts)
    rest, suggestions = splitter.finish()
    assert text + rest == "Teorik derslerde %70 [Yönetmelik, Madde 25]."
    assert suggestions == ["Rapor sayılır mı?", "Yaz okulunda devam zorunlu mu?", "NA notu ne?"]


def test_isaretsiz_cevap_aynen_akar():
    splitter = SuggestionSplitter()
    text = "".join(splitter.feed(p) for p in ["a < b ise", " devam eder.\n"])
    rest, suggestions = splitter.finish()
    assert text + rest == "a < b ise devam eder.\n" and suggestions == []
