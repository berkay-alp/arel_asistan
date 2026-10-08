"""Servis kabı (dependency container).

Ağır bileşenler (embedding modeli, reranker, ChromaDB, BM25, LLM) tek bir yerde ve
ilk ihtiyaç anında (lazy) oluşturulur. Testler sahte bileşenleri buraya enjekte eder.
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from app.changes import summarize_pending
from app.config import Settings
from app.crawler.pipeline import CrawlManager
from app.indexing.bm25_store import BM25Store
from app.indexing.embedder import Embedder, build_embedder
from app.indexing.indexer import Indexer
from app.indexing.vector_store import VectorStore, collection_name_for
from app.llm import LLMProvider, build_llm
from app.processing.legal_chunker import LegalChunker
from app.retrieval.hybrid_search import HybridSearcher
from app.retrieval.pipeline import RAGPipeline
from app.retrieval.query_rewriter import QueryRewriter
from app.retrieval.reranker import Reranker

logger = logging.getLogger(__name__)


class ServiceContainer:
    """Uygulama bileşenlerinin tek örnekleri."""

    def __init__(self, settings: Settings, *, embedder: Embedder | None = None,
                 reranker: Reranker | None = None, llm: LLMProvider | None = None,
                 vector_store: VectorStore | None = None, bm25: BM25Store | None = None,
                 http_transport=None, reranker_disabled: bool | None = None) -> None:
        self.settings = settings
        self._embedder = embedder
        self._reranker = reranker
        self._llm = llm
        self._vector_store = vector_store
        self._bm25 = bm25
        self._chunker: LegalChunker | None = None
        self._indexer: Indexer | None = None
        self._searcher: HybridSearcher | None = None
        self._pipeline: RAGPipeline | None = None
        self._reranker_disabled = (not settings.reranker_enabled) if reranker_disabled is None else reranker_disabled
        self._lock = threading.RLock()
        self.ready = False
        self.crawl_manager = CrawlManager(settings, self.get_indexer, transport=http_transport)
        self.crawl_manager.after_run = self.summarize_changes  # tarama bitince değişiklikler sade dille özetlenir

    # ------------------------------------------------------------------ bileşenler
    def get_embedder(self) -> Embedder:
        with self._lock:
            if self._embedder is None:
                self._embedder = build_embedder(self.settings)
            return self._embedder

    def get_vector_store(self) -> VectorStore:
        with self._lock:
            if self._vector_store is None:
                name = collection_name_for(self.settings.embedding_model)
                self._vector_store = VectorStore(self.settings.chroma_dir, name)
            return self._vector_store

    def get_bm25(self) -> BM25Store:
        with self._lock:
            if self._bm25 is None:
                self._bm25 = BM25Store(self.settings.bm25_path)
                self._bm25.load()
            return self._bm25

    def get_chunker(self) -> LegalChunker:
        with self._lock:
            if self._chunker is None:
                s = self.settings
                self._chunker = LegalChunker(
                    token_counter=self.get_embedder().count_tokens, chunk_size=s.chunk_size_tokens,
                    chunk_overlap=s.chunk_overlap_tokens, article_max_tokens=s.article_max_tokens,
                    strategy=s.chunking_strategy,
                )
            return self._chunker

    def get_indexer(self) -> Indexer:
        with self._lock:
            if self._indexer is None:
                self._indexer = Indexer(self.get_embedder(), self.get_vector_store(), self.get_bm25(),
                                        self.get_chunker())
            return self._indexer

    def get_reranker(self) -> Reranker | None:
        with self._lock:
            if self._reranker is None and not self._reranker_disabled:
                from app.indexing.embedder import resolve_device

                s = self.settings
                device = resolve_device(s.embedding_device)
                max_length = s.reranker_max_length if device.startswith("cuda") else s.reranker_cpu_max_length
                self._reranker = Reranker(s.reranker_model, device=device, max_length=max_length)
            return self._reranker

    def get_llm(self) -> LLMProvider:
        with self._lock:
            if self._llm is None:
                self._llm = build_llm(self.settings)
            return self._llm

    def get_searcher(self) -> HybridSearcher:
        with self._lock:
            if self._searcher is None:
                self._searcher = HybridSearcher(self.get_embedder(), self.get_vector_store(), self.get_bm25(),
                                                rrf_k=self.settings.rrf_k)
            return self._searcher

    def get_pipeline(self) -> RAGPipeline:
        with self._lock:
            if self._pipeline is None:
                llm = self.get_llm()
                self._pipeline = RAGPipeline(
                    self.settings, self.get_searcher(), self.get_reranker(), llm,
                    QueryRewriter(llm, enabled=self.settings.query_rewrite_enabled),
                )
            return self._pipeline

    async def summarize_changes(self) -> int:
        """Bekleyen değişiklik özetlerini LLM ile yazar (tarama sonrasında ve açılışta)."""
        return await summarize_pending(self.get_llm())

    # ------------------------------------------------------------------ başlangıç
    def warmup(self) -> dict[str, Any]:
        """Tüm modelleri yükler ve indeksleri SQLite ile hizalar (iş parçacığında çağrılır)."""
        from app.db.session import session_scope

        self.get_pipeline()
        with session_scope() as db:
            sync = self.get_indexer().sync_with_db(db)
        self.ready = True
        logger.info("servisler hazır", extra={"index": sync, "llm": self.get_llm().label})
        return sync

    def refresh_if_stale(self) -> None:
        """Başka bir süreç (ör. CLI taraması) indeksi güncellediyse BM25'i yeniden yükler."""
        from app.db.session import session_scope

        if self._indexer is None:
            return
        try:
            with session_scope() as db:
                if self._indexer.maybe_reload(db):
                    logger.info("BM25 indeksi diskten yeniden yüklendi")
        except Exception:  # pragma: no cover
            logger.exception("indeks yenileme kontrolü başarısız")

    def status(self) -> dict[str, Any]:
        llm = self._llm
        llm_ok, llm_reason = llm.available() if llm is not None else (False, "yüklenmedi")
        return {
            "ready": self.ready,
            "embedding_model": self.settings.embedding_model,
            "reranker_model": None if self._reranker_disabled else self.settings.reranker_model,
            "embedding_loaded": self._embedder is not None,
            "reranker_loaded": self._reranker is not None,
            "llm_provider": llm.name if llm else self.settings.llm_provider,
            "llm_model": llm.model if llm else self.settings.effective_llm_model,
            "llm_available": llm_ok,
            "llm_status": llm_reason,
            "vector_count": self._vector_store.count() if self._vector_store else None,
            "bm25_count": len(self._bm25) if self._bm25 else None,
            "chunking_strategy": self.settings.chunking_strategy,
        }
