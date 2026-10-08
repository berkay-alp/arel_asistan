"""Sağlayıcıdan bağımsız LLM arayüzü.

Uygulamanın geri kalanı yalnızca `LLMProvider` arayüzünü bilir:

    async for parca in llm.astream(mesajlar): ...
    cevap = await llm.agenerate(mesajlar)

Gemini, OpenAI, Anthropic ve Ollama sağlayıcıları LangChain sohbet modelleri
üzerinden bu arayüzü uygular (RAG çatısı olarak LangChain kullanıldığından
tutarlılık sağlanır; RAGAS değerlendirmesi de aynı modelleri kullanabilir).
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Literal

logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """LLM çağrısı başarısız oldu (anahtar yok, kota, ağ hatası...)."""


@dataclass
class ChatMessage:
    role: Literal["system", "user", "assistant"]
    content: str


def _to_langchain(messages: list[ChatMessage]):
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

    mapping = {"system": SystemMessage, "user": HumanMessage, "assistant": AIMessage}
    return [mapping[m.role](content=m.content) for m in messages]


def chunk_text(chunk: Any) -> str:
    """LangChain mesaj parçasından düz metni çıkarır (içerik str veya blok listesi olabilir)."""
    content = getattr(chunk, "content", chunk)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") in (None, "text"):
                parts.append(block.get("text", ""))
        return "".join(parts)
    return str(content or "")


class LLMProvider(ABC):
    """Tüm sağlayıcıların temel sınıfı."""

    name: str = "base"
    is_extractive: bool = False

    def __init__(self, model: str) -> None:
        self.model = model

    @property
    def label(self) -> str:
        return f"{self.name}:{self.model}"

    @abstractmethod
    def available(self) -> tuple[bool, str]:
        """(kullanılabilir mi, açıklama)"""

    @abstractmethod
    def astream(self, messages: list[ChatMessage]) -> AsyncIterator[str]:
        """Cevabı parça parça üretir."""

    async def agenerate(self, messages: list[ChatMessage]) -> str:
        parts = [part async for part in self.astream(messages)]
        return "".join(parts).strip()

    def as_langchain(self):
        """Altta yatan LangChain sohbet modeli (RAGAS için)."""
        raise NotImplementedError

    def new_langchain(self):
        """Önbelleğe alınmamış yeni bir LangChain sohbet modeli.

        Async HTTP istemcileri oluşturuldukları olay döngüsüne bağlıdır; modeli başka bir döngüde
        (ör. RAGAS'ın kendi döngüsünde) kullanmak için yeni örnek gerekir.
        """
        raise NotImplementedError


class LangChainProvider(LLMProvider):
    """LangChain sohbet modelini saran ortak uygulama."""

    def __init__(self, model: str, temperature: float, max_tokens: int, timeout: float) -> None:
        super().__init__(model)
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self._chat = None

    @abstractmethod
    def _build(self):
        """LangChain sohbet modelini oluşturur."""

    def as_langchain(self):
        if self._chat is None:
            self._chat = self._build()
        return self._chat

    def new_langchain(self):
        return self._build()

    async def astream(self, messages: list[ChatMessage]) -> AsyncIterator[str]:
        ok, reason = self.available()
        if not ok:
            raise LLMError(reason)
        chat = self.as_langchain()
        try:
            async for chunk in chat.astream(_to_langchain(messages)):
                text = chunk_text(chunk)
                if text:
                    yield text
        except LLMError:
            raise
        except Exception as exc:
            logger.warning("LLM çağrısı başarısız", extra={"provider": self.label, "error": str(exc)[:300]})
            raise LLMError(f"{self.label}: {type(exc).__name__}: {str(exc)[:200]}") from exc
