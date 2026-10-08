"""Artımlı indeksleyici.

Bir belgenin chunk'ları üç yerde tutulur ve bu sınıf üçünü tutarlı biçimde günceller:

    1. SQLite `chunks` tablosu  (kaynak gerçek; BM25 ve vektör indeksi buradan yeniden kurulabilir)
    2. ChromaDB koleksiyonu     (vektör araması)
    3. BM25 indeksi             (anahtar kelime araması)

Bir belge değiştiğinde eski chunk'ları üç depodan da silinir, yenileri eklenir.
İşlem iki adımdır:

    * `prepare()`  — parçalama + embedding (CPU/GPU yoğun; iş parçacığında çalıştırılır),
    * `apply()`    — depolara yazma (hızlı; olay döngüsünde çalıştırılır).
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.db.models import Chunk, DocStatus, Document
from app.db.session import bump_index_version, current_index_version
from app.indexing.bm25_store import BM25Store
from app.indexing.embedder import Embedder
from app.indexing.vector_store import VectorStore
from app.processing.legal_chunker import ChunkerInput, LegalChunker
from app.utils.dates import format_tr_date

logger = logging.getLogger(__name__)


@dataclass
class PreparedIndex:
    """Depolara yazılmaya hazır chunk'lar."""

    ids: list[str]
    texts: list[str]
    metas: list[dict]
    token_counts: list[int]
    embeddings: np.ndarray

    def __len__(self) -> int:
        return len(self.ids)


def _date_text(value: datetime | None) -> str | None:
    return format_tr_date(value) if value else None


