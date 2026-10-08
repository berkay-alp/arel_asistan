"""LLM katmanı: sağlayıcı fabrikası.

`.env` içindeki `LLM_PROVIDER` (gemini | openai | anthropic | ollama | extractive) ve
`LLM_MODEL` ayarlarına göre doğru sağlayıcıyı oluşturur.
"""

from __future__ import annotations

from app.config import Settings
from app.llm.anthropic import AnthropicProvider
from app.llm.base import ChatMessage, LLMError, LLMProvider
from app.llm.extractive import ExtractiveProvider
from app.llm.gemini import GeminiProvider
from app.llm.ollama import OllamaProvider
from app.llm.openai import OpenAIProvider


def build_llm(settings: Settings, provider: str | None = None, model: str | None = None) -> LLMProvider:
    """Ayarlara göre LLM sağlayıcısı oluşturur."""
    provider = (provider or settings.llm_provider).lower()
    model = model or (settings.effective_llm_model if provider == settings.llm_provider else None)
    common = dict(temperature=settings.llm_temperature, max_tokens=settings.llm_max_tokens,
                  timeout=settings.llm_timeout)
    from app.config import DEFAULT_LLM_MODELS

    model = model or DEFAULT_LLM_MODELS.get(provider, "")
    if provider == "gemini":
        fallbacks = [m.strip() for m in settings.gemini_fallback_models.split(",") if m.strip()]
        return GeminiProvider(model, settings.google_api_key, fallback_models=fallbacks,
                              thinking_budget=settings.gemini_thinking_budget, **common)
    if provider == "openai":
        return OpenAIProvider(model, settings.openai_api_key, settings.openai_base_url, **common)
    if provider == "anthropic":
        return AnthropicProvider(model, settings.anthropic_api_key, **common)
    if provider == "ollama":
        return OllamaProvider(model, settings.ollama_base_url, **common)
    if provider == "extractive":
        return ExtractiveProvider()
    raise ValueError(f"Bilinmeyen LLM sağlayıcısı: {provider}")


__all__ = ["build_llm", "ChatMessage", "LLMError", "LLMProvider", "ExtractiveProvider"]
