"""OpenAI sağlayıcısı. Anahtar: OPENAI_API_KEY (OpenAI uyumlu sunucular için OPENAI_BASE_URL)."""

from __future__ import annotations

from app.llm.base import LangChainProvider

# Akıl yürütme (reasoning) modelleri sıcaklık parametresini desteklemez.
_REASONING_PREFIXES = ("o1", "o3", "o4", "gpt-5")


class OpenAIProvider(LangChainProvider):
    name = "openai"

    def __init__(self, model: str, api_key: str | None, base_url: str | None = None,
                 temperature: float = 0.1, max_tokens: int = 1200, timeout: float = 90.0) -> None:
        super().__init__(model, temperature, max_tokens, timeout)
        self.api_key = api_key
        self.base_url = base_url

    def available(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "OPENAI_API_KEY tanımlı değil"
        return True, "hazır"

    def _build(self):
        from langchain_openai import ChatOpenAI

        kwargs = dict(model=self.model, api_key=self.api_key, max_tokens=self.max_tokens,
                      timeout=self.timeout, max_retries=2)
        if self.base_url:
            kwargs["base_url"] = self.base_url
        if not self.model.lower().startswith(_REASONING_PREFIXES):
            kwargs["temperature"] = self.temperature
        return ChatOpenAI(**kwargs)
