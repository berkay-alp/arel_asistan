"""Yönetmelik kütüphanesi uç noktaları.

    GET /api/library                kütüphanedeki belgeler (mevzuat, el kitapları, akademik takvimler) ve sık başvurulanlar
    GET /api/library/search?q=...   belgelerin metninde arama (Türkçe karakterlerden bağımsız), madde ve alıntıyla
    GET /api/library/{id}           belgenin maddeleri (bölünmüş maddeler birleşik), takvimlerde etkinlik tablosu,
                                    değişiklik özetleri ve son 30 günde değişen maddeler (önceki hâliyle)
"""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.changes import changed_sections, recent_summaries
from app.db.models import SOURCE_TYPE_LABELS, ChangeLog, Chunk, DocStatus, Document
from app.db.session import get_db
from app.library import (
    LIBRARY_TYPES,
    Searchable,
    build_sections,
    cited_documents,
    program_tag,
    query_terms,
    search_sections,
    searchable,
)
from app.llm.prompts import short_title
from app.processing.calendar_events import parse_calendar_events
from app.utils.dates import iso_z, utcnow
from app.utils.text import ascii_fold

router = APIRouter(tags=["kütüphane"])

# Hiç cevap verilmemiş yeni kurulumda "sık başvurulanlar" için öğrencilerin en çok ihtiyaç duyduğu belgeler
DEFAULT_FEATURED = ("on ?lisans ve lisans egitim", "ogrenci el kitabi", "yaz ogretimi", "cift anadal",
                    "basari degerlendirme", "gecis, kredi transferi")


def _library_docs(db: Session) -> list[Document]:
    return list(db.scalars(select(Document).where(Document.status == DocStatus.AKTIF.value,
                                                  Document.source_type.in_(LIBRARY_TYPES))))


def _summary(doc: Document, articles: int) -> dict:
    return {
        "id": doc.id, "title": doc.title, "short_title": short_title(doc.title), "url": doc.url,
        "source_type": doc.source_type, "source_type_label": SOURCE_TYPE_LABELS.get(doc.source_type, doc.source_type),
        "program": program_tag(doc.title), "articles": articles, "chunks": doc.chunk_count,
        "last_changed_at": iso_z(doc.last_changed_at), "last_crawled_at": iso_z(doc.last_crawled_at),
    }


def _article_counts(db: Session, ids: list[int]) -> dict[int, int]:
    counts: dict[int, set] = {i: set() for i in ids}
    for doc_id, meta in db.execute(select(Chunk.document_id, Chunk.meta).where(Chunk.document_id.in_(ids))):
        if (meta or {}).get("madde_no"):
            counts[doc_id].add(meta["madde_no"])
    return {i: len(v) for i, v in counts.items()}


@router.get("/api/library")
def library(db: Session = Depends(get_db)):
    docs = _library_docs(db)
    articles = _article_counts(db, [d.id for d in docs])
    order = {t: i for i, t in enumerate(LIBRARY_TYPES)}
    items = sorted((_summary(d, articles.get(d.id, 0)) for d in docs),
                   key=lambda x: (order[x["source_type"]], ascii_fold(x["short_title"])))
    by_id = {x["id"]: x for x in items}
    cited = [doc_id for doc_id, _ in cited_documents(db).most_common() if doc_id in by_id][:6]
    for pattern in DEFAULT_FEATURED:  # az kullanılmışsa öğrenciler için temel belgelerle tamamla
        if len(cited) >= 6:
            break
        match = next((x["id"] for x in items if x["id"] not in cited and re.search(pattern, ascii_fold(x["title"]))),
                     None)
        if match:
            cited.append(match)
    return {"items": items, "featured": cited, "types": {t: SOURCE_TYPE_LABELS[t] for t in LIBRARY_TYPES},
            "recent_changes": recent_summaries(db, days=60, limit=4)}


def _searchables(db: Session, docs: dict[int, Document]) -> dict[int, list[Searchable]]:
    """Belgelerin aramaya hazır bölümleri; belge değişmedikçe önbellekten (her aramada yeniden kurulmaz)."""
    stamps = {d.id: (d.content_hash, d.chunk_count, d.updated_at) for d in docs.values()}
    missing = [i for i in docs if _SEARCH_CACHE.get(i, (None,))[0] != stamps[i]]
    if missing:
        grouped: dict[int, list[Chunk]] = {i: [] for i in missing}
        for chunk in db.scalars(select(Chunk).where(Chunk.document_id.in_(missing))):
            grouped[chunk.document_id].append(chunk)
        for doc_id, chunks in grouped.items():
            _SEARCH_CACHE[doc_id] = (stamps[doc_id], searchable(build_sections(chunks)))
    return {i: _SEARCH_CACHE[i][1] for i in docs}


_SEARCH_CACHE: dict[int, tuple[tuple, list[Searchable]]] = {}


@router.get("/api/library/search")
def library_search(q: str = Query(min_length=2, max_length=100), db: Session = Depends(get_db)):
    terms = query_terms(q)
    if not terms:
        return {"query": q, "results": []}
    docs = {d.id: d for d in _library_docs(db)}
    results = []
    for doc_id, items in _searchables(db, docs).items():
        count, best, hits = search_sections(items, terms)
        title_match = all(t in ascii_fold(docs[doc_id].title) for t in terms)
        if count or title_match:
            results.append({**_summary(docs[doc_id], 0), "matches": count, "best": best, "hits": hits,
                            "title_match": title_match})
    # Önce başlığında geçen belgeler, sonra maddesinin başlığında/ifade olarak geçenler, sonra eşleşme sayısı
    results.sort(key=lambda r: (not r["title_match"], -r["best"], -r["matches"], ascii_fold(r["short_title"])))
    return {"query": q, "results": results[:25]}


@router.get("/api/library/{document_id}")
def library_document(document_id: int, db: Session = Depends(get_db)):
    doc = db.get(Document, document_id)
    if doc is None or doc.source_type not in LIBRARY_TYPES or doc.status != DocStatus.AKTIF.value:
        raise HTTPException(status_code=404, detail="Belge kütüphanede yok")
    chunks = list(db.scalars(select(Chunk).where(Chunk.document_id == document_id).order_by(Chunk.position)))
    sections = build_sections(chunks)
    events = []
    if doc.source_type == "akademik_takvim":
        today = utcnow()
        events = [e.to_dict(today) for e in sorted(parse_calendar_events([c.text for c in chunks]),
                                                   key=lambda e: e.start)]
    changes = db.scalars(select(ChangeLog).where(ChangeLog.document_id == document_id)
                         .order_by(ChangeLog.id.desc()).limit(5)).all()
    return {
        **_summary(doc, sum(1 for s in sections if s.kind == "madde")),
        "published_at": iso_z(doc.published_at),
        "sections": [s.to_dict() for s in sections],
        "events": events,
        "changes": [{"change_type": c.change_type, "detail": c.detail, "created_at": iso_z(c.created_at)}
                    for c in changes],
        "summaries": recent_summaries(db, days=3650, limit=5, document_id=document_id),
        "changed_sections": changed_sections(db, document_id),
    }
