"""RAGAS uyumluluk katmanı.

1. ragas 0.4.x, LangChain 1.x ile birlikte gelen langchain-community 0.4'te kaldırılmış olan
   `langchain_community.chat_models.vertexai` modülünü içe aktarır. ragas bu sınıfı yalnızca
   "çoklu tamamlama destekleniyor mu?" isinstance kontrolünde kullanır. Modül yoksa yerine boş
   bir yer tutucu sınıf konur; bizim kullandığımız modeller (Gemini/Ollama/OpenAI/Anthropic) için
   davranış değişmez. ragas'ı içe aktarmadan önce `install()` çağrılmalıdır.
2. Küçük yerel yargıç modeller (ör. 4B) RAGAS'ın istediği JSON yapısını sık bozar (sarmalayıcısız liste,
   eksik alan). `schema_constrained_llm` her RAGAS isteminin içine gömülü JSON şemasını Ollama'nın
   yapılandırılmış çıktı özelliğine (`format=<şema>`) geçirir; çözümleme şemaya kısıtlandığı için çıktı
   her zaman ayrıştırılabilir olur.
"""

from __future__ import annotations

import importlib
import json
import re
import sys
import types

# ragas.prompt.PydanticPrompt._generate_output_signature: "...JSON Schema:\n{json.dumps(şema)}Do not use single quotes..."
OUTPUT_SCHEMA_RE = re.compile(r"as specified in JSON Schema:\n(\{.*?\})Do not use single quotes", re.S)


def extract_output_schema(prompt_text: str) -> dict | None:
    """RAGAS isteminden beklenen çıktının JSON şemasını çıkarır (bulunamazsa None)."""
    match = OUTPUT_SCHEMA_RE.search(prompt_text)
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        return None


def schema_constrained_llm(chat_model):
    """ChatOllama'yı, her istemde RAGAS'ın çıktı şemasını `format` olarak kullanan RAGAS LLM'ine sarar."""
    # ragas.llms'deki ad bir kullanımdan kaldırma sarmalayıcısıdır; alt sınıf için asıl sınıf gerekir
    from ragas.llms.base import LangchainLLMWrapper

    class SchemaConstrainedWrapper(LangchainLLMWrapper):
        async def agenerate_text(self, prompt, n=1, temperature=0.01, stop=None, callbacks=None):
            schema = extract_output_schema(prompt.to_string())
            if schema is None:
                return await super().agenerate_text(prompt, n=n, temperature=temperature, stop=stop,
                                                    callbacks=callbacks)
            if temperature is None:
                temperature = self.get_temperature(n=n)
            # Ortak nesneyi değiştirmemek için çağrıya özel kopya (eşzamanlı işlerde güvenli)
            llm = self.langchain_llm.model_copy(update={"format": schema, "temperature": temperature})
            result = await llm.agenerate_prompt(prompts=[prompt] * n, stop=stop, callbacks=callbacks)
            result.generations = [[g[0] for g in result.generations]]
            return result

    return SchemaConstrainedWrapper(chat_model)


def install() -> None:
    try:
        importlib.import_module("langchain_community.chat_models.vertexai")
    except ModuleNotFoundError:
        module = types.ModuleType("langchain_community.chat_models.vertexai")

        class ChatVertexAI:  # yer tutucu (isinstance kontrolü her zaman False döner)
            pass

        module.ChatVertexAI = ChatVertexAI
        sys.modules[module.__name__] = module
