"""Kaynaklar, istatistikler ve değişiklik geçmişi uç noktaları.

    GET /api/sources        indeksteki belgeler (tür, durum, katman, arama ile filtrelenebilir)
    GET /api/sources/{id}   belge ayrıntısı + chunk'ları
    GET /api/stats          toplam belge/chunk, son tarama, son 24 saatteki değişiklikler
    GET /api/changes        change_log kayıtları
    GET /api/eval           değerlendirme sonuçları (yönetim panelinde gösterilir)
"""

from __future__ import annotations

import json
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_container
from app.db.models import SOURCE_TYPE_LABELS, ChangeLog, ChangeSummary, Chunk, CrawlRun, DocStatus, Document
from app.db.session import get_db
from app.scheduler.jobs import jobs_info
from app.services import ServiceContainer
from app.utils.dates import iso_z, utcnow
from app.utils.urls import display_url

router = APIRouter(tags=["kaynaklar"])


def document_dict(doc: Document) -> dict:
    return {
        "id": doc.id,
        "title": doc.title,
        "url": doc.url,
        "display_url": display_url(doc.url),
        "source_type": doc.source_type,
        "source_type_label": SOURCE_TYPE_LABELS.get(doc.source_type, doc.source_type),
        "tier": doc.tier,
        "group": doc.discovery_group,
        "status": doc.status,
        "content_kind": doc.content_kind,
        "chunk_count": doc.chunk_count,
        "page_count": doc.page_count,
        "char_count": doc.char_count,
        "extraction_method": doc.extraction_method,
        "published_at": iso_z(doc.published_at),
        "wp_modified": iso_z(doc.wp_modified),
        "last_crawled_at": iso_z(doc.last_crawled_at),
        "last_changed_at": iso_z(doc.last_changed_at),
        "parent_url": doc.parent_url,
        "error": doc.error,
    }


def change_dict(row: ChangeLog) -> dict:
    return {
        "id": row.id, "document_id": row.document_id, "url": row.url, "title": row.title,
        "source_type": row.source_type,
        "source_type_label": SOURCE_TYPE_LABELS.get(row.source_type or "", row.source_type),
        "change_type": row.change_type, "detail": row.detail, "chunks_before": row.chunks_before,
        "chunks_after": row.chunks_after, "crawl_run_id": row.crawl_run_id, "created_at": iso_z(row.created_at),
    }


def run_dict(run: CrawlRun) -> dict:
    return {"id": run.id, "groups": run.groups, "trigger": run.trigger, "status": run.status,
            "started_at": iso_z(run.started_at), "finished_at": iso_z(run.finished_at),
            "stats": run.stats, "error": run.error}


@router.get("/api/sources")
def list_sources(
    db: Session = Depends(get_db),
    tur: str | None = Query(default=None, alias="type", description="yonetmelik, yonerge, duyuru, ..."),
    durum: str | None = Query(default=None, alias="status", description="aktif, kaldirildi, hata"),
    katman: int | None = Query(default=None, alias="tier"),
    q: str | None = Query(default=None, description="başlık/URL içinde arama"),
    limit: int = Query(default=500, le=2000),
    offset: int = 0,
):
    stmt = select(Document)
    if tur:
        stmt = stmt.where(Document.source_type.in_(tur.split(",")))
    if durum:
        stmt = stmt.where(Document.status.in_(durum.split(",")))
    if katman:
        stmt = stmt.where(Document.tier == katman)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Document.title.ilike(like), Document.url.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Document.tier, Document.source_type, Document.title).offset(offset).limit(limit)).all()
    return {"total": total, "items": [document_dict(d) for d in rows]}


