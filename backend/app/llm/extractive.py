"""Alıntı tabanlı yedek "sağlayıcı" (LLM gerektirmez).

API anahtarı tanımlı değilse veya LLM çağrısı başarısız olursa (kota, ağ hatası)
sistem tamamen susmak yerine en ilgili belge bölümlerini kaynaklarıyla birlikte
doğrudan alıntılar. Canlı demoda internet/kota sorununa karşı bir güvenlik ağıdır.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from app.indexing.types import SearchHit
from app.llm.base import ChatMessage, LLMProvider
from app.llm.prompts import _body_without_header, citation_label
from app.utils.text import truncate


class ExtractiveProvider(LLMProvider):
    name = "extractive"
    is_extractive = True

    def __init__(self) -> None:
        super().__init__("alinti")

    def available(self) -> tuple[bool, str]:
        return True, "LLM'siz alıntı modu"

    async def astream(self, messages: list[ChatMessage]) -> AsyncIterator[str]:  # pragma: no cover
        # Bu sağlayıcı doğrudan `answer_from_hits` ile kullanılır.
        yield ""

    @staticmethod
    def answer_from_hits(hits: list[SearchHit], reason: str | None = None) -> str:
        if not hits:
            return ""
        lines = []
        note = "Şu anda dil modeline erişilemediği için cevap, ilgili belge bölümlerinden doğrudan alıntılarla verilmiştir."
        if reason:
            note += f" ({reason})"
        lines.append(f"> ℹ️ {note}\n")
        best = hits[0]
        lines.append(f"**En ilgili hüküm** {citation_label(best.meta)}:\n")
        body = _body_without_header(best.text).strip()
        lines.append("> " + truncate(body, 900).replace("\n", "\n> ") + "\n")
        others = hits[1:4]
        if others:
            lines.append("**Diğer ilgili kaynaklar:**")
            for hit in others:
                snippet = truncate(_body_without_header(hit.text), 220)
                lines.append(f"- {citation_label(hit.meta)} — {snippet}")
        lines.append("\nKendi durumunuza ilişkin kesin bilgi için danışmanınıza veya Öğrenci İşleri Ofisi'ne başvurabilirsiniz.")
        return "\n".join(lines)
