"""Google Gemini sağlayıcısı (varsayılan). Anahtar: GOOGLE_API_KEY (veya GEMINI_API_KEY)."""

from __future__ import annotations

from app.llm.base import LangChainProvider


class GeminiProvider(LangChainProvider):
    name = "gemini"

    def __init__(self, model: str, api_key: str | None, temperature: float = 0.1,
                 max_tokens: int = 1200, timeout: float = 90.0) -> None:
        super().__init__(model, temperature, max_tokens, timeout)
        self.api_key = api_key

    def available(self) -> tuple[bool, str]:
        if not self.api_key:
            return False, "GOOGLE_API_KEY tanımlı değil"
        return True, "hazır"

    def _build(self):
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=self.model, google_api_key=self.api_key, temperature=self.temperature,
            max_output_tokens=self.max_tokens, timeout=self.timeout, max_retries=2,
        )
