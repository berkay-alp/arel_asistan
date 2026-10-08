"""BM25 anahtar kelime indeksi (rank_bm25).

`rank_bm25.BM25Okapi` artımlı ekleme/silme desteklemez. Bu yüzden chunk'lar bellekte
(kimlik -> token listesi, metin, metadata) tutulur; ekleme/silme sonrası indeks
"kirli" işaretlenir ve ilk aramada yeniden kurulur (birkaç bin chunk için
milisaniyeler sürer). İndeks diske pickle olarak kaydedilir ve SQLite'taki chunk
tablosundan her zaman yeniden oluşturulabilir.

Tokenizasyon Türkçeye uyarlanmıştır (ASCII katlama + ilk 5 karakter kökleme), bkz.
`app.utils.text.tokenize_tr`.
"""

from __future__ import annotations

import logging
import pickle
import threading
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import numpy as np
from rank_bm25 import BM25Okapi

from app.indexing.types import SearchHit
from app.utils.text import tokenize_tr

logger = logging.getLogger(__name__)


class BM25Store:
    """Bellek içi BM25 indeksi + disk kalıcılığı."""

    def __init__(self, path: Path | None = None, k1: float = 1.5, b: float = 0.75,
                 tokenizer: Callable[[str], list[str]] = tokenize_tr) -> None:
        self.path = path
        self.k1 = k1
        self.b = b
        self.tokenizer = tokenizer
        self._items: dict[str, tuple[list[str], str, dict[str, Any]]] = {}
        self._ids: list[str] = []
        self._bm25: BM25Okapi | None = None
        self._dirty = True
        self._lock = threading.RLock()
        self.loaded_version: int | None = None
        # Her değişiklikte artar; cevap önbelleği indeks değişince geçersiz olsun diye anahtarda kullanılır
        self.generation = 0

    def __len__(self) -> int:
        return len(self._items)

    # ------------------------------------------------------------------ değişiklik
    def add(self, items: Iterable[tuple[str, str, dict[str, Any]]]) -> None:
        with self._lock:
            for chunk_id, text, meta in items:
                self._items[chunk_id] = (self.tokenizer(text), text, dict(meta))
            self._dirty = True
            self.generation += 1

    def delete_ids(self, ids: Iterable[str]) -> None:
        with self._lock:
            for chunk_id in ids:
                self._items.pop(chunk_id, None)
            self._dirty = True
            self.generation += 1

    def delete_document(self, document_id: int) -> None:
        with self._lock:
            doomed = [cid for cid, (_, _, meta) in self._items.items() if meta.get("document_id") == document_id]
            for cid in doomed:
                self._items.pop(cid, None)
            self._dirty = True
            self.generation += 1

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._dirty = True
            self.generation += 1

    def rebuild_from(self, items: Iterable[tuple[str, str, dict[str, Any]]]) -> None:
        with self._lock:
            self._items.clear()
            self.add(items)
            self._ensure_index()

    # ------------------------------------------------------------------ arama
    def _ensure_index(self) -> None:
        if not self._dirty:
            return
        self._ids = list(self._items)
        corpus = [self._items[cid][0] or ["_"] for cid in self._ids]
        self._bm25 = BM25Okapi(corpus, k1=self.k1, b=self.b) if corpus else None
        self._dirty = False

    def search(self, query: str, k: int = 20, filter_fn: Callable[[dict[str, Any]], bool] | None = None) -> list[SearchHit]:
        tokens = self.tokenizer(query)
        if not tokens:
            return []
        with self._lock:
            self._ensure_index()
            if self._bm25 is None:
                return []
            scores = self._bm25.get_scores(tokens)
            order = np.argsort(scores)[::-1]
            hits: list[SearchHit] = []
            for index in order:
                score = float(scores[index])
                if score <= 0:
                    break
                cid = self._ids[index]
                _, text, meta = self._items[cid]
                if filter_fn is not None and not filter_fn(meta):
                    continue
                hits.append(SearchHit(chunk_id=cid, text=text, meta=dict(meta), score=score,
                                      bm25_score=score, bm25_rank=len(hits) + 1))
                if len(hits) >= k:
                    break
            return hits

    # ------------------------------------------------------------------ kalıcılık
    def save(self, version: int | None = None) -> None:
        if self.path is None:
            return
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            with open(tmp, "wb") as fh:
                pickle.dump({"items": self._items, "version": version}, fh, protocol=pickle.HIGHEST_PROTOCOL)
            tmp.replace(self.path)
            self.loaded_version = version

    def load(self) -> bool:
        if self.path is None or not self.path.exists():
            return False
        try:
            with open(self.path, "rb") as fh:
                data = pickle.load(fh)
        except Exception as exc:
            logger.warning("BM25 indeksi okunamadı, yeniden kurulacak", extra={"error": str(exc)})
            return False
        with self._lock:
            self._items = data.get("items", {})
            self.loaded_version = data.get("version")
            self._dirty = True
            self.generation += 1
        return True
