"""Google Gemini sağlayıcısı (varsayılan). Anahtar: GOOGLE_API_KEY (veya GEMINI_API_KEY).

Hız için varsayılan model `gemini-3.5-flash-lite`tır (düşünme adımı yok, ~1 sn'de cevap). Model geçici olarak
yoğunsa ("high demand" / 503) veya hata verirse, henüz hiçbir kelime üretilmemişse sıradaki yedek modele
(GEMINI_FALLBACK_MODELS) geçilir; hepsi başarısız olursa hat alıntı moduna düşer.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator

from app.llm.base import ChatMessage, LangChainProvider, LLMError, _to_langchain, chunk_text

logger = logging.getLogger(__name__)


class GeminiProvider(LangChainProvider):
    name = "gemini"

    def __init__(self, model: str, api_key: str | None, temperature: float = 0.1,
                 max_tokens: int = 1200, timeout: float = 90.0, fallback_models: list[str] | None = None) -> None:
        super().__init__(model, temperature, max_tokens, timeout)
        self.api_key = api_key
        self.fallback_models = [m for m in (fallback_models or []) if m and m != model]
        self._chats: dict[str, object] = {}

    def available(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "GOOGLE_API_KEY tanımlı değil"
        return True, "hazır"

    def _build(self, model: str | None = None):
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=model or self.model, google_api_key=self.api_key, temperature=self.temperature,
            max_output_tokens=self.max_tokens, timeout=self.timeout,
            # Yedek model varsa yoğun modelde uzun yeniden denemeler yerine hızla sıradakine geçilir
            max_retries=0 if self.fallback_models else 2,
        )

    def _chat_for(self, model: str):
        if model == self.model:
            return self.as_langchain()
        if model not in self._chats:
            self._chats[model] = self._build(model)
        return self._chats[model]

    async def astream(self, messages: list[ChatMessage]) -> AsyncIterator[str]:
        ok, reason = self.available()
        if not ok:
            raise LLMError(reason)
        errors: list[str] = []
        for model in [self.model, *self.fallback_models]:
            produced = False
            try:
                async for chunk in self._chat_for(model).astream(_to_langchain(messages)):
                    text = chunk_text(chunk)
                    if text:
                        produced = True
                        yield text
                return
            except Exception as exc:
                message = f"{model}: {type(exc).__name__}: {str(exc)[:160]}"
                if produced:  # cevabın ortasında kesildi; baştan başka modelle yazmak tekrar üretir
                    raise LLMError(message) from exc
                errors.append(message)
                logger.warning("Gemini modeli yanıt vermedi, yedeğe geçiliyor", extra={"error": message})
        raise LLMError("; ".join(errors))