@router.get("/api/sources/{document_id}")
def get_source(document_id: int, db: Session = Depends(get_db)):
    doc = db.get(Document, document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Belge bulunamadı")
    chunks = db.scalars(select(Chunk).where(Chunk.document_id == document_id).order_by(Chunk.position)).all()
    changes = db.scalars(select(ChangeLog).where(ChangeLog.document_id == document_id)
                         .order_by(ChangeLog.id.desc()).limit(20)).all()
    return {**document_dict(doc),
            "chunks": [{"id": c.id, "position": c.position, "text": c.text, "meta": c.meta,
                        "token_count": c.token_count} for c in chunks],
            "changes": [change_dict(c) for c in changes]}


@router.get("/api/stats")
def stats(db: Session = Depends(get_db), container: ServiceContainer = Depends(get_container)):
    active = Document.status == DocStatus.AKTIF.value
    total_docs = db.scalar(select(func.count()).where(active)) or 0
    by_type = dict(db.execute(select(Document.source_type, func.count()).where(active)
                              .group_by(Document.source_type)).all())
    by_tier = {int(k): v for k, v in db.execute(select(Document.tier, func.count()).where(active)
                                                .group_by(Document.tier)).all()}
    by_status = dict(db.execute(select(Document.status, func.count()).group_by(Document.status)).all())
    chunk_total = db.scalar(select(func.count()).select_from(Chunk)) or 0
    since = utcnow() - timedelta(hours=24)
    changes_24h = dict(db.execute(select(ChangeLog.change_type, func.count()).where(ChangeLog.created_at >= since)
                                  .group_by(ChangeLog.change_type)).all())
    changed_docs_24h = db.scalar(select(func.count(func.distinct(ChangeLog.document_id)))
                                 .where(ChangeLog.created_at >= since,
                                        ChangeLog.change_type.in_(["eklendi", "guncellendi", "kaldirildi"]))) or 0
    last_run = db.scalar(select(CrawlRun).where(CrawlRun.status != "running").order_by(CrawlRun.id.desc()).limit(1))
    last_full = db.scalar(select(CrawlRun).where(CrawlRun.status == "completed")
                          .order_by(CrawlRun.finished_at.desc()).limit(1))
    scheduler = getattr(container, "scheduler", None)
    return {
        "documents": total_docs,
        "documents_by_type": by_type,
        "documents_by_type_labels": {SOURCE_TYPE_LABELS.get(k, k): v for k, v in by_type.items()},
        "documents_by_tier": by_tier,
        "documents_by_status": by_status,
        "chunks": chunk_total,
        "last_crawl": run_dict(last_run) if last_run else None,
        "last_successful_crawl_at": iso_z(last_full.finished_at) if last_full else None,
        "changes_24h": changes_24h,
        "changed_documents_24h": changed_docs_24h,
        "crawl": container.crawl_manager.progress.to_dict(),
        "scheduler": jobs_info(scheduler),
        "services": container.status(),
    }


@router.get("/api/changes")
def changes(
    db: Session = Depends(get_db),
    limit: int = Query(default=100, le=1000),
    change_type: str | None = Query(default=None, alias="type"),
    run_id: int | None = None,
):
    stmt = select(ChangeLog)
    if change_type:
        stmt = stmt.where(ChangeLog.change_type.in_(change_type.split(",")))
    if run_id:
        stmt = stmt.where(ChangeLog.crawl_run_id == run_id)
    rows = db.scalars(stmt.order_by(ChangeLog.id.desc()).limit(limit)).all()
    summaries = {s.change_id: s for s in db.scalars(
        select(ChangeSummary).where(ChangeSummary.change_id.in_([r.id for r in rows])))}
    items = []
    for row in rows:
        summary = summaries.get(row.id)
        items.append({**change_dict(row), "summary": summary.summary if summary else None,
                      "summary_status": summary.status if summary else None,
                      "simulated": summary.simulated if summary else None})
    return {"items": items}


@router.get("/api/eval")
def eval_results(container: ServiceContainer = Depends(get_container)):
    """eval/results/summary.json ve grafik dosyalarının listesi."""
    results_dir = container.settings.eval_results_dir
    summary_path = results_dir / "summary.json"
    if not summary_path.exists():
        return {"available": False, "message": "Henüz değerlendirme çalıştırılmadı (make eval)."}
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    markdown = (results_dir / "results.md").read_text(encoding="utf-8") if (results_dir / "results.md").exists() else ""
    images = sorted(p.name for p in results_dir.glob("*.png"))
    return {"available": True, "summary": summary, "markdown": markdown, "images": images}


@router.get("/api/eval/files/{name}")
def eval_file(name: str, container: ServiceContainer = Depends(get_container)):
    results_dir = container.settings.eval_results_dir.resolve()
    path = (results_dir / name).resolve()
    if path.parent != results_dir or path.suffix.lower() not in (".png", ".csv", ".md", ".json") or not path.exists():
        raise HTTPException(status_code=404, detail="Dosya bulunamadı")
    return FileResponse(path)
