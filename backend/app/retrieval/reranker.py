"""Cross-encoder reranker (varsayılan `BAAI/bge-reranker-v2-m3`).

Hibrit aramanın ilk 20 adayı (sorgu, chunk) çiftleri halinde cross-encoder'a verilir;
model ikisini birlikte okuyarak 0-1 arası bir ilgililik skoru üretir. Bi-encoder
(embedding) aramasından daha isabetli ama daha yavaştır; bu yüzden yalnızca aday
kümesine uygulanır. En iyi 5 chunk LLM'e bağlam olarak verilir.
"""

from __future__ import annotations

import logging
import threading

from app.indexing.embedder import resolve_device
from app.indexing.types import SearchHit

logger = logging.getLogger(__name__)


class Reranker:
    def __init__(self, model_name: str, device: str = "auto", max_length: int = 512, batch_size: int = 16) -> None:
        from sentence_transformers import CrossEncoder

        self.name = model_name
        self.device = resolve_device(device)
        self.batch_size = batch_size
        logger.info("reranker yükleniyor", extra={"model": model_name, "device": self.device})
        self.model = CrossEncoder(model_name, device=self.device, max_length=max_length)
        if self.device.startswith("cuda"):
            self.model.model.half()
        self._lock = threading.Lock()

    def score(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        with self._lock:
            scores = self.model.predict([(query, t) for t in texts], batch_size=self.batch_size,
                                        show_progress_bar=False, convert_to_numpy=True)
        return [float(s) for s in scores]

    def rerank(self, query: str, hits: list[SearchHit], top_n: int | None = None,
               extra_queries: list[str] | None = None) -> list[SearchHit]:
        """Adayları yeniden sıralar. `extra_queries` verilirse skorlar sorgular arasında ortalanır."""
        texts = [h.text for h in hits]
        scores = self.score(query, texts)
        for extra in extra_queries or []:
            other = self.score(extra, texts)
            scores = [a + b for a, b in zip(scores, other)]
        divisor = 1 + len(extra_queries or [])
        scores = [s / divisor for s in scores]
        for hit, score in zip(hits, scores):
            hit.rerank_score = score
            hit.score = score
        ranked = sorted(hits, key=lambda h: h.score, reverse=True)
        return ranked[:top_n] if top_n else ranked
