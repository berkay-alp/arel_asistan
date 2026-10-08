"""Ollama sağlayıcısı (yerel model, API anahtarı gerektirmez). Adres: OLLAMA_BASE_URL."""

from __future__ import annotations

import time

import httpx

from app.llm.base import LangChainProvider


class OllamaProvider(LangChainProvider):
    name = "ollama"

    def __init__(self, model: str, base_url: str, temperature: float = 0.1,
                 max_tokens: int = 1200, timeout: float = 90.0, num_ctx: int = 8192) -> None:
        super().__init__(model, temperature, max_tokens, timeout)
        self.base_url = base_url.rstrip("/")
        self.num_ctx = num_ctx
        self._checked_at = 0.0
        self._status: tuple[bool, str] = (False, "kontrol edilmedi")

    def available(self) -> tuple[bool, str]:
        # Sunucu kontrolü 30 sn önbelleğe alınır.
        if time.monotonic() - self._checked_at < 30:
            return self._status
        try:
            response = httpx.get(f"{self.base_url}/api/tags", timeout=3)
            names = {m.get("name") for m in response.json().get("models", [])}
            if self.model in names or f"{self.model}:latest" in names:
                self._status = (True, "hazır")
            else:
                self._status = (False, f"Ollama'da '{self.model}' modeli yok (ollama pull {self.model})")
        except Exception as exc:
            self._status = (False, f"Ollama sunucusuna ulaşılamadı ({self.base_url}): {type(exc).__name__}")
        self._checked_at = time.monotonic()
        return self._status

    def _build(self):
        from langchain_ollama import ChatOllama

        # reasoning=False: "düşünme" modunu kapatır (Qwen3.x gibi modellerde gecikmeyi azaltır).
        return ChatOllama(
            model=self.model, base_url=self.base_url, temperature=self.temperature,
            num_predict=self.max_tokens, num_ctx=self.num_ctx, reasoning=False,
        )
