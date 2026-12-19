"""Google Gemini sağlayıcısı (varsayılan). Anahtar: GOOGLE_API_KEY (veya GEMINI_API_KEY).

Hız için varsayılan model `gemini-3.5-flash`tır ve "düşünme" adımı kapatılır (`thinking_budget=0`): RAG cevabı
bağlamdaki metni özetlediğinden düşünmeye gerek yoktur; açıkken cevap 3-15 sn sürüyor ve model zaman zaman
kontrol listelerini cevaba yazıyordu. Kapalıyken ilk kelime ~1 sn'de gelir.

Ücretsiz anahtarlarda her modelin ayrı bir günlük kotası vardır (ör. gemini-3.5-flash için günde 20 istek) ve
modeller zaman zaman "high demand" (503) verir. Bu yüzden modeller bir zincir halinde denenir:
  * 503 / anlık yoğunlukta aynı model kısa bir beklemeyle bir kez daha denenir,
  * kotası dolan (429) model, hata mesajındaki süre boyunca (çoğunlukla gün sonuna kadar) atlanır,
  * yoğun veya zaman aşımına uğrayan model beş dakika atlanır,
  * ilk kelime FIRST_TOKEN_TIMEOUT_S içinde gelmezse sıradaki modele geçilir,
  * henüz hiç kelime üretilmemişse sıradaki modele (GEMINI_FALLBACK_MODELS) geçilir; hepsi başarısız olursa
    hat alıntı moduna düşer.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import AsyncIterator

from app.llm.base import ChatMessage, LangChainProvider, LLMError, _to_langchain, chunk_text

logger = logging.getLogger(__name__)

QUOTA_MARKERS = ("429", "RESOURCE_EXHAUSTED", "Too Many Requests", "quota")
BUSY_MARKERS = ("503", "UNAVAILABLE", "high demand", "overloaded", "DeadlineExceeded")
RETRY_DELAY_S = 0.5
# Yoğun (503) veya zaman aşımına uğrayan model 5 dk atlanır: yoğunluk genellikle dakikalarca sürer ve kısa
# bekleme her soruda aynı modelin yeniden beklenmesine (ilk kelimede +8-12 sn) yol açıyordu.
BUSY_COOLDOWN_S = 300.0
QUOTA_COOLDOWN_S = 300.0  # hata mesajında süre yoksa
FIRST_TOKEN_TIMEOUT_S = 8.0
_RETRY_AFTER_RE = re.compile(r"retry(?:Delay|_delay| in)?\W{0,4}(\d+(?:\.\d+)?)\s*s", re.IGNORECASE)


class GeminiProvider(LangChainProvider):
    name = "gemini"

    def __init__(self, model: str, api_key: str | None, temperature: float = 0.1,
                 max_tokens: int = 1200, timeout: float = 90.0, fallback_models: list[str] | None = None,
                 thinking_budget: int | None = 0) -> None:
        super().__init__(model, temperature, max_tokens, timeout)
        self.api_key = api_key
        self.fallback_models = [m for m in (fallback_models or []) if m and m != model]
        self.thinking_budget = thinking_budget
        self._chats: dict[str, object] = {}
        self._cooldown_until: dict[str, float] = {}  # model -> bu zamana kadar atla (time.monotonic)
        self.last_model: str | None = None  # son cevabı üreten model (yedeğe geçildiyse farklıdır)

    def available(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "GOOGLE_API_KEY tanımlı değil"
        return True, "hazır"

    def _build(self, model: str | None = None):
        from langchain_google_genai import ChatGoogleGenerativeAI

        model = model or self.model
        extra = {}
        if self.thinking_budget is not None and "lite" not in model:
            extra["thinking_budget"] = self.thinking_budget
        return ChatGoogleGenerativeAI(
            model=model, google_api_key=self.api_key, temperature=self.temperature,
            max_output_tokens=self.max_tokens, timeout=self.timeout,
            # Yedek model varsa kütüphanenin uzun yeniden denemeleri yerine aşağıdaki hızlı zincir kullanılır
            max_retries=0 if self.fallback_models else 2, **extra,
        )

    def _chat_for(self, model: str):
        if model == self.model:
            return self.as_langchain()
        if model not in self._chats:
            self._chats[model] = self._build(model)
        return self._chats[model]

    def _models_in_order(self) -> list[str]:
        """Bekleme süresi dolmamış modeller sona atılır (hepsi beklemedeyse yine de denenir)."""
        now = time.monotonic()
        chain = [self.model, *self.fallback_models]
        ready = [m for m in chain if self._cooldown_until.get(m, 0) <= now]
        return ready + [m for m in chain if m not in ready]

    def _cool_down(self, model: str, exc: Exception) -> None:
        text = str(exc)
        if any(marker in text for marker in QUOTA_MARKERS):
            match = _RETRY_AFTER_RE.search(text)
            seconds = float(match.group(1)) if match else QUOTA_COOLDOWN_S
            self._cooldown_until[model] = time.monotonic() + seconds
            logger.warning("Gemini modelinin kotası doldu, bir süre atlanacak",
                           extra={"model": model, "seconds": int(seconds)})
        elif any(marker in text for marker in BUSY_MARKERS) or isinstance(exc, asyncio.TimeoutError):
            self._cooldown_until[model] = time.monotonic() + BUSY_COOLDOWN_S

    async def astream(self, messages: list[ChatMessage]) -> AsyncIterator[str]:
        ok, reason = self.available()
        if not ok:
            raise LLMError(reason)
        errors: list[str] = []
        attempts = [(m, 0) for m in self._models_in_order()]
        i = 0
        while i < len(attempts):
            model, retry = attempts[i]
            produced = False
            stream = self._chat_for(model).astream(_to_langchain(messages)).__aiter__()
            try:
                while True:
                    try:
                        # İlk kelime belirli sürede gelmezse model yoğun sayılır ve sıradakine geçilir
                        chunk = await (asyncio.wait_for(stream.__anext__(), FIRST_TOKEN_TIMEOUT_S)
                                       if not produced else stream.__anext__())
                    except StopAsyncIteration:
                        break
                    text = chunk_text(chunk)
                    if text:
                        produced = True
                        yield text
                self.last_model = model
                return
            except Exception as exc:
                message = f"{model}: {type(exc).__name__}: {str(exc)[:160]}"
                if produced:  # cevabın ortasında kesildi; baştan başka modelle yazmak tekrar üretir
                    raise LLMError(message) from exc
                errors.append(message)
                quota = any(marker in str(exc) for marker in QUOTA_MARKERS)
                busy = any(marker in str(exc) for marker in BUSY_MARKERS)
                if retry == 0 and busy and not quota:
                    await asyncio.sleep(RETRY_DELAY_S)  # anlık yoğunluk: kısa beklemeyle bir kez daha
                    attempts.insert(i + 1, (model, 1))
                else:
                    self._cool_down(model, exc)
                    logger.warning("Gemini modeli yanıt vermedi, yedeğe geçiliyor", extra={"error": message})
                i += 1
            finally:
                close = getattr(stream, "aclose", None)
                if close is not None:
                    try:
                        await close()
                    except Exception:  # pragma: no cover
                        pass
        raise LLMError("; ".join(errors))
