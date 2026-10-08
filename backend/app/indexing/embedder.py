"""Embedding modelleri.

Varsayılan model `intfloat/multilingual-e5-large` (1024 boyut, 512 token pencere).
e5 ailesi asimetrik aramaya göre eğitildiğinden sorgulara `"query: "`, belgelere
`"passage: "` öneki eklenir. `BAAI/bge-m3` gibi önek istemeyen modellerde önek boştur.
Model `.env` dosyasındaki `EMBEDDING_MODEL` ile değiştirilebilir.

Testler için internet ve GPU gerektirmeyen deterministik `HashingEmbedder` da vardır.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from typing import Protocol

import numpy as np

from app.utils.text import approx_token_count, tokenize_tr

logger = logging.getLogger(__name__)


class Embedder(Protocol):
    """Tüm embedder'ların uyduğu arayüz."""

    name: str
    dim: int

    def embed_documents(self, texts: list[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...

    def count_tokens(self, text: str) -> int: ...


def default_prefixes(model_name: str) -> tuple[str, str]:
    """Modele göre (sorgu öneki, belge öneki)."""
    name = model_name.lower()
    if "e5" in name:
        return "query: ", "passage: "
    return "", ""


def resolve_device(preference: str = "auto") -> str:
    if preference and preference != "auto":
        return preference
    try:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:  # pragma: no cover
        return "cpu"


class SentenceTransformerEmbedder:
    """sentence-transformers ile yerel embedding (GPU varsa fp16)."""

    def __init__(
        self,
        model_name: str,
        device: str = "auto",
        batch_size: int = 16,
        max_seq_length: int = 512,
        query_prefix: str | None = None,
        passage_prefix: str | None = None,
    ) -> None:
        from sentence_transformers import SentenceTransformer
        from transformers.utils import logging as hf_logging

        hf_logging.set_verbosity_error()
        self.name = model_name
        self.device = resolve_device(device)
        self.batch_size = batch_size
        logger.info("embedding modeli yükleniyor", extra={"model": model_name, "device": self.device})
        self.model = SentenceTransformer(model_name, device=self.device)
        if self.device.startswith("cuda"):
            self.model.half()
        current = getattr(self.model, "max_seq_length", None) or max_seq_length
        self.model.max_seq_length = min(max_seq_length, current)
        self.tokenizer = self.model.tokenizer
        self.dim = int(self.model.get_sentence_embedding_dimension())
        qp, pp = default_prefixes(model_name)
        self.query_prefix = qp if query_prefix is None else query_prefix
        self.passage_prefix = pp if passage_prefix is None else passage_prefix
        self._lock = threading.Lock()

    def count_tokens(self, text: str) -> int:
        return len(self.tokenizer(text, add_special_tokens=False, truncation=False)["input_ids"])

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        with self._lock:
            vectors = self.model.encode(
                [self.passage_prefix + t for t in texts],
                batch_size=self.batch_size,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
        return np.asarray(vectors, dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        with self._lock:
            vector = self.model.encode(
                [self.query_prefix + text], normalize_embeddings=True,
                convert_to_numpy=True, show_progress_bar=False,
            )[0]
        return np.asarray(vector, dtype=np.float32)


class HashingEmbedder:
    """Test amaçlı, deterministik "bag of words" embedder (internet/GPU gerektirmez)."""

    def __init__(self, dim: int = 384) -> None:
        self.name = f"hashing-{dim}"
        self.dim = dim

    def _vector(self, text: str) -> np.ndarray:
        vec = np.zeros(self.dim, dtype=np.float32)
        for token in tokenize_tr(text):
            digest = hashlib.md5(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vec[index] += sign
        norm = np.linalg.norm(vec)
        return vec / norm if norm > 0 else vec

    def count_tokens(self, text: str) -> int:
        return approx_token_count(text)

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return np.vstack([self._vector(t) for t in texts])

    def embed_query(self, text: str) -> np.ndarray:
        return self._vector(text)


def build_embedder(settings) -> Embedder:
    """Ayarlara göre embedder oluşturur."""
    return SentenceTransformerEmbedder(
        settings.embedding_model,
        device=settings.embedding_device,
        batch_size=settings.embedding_batch_size,
        max_seq_length=settings.embedding_max_seq_length,
        query_prefix=settings.embedding_query_prefix,
        passage_prefix=settings.embedding_passage_prefix,
    )


def as_langchain_embeddings(embedder: Embedder):
    """Embedder'ı LangChain `Embeddings` arayüzüne uyarlar (RAGAS bunu kullanır)."""
    from langchain_core.embeddings import Embeddings

    class _Adapter(Embeddings):
        def embed_documents(self, texts: list[str]) -> list[list[float]]:
            return embedder.embed_documents(texts).tolist()

        def embed_query(self, text: str) -> list[float]:
            return embedder.embed_query(text).tolist()

    return _Adapter()