class Indexer:
    """Chunk'ları SQLite, ChromaDB ve BM25'e yazan/silen bileşen."""

    def __init__(self, embedder: Embedder, vector_store: VectorStore, bm25_store: BM25Store,
                 chunker: LegalChunker) -> None:
        self.embedder = embedder
        self.vector_store = vector_store
        self.bm25 = bm25_store
        self.chunker = chunker

    # ------------------------------------------------------------------ hazırlık (iş parçacığı)
    def prepare(
        self,
        *,
        document_id: int,
        title: str,
        source_type: str,
        url: str,
        tier: int,
        pages: list[tuple[int | None, str]],
        published_at: datetime | None = None,
        updated_at: datetime | None = None,
    ) -> PreparedIndex:
        chunks = self.chunker.chunk(ChunkerInput(
            title=title, source_type=source_type, url=url, tier=tier, pages=pages,
            published_at=_date_text(published_at), updated_at=_date_text(updated_at),
        ))
        texts = [c.text for c in chunks]
        ids = [f"{document_id}:{i}:{hashlib.sha1(t.encode('utf-8')).hexdigest()[:10]}" for i, t in enumerate(texts)]
        metas = [{**c.meta, "document_id": document_id, "chunk_id": cid} for c, cid in zip(chunks, ids)]
        embeddings = self.embedder.embed_documents(texts)
        return PreparedIndex(ids=ids, texts=texts, metas=metas,
                             token_counts=[c.token_count for c in chunks], embeddings=embeddings)

    # ------------------------------------------------------------------ yazma (olay döngüsü)
    def _delete_chunks(self, db: Session, document: Document) -> int:
        old_ids = list(document.chunk_ids or [])
        if old_ids:
            self.vector_store.delete(old_ids)
            self.bm25.delete_ids(old_ids)
        # Güvenlik ağı: kimlik listesi eksik kalmışsa belge kimliğiyle de sil.
        self.vector_store.delete_document(document.id)
        self.bm25.delete_document(document.id)
        db.execute(delete(Chunk).where(Chunk.document_id == document.id))
        return len(old_ids)

    def apply(self, db: Session, document: Document, prepared: PreparedIndex) -> tuple[int, int]:
        """Eski chunk'ları siler, yenilerini ekler. (önceki sayı, yeni sayı) döndürür."""
        before = self._delete_chunks(db, document)
        if len(prepared):
            self.vector_store.upsert(prepared.ids, prepared.embeddings, prepared.texts, prepared.metas)
            self.bm25.add(zip(prepared.ids, prepared.texts, prepared.metas))
            db.add_all([
                Chunk(id=cid, document_id=document.id, position=i, text=text, meta=meta, token_count=tokens)
                for i, (cid, text, meta, tokens) in enumerate(
                    zip(prepared.ids, prepared.texts, prepared.metas, prepared.token_counts))
            ])
        document.chunk_ids = list(prepared.ids)
        document.chunk_count = len(prepared)
        return before, len(prepared)

    def remove(self, db: Session, document: Document) -> int:
        """Belgenin tüm chunk'larını indekslerden çıkarır."""
        before = self._delete_chunks(db, document)
        document.chunk_ids = []
        document.chunk_count = 0
        return before

    def commit(self, db: Session) -> int:
        """İndeks sürümünü artırır ve BM25'i diske yazar (veritabanı commit'inden önce çağrılır)."""
        version = bump_index_version(db)
        self.bm25.save(version)
        return version

    # ------------------------------------------------------------------ senkronizasyon
    def _active_chunk_rows(self, db: Session):
        stmt = (select(Chunk.id, Chunk.text, Chunk.meta)
                .join(Document, Document.id == Chunk.document_id)
                .where(Document.status == DocStatus.AKTIF.value)
                .order_by(Chunk.document_id, Chunk.position))
        return db.execute(stmt).all()

    def rebuild_bm25(self, db: Session) -> int:
        rows = self._active_chunk_rows(db)
        self.bm25.rebuild_from((r.id, r.text, r.meta or {}) for r in rows)
        self.bm25.save(current_index_version(db))
        return len(rows)

    def rebuild_vectors(self, db: Session, batch_size: int = 64,
                        progress: Callable[[int, int], None] | None = None) -> int:
        """Tüm aktif chunk'ları yeniden embed eder (ör. embedding modeli değiştiğinde)."""
        rows = self._active_chunk_rows(db)
        self.vector_store.reset()
        for start in range(0, len(rows), batch_size):
            batch = rows[start:start + batch_size]
            embeddings = self.embedder.embed_documents([r.text for r in batch])
            self.vector_store.upsert([r.id for r in batch], embeddings, [r.text for r in batch],
                                     [r.meta or {} for r in batch])
            if progress:
                progress(min(start + batch_size, len(rows)), len(rows))
        return len(rows)

    def sync_with_db(self, db: Session, rebuild_vectors_if_empty: bool = True) -> dict[str, int]:
        """Başlangıçta depoları SQLite ile hizalar."""
        result = {"bm25": len(self.bm25), "vectors": self.vector_store.count()}
        db_count = db.query(Chunk).count()
        version = current_index_version(db)
        if db_count and (len(self.bm25) == 0 or self.bm25.loaded_version != version):
            if not (self.bm25.load() and self.bm25.loaded_version == version and len(self.bm25)):
                result["bm25"] = self.rebuild_bm25(db)
                logger.info("BM25 indeksi SQLite'tan yeniden kuruldu", extra={"chunks": result["bm25"]})
        if db_count and rebuild_vectors_if_empty and self.vector_store.count() == 0:
            logger.info("vektör koleksiyonu boş; chunk'lar yeniden embed ediliyor", extra={"chunks": db_count})
            result["vectors"] = self.rebuild_vectors(db)
        return result

    def maybe_reload(self, db: Session) -> bool:
        """Başka bir süreç indeksi güncellediyse BM25'i diskten yeniden yükler."""
        version = current_index_version(db)
        if self.bm25.loaded_version is not None and version != self.bm25.loaded_version:
            if self.bm25.load() and self.bm25.loaded_version == version:
                return True
            self.rebuild_bm25(db)
            return True
        return False
