"""İndeksleme ve arama katmanlarının ortak veri tipleri."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SearchHit:
    """Arama sonucundaki bir chunk ve farklı aşamalardaki skorları."""

    chunk_id: str
    text: str
    meta: dict[str, Any] = field(default_factory=dict)
    score: float = 0.0  # son aşamanın skoru (sıralama bu alana göre)
    vector_score: float | None = None  # kosinüs benzerliği
    vector_rank: int | None = None
    bm25_score: float | None = None
    bm25_rank: int | None = None
    rrf_score: float | None = None
    rerank_score: float | None = None
    priority_boost: float = 0.0

    @property
    def document_id(self) -> int | None:
        value = self.meta.get("document_id")
        return int(value) if value is not None else None

    def debug_scores(self) -> dict[str, Any]:
        return {
            "vector": None if self.vector_score is None else round(self.vector_score, 4),
            "vector_rank": self.vector_rank,
            "bm25": None if self.bm25_score is None else round(self.bm25_score, 3),
            "bm25_rank": self.bm25_rank,
            "rrf": None if self.rrf_score is None else round(self.rrf_score, 5),
            "rerank": None if self.rerank_score is None else round(self.rerank_score, 4),
            "boost": round(self.priority_boost, 3),
            "final": round(self.score, 4),
        }
