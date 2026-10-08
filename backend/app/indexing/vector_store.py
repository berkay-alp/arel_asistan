"""ChromaDB vektör deposu (diske yazan kalıcı mod).

Her embedding modeli için ayrı koleksiyon kullanılır (`arel_intfloat_multilingual_e5_large`
gibi); böylece model değiştirildiğinde eski vektörlerle karışma olmaz. Benzerlik ölçüsü
kosinüstür; dönen skor `1 - uzaklık` = kosinüs benzerliğidir.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import numpy as np

from app.indexing.types import SearchHit
from app.utils.text import slugify

logger = logging.getLogger(__name__)

_BATCH = 256


def collection_name_for(model_name: str, prefix: str = "arel") -> str:
    """Chroma koleksiyon adı kurallarına (3-63 karakter, harf/rakam/_-.) uygun ad üretir."""
    name = f"{prefix}_{slugify(model_name)}"
    return name[:63].strip("_-.") or "arel_default"


def _clean_meta(meta: dict[str, Any]) -> dict[str, Any]:
    """Chroma yalnızca str/int/float/bool kabul eder; None atılır, diğerleri JSON'a çevrilir."""
    clean: dict[str, Any] = {}
    for key, value in meta.items():
        if value is None:
            continue
        if isinstance(value, (str, int, float, bool)):
            clean[key] = value
        else:
            clean[key] = json.dumps(value, ensure_ascii=False, default=str)
    return clean


class VectorStore:
    """ChromaDB koleksiyonu üzerinde ince bir sarmalayıcı."""

    def __init__(self, path: Path | None, collection_name: str) -> None:
        import chromadb
        from chromadb.config import Settings as ChromaSettings

        chroma_settings = ChromaSettings(anonymized_telemetry=False, allow_reset=True)
        if path is None:
            self.client = chromadb.EphemeralClient(settings=chroma_settings)
        else:
            path.mkdir(parents=True, exist_ok=True)
            self.client = chromadb.PersistentClient(path=str(path), settings=chroma_settings)
        self.collection_name = collection_name
        self.collection = self._open_collection(collection_name)

    def _open_collection(self, name: str):
        try:
            return self.client.get_or_create_collection(
                name=name, configuration={"hnsw": {"space": "cosine"}}, embedding_function=None
            )
        except Exception:  # eski Chroma sürümleri için yedek
            return self.client.get_or_create_collection(
                name=name, metadata={"hnsw:space": "cosine"}, embedding_function=None
            )

    def count(self) -> int:
        return int(self.collection.count())

    def upsert(self, ids: list[str], embeddings: np.ndarray, documents: list[str], metadatas: list[dict]) -> None:
        for start in range(0, len(ids), _BATCH):
            end = start + _BATCH
            self.collection.upsert(
                ids=ids[start:end],
                embeddings=np.asarray(embeddings[start:end], dtype=np.float32).tolist(),
                documents=documents[start:end],
                metadatas=[_clean_meta(m) for m in metadatas[start:end]],
            )

    def delete(self, ids: list[str]) -> None:
        for start in range(0, len(ids), _BATCH):
            batch = ids[start:start + _BATCH]
            if batch:
                self.collection.delete(ids=batch)

    def delete_document(self, document_id: int) -> None:
        try:
            self.collection.delete(where={"document_id": int(document_id)})
        except Exception as exc:  # pragma: no cover
            logger.warning("belge vektörleri silinemedi", extra={"document_id": document_id, "error": str(exc)})

    def query(self, embedding: np.ndarray, k: int = 20, where: dict | None = None) -> list[SearchHit]:
        total = self.count()
        if total == 0:
            return []
        result = self.collection.query(
            query_embeddings=[np.asarray(embedding, dtype=np.float32).tolist()],
            n_results=min(k, total),
            where=where,
            include=["documents", "metadatas", "distances"],
        )
        hits: list[SearchHit] = []
        ids = result.get("ids", [[]])[0]
        docs = result.get("documents", [[]])[0]
        metas = result.get("metadatas", [[]])[0]
        dists = result.get("distances", [[]])[0]
        for rank, (cid, doc, meta, dist) in enumerate(zip(ids, docs, metas, dists), start=1):
            similarity = 1.0 - float(dist)
            hits.append(SearchHit(chunk_id=cid, text=doc or "", meta=dict(meta or {}),
                                  score=similarity, vector_score=similarity, vector_rank=rank))
        return hits

    def reset(self) -> None:
        """Koleksiyonu silip yeniden oluşturur."""
        try:
            self.client.delete_collection(self.collection_name)
        except Exception:  # pragma: no cover
            pass
        self.collection = self._open_collection(self.collection_name)
