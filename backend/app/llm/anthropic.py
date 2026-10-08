"""Anthropic (Claude) sağlayıcısı. Anahtar: ANTHROPIC_API_KEY."""

from __future__ import annotations

from app.llm.base import LangChainProvider


class AnthropicProvider(LangChainProvider):
    name = "anthropic"

    def __init__(self, model: str, api_key: str | None, temperature: float = 0.1,
                 max_tokens: int = 1200, timeout: float = 90.0) -> None:
        super().__init__(model, temperature, max_tokens, timeout)
        self.api_key = api_key

    def available(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "ANTHROPIC_API_KEY tanımlı değil"
        return True, "hazır"

    def _build(self):
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(
            model=self.model, api_key=self.api_key, temperature=self.temperature,
            max_tokens=self.max_tokens, default_request_timeout=self.timeout, max_retries=2,
        )
