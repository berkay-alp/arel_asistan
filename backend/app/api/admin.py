"""Yönetim uç noktaları (panel oturum anahtarı veya betikler için ADMIN_TOKEN ile korunur).

    GET  /api/admin/verify            oturum anahtarı doğrulama
    POST /api/admin/crawl             elle tarama başlatır (katman parametresi)
    GET  /api/admin/crawl/status      çalışan taramanın ilerlemesi + son çalıştırmalar
    GET  /api/admin/feedback          geri bildirimler (özellikle 👎)
    GET  /api/admin/insights          kullanım istatistikleri (günlük soru sayısı, konular, memnuniyet, süre)
    GET  /api/admin/unanswered        "bilgi bulamadım" denen sorular ve 👎 alan cevaplar
    GET  /api/admin/lan               telefondan erişim adresi ve QR kodu
    GET  /api/admin/scheduler         zamanlanmış işler
    POST /api/admin/simulate-change   bir belgede içerik değişikliği simüle eder (artımlı güncelleme demosu)
    POST /api/admin/reindex           vektör ve BM25 indekslerini SQLite'tan yeniden kurar
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics import unanswered_questions, usage_insights
from app.api.deps import AdminDep, get_container
from app.api.schemas import CrawlRequest, SimulateRequest
from app.api.sources import run_dict
from app.crawler.pipeline import SIMULATION_REPLACE_PREFIX, groups_for_tier, phrase_pattern
from app.db.models import Chunk, CrawlRun, Document, Feedback, SimulatedChange
from app.db.session import get_db, session_scope
from app.scheduler.jobs import jobs_info
from app.lan import local_ipv4_addresses, qr_svg
from app.services import ServiceContainer
from app.utils.dates import iso_z, utcnow

router = APIRouter(prefix="/api/admin", tags=["yönetim"], dependencies=[AdminDep])


@router.get("/verify")
def verify():
    return {"ok": True}


@router.post("/crawl", status_code=202)
async def start_crawl(req: CrawlRequest, container: ServiceContainer = Depends(get_container)):
    # async: arka plan taraması uygulamanın olay döngüsünde başlatılır (senkron uç nokta iş parçacığında çalışır,
    # orada asyncio.create_task "no running event loop" hatası verir)
    try:
        groups = groups_for_tier(req.katman)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    started = container.crawl_manager.start_background(groups, trigger="manuel", force=req.force)
    if not started:
        raise HTTPException(status_code=409, detail="Zaten çalışan bir tarama var")
    return {"started": True, "groups": groups}


@router.get("/crawl/status")
def crawl_status(db: Session = Depends(get_db), container: ServiceContainer = Depends(get_container)):
    runs = db.scalars(select(CrawlRun).order_by(CrawlRun.id.desc()).limit(15)).all()
    return {"progress": container.crawl_manager.progress.to_dict(), "runs": [run_dict(r) for r in runs]}


@router.get("/insights")
def insights(db: Session = Depends(get_db), days: int = Query(default=14, ge=1, le=90)):
    return usage_insights(db, days)


@router.get("/unanswered")
def unanswered(db: Session = Depends(get_db), days: int = Query(default=30, ge=1, le=365)):
    return unanswered_questions(db, days)


@router.get("/lan")
def lan_access(container: ServiceContainer = Depends(get_container)):
    settings = container.settings
    urls = [f"http://{ip}:{settings.public_port}" for ip in local_ipv4_addresses()]
    return {"enabled": settings.lan_access, "port": settings.public_port, "urls": urls,
            "qr_svg": qr_svg(urls[0]) if settings.lan_access and urls else None}


@router.get("/feedback")
def list_feedback(db: Session = Depends(get_db), rating: int | None = Query(default=None),
                  limit: int = Query(default=200, le=1000)):
    stmt = select(Feedback)
    if rating in (1, -1):
        stmt = stmt.where(Feedback.rating == rating)
    rows = db.scalars(stmt.order_by(Feedback.id.desc()).limit(limit)).all()
    up = db.query(Feedback).filter(Feedback.rating == 1).count()
    down = db.query(Feedback).filter(Feedback.rating == -1).count()
    return {"summary": {"up": up, "down": down},
            "items": [{"id": f.id, "message_id": f.message_id, "rating": f.rating, "comment": f.comment,
                       "question": f.question, "answer": f.answer, "created_at": iso_z(f.created_at)} for f in rows]}


@router.get("/scheduler")
def scheduler_jobs(container: ServiceContainer = Depends(get_container)):
    return {"jobs": jobs_info(getattr(container, "scheduler", None))}


@router.post("/simulate-change", status_code=202)
async def simulate_change(req: SimulateRequest, container: ServiceContainer = Depends(get_container)):
    """Belgenin metnine (yalnızca bu sistemde) yapay bir paragraf ekler/kaldırır ve o belgeyi yeniden tarar.

    Böylece "yalnızca değişen belge yeniden indekslenir ve change_log'a yazılır" davranışı
    canlı olarak gösterilebilir.
    """
    if not container.settings.enable_test_endpoints:
        raise HTTPException(status_code=403, detail="Test uç noktaları kapalı (ENABLE_TEST_ENDPOINTS=false)")
    if container.crawl_manager.is_running:
        raise HTTPException(status_code=409, detail="Zaten çalışan bir tarama var")
    with session_scope() as db:
        doc = db.get(Document, req.document_id)
        if doc is None:
            raise HTTPException(status_code=404, detail="Belge bulunamadı")
        url = doc.url
        row = db.scalar(select(SimulatedChange).where(SimulatedChange.url == url))
        if req.action == "apply":
            stamp = f"[TEST DEĞİŞİKLİĞİ – {utcnow():%d.%m.%Y %H:%M:%S} UTC]"
            text = (req.metin or "").strip()
            if "=>" in text:
                # "eski => yeni": metinde ilk geçen yer değiştirilir (ör. "en az %70 => en az %60")
                old, new = (part.strip() for part in text.split("=>", 1))
                if not old or not new:
                    raise HTTPException(status_code=400, detail="Biçim: eski metin => yeni metin")
                body = "\n".join(c.text for c in db.scalars(select(Chunk).where(Chunk.document_id == doc.id)))
                if not phrase_pattern(old).search(body):
                    raise HTTPException(status_code=400, detail=f"“{old}” bu belgede bulunamadı")
                patch = f"{SIMULATION_REPLACE_PREFIX}{old}::{new}"
            else:
                # Girilen metin (ör. yeni bir madde) sona eklenir; test olduğu metnin içinde de belirtilir
                patch = (f"{text} {stamp}" if text else
                         f"{stamp} Bu paragraf, artımlı güncelleme mekanizmasını göstermek için sisteme yapay "
                         "olarak eklenmiştir.")
            if row is None:
                db.add(SimulatedChange(url=url, patch_text=patch, active=True))
            else:
                row.patch_text, row.active = patch, True
        elif row is not None:
            row.active = False
    started = container.crawl_manager.start_background([], trigger=f"simulasyon:{req.action}", force=True,
                                                        only_urls=[url])
    if not started:
        raise HTTPException(status_code=409, detail="Zaten çalışan bir tarama var")
    return {"started": True, "url": url, "action": req.action}


@router.post("/reindex", status_code=202)
async def reindex(container: ServiceContainer = Depends(get_container)):
    if container.crawl_manager.is_running:
        raise HTTPException(status_code=409, detail="Tarama sürerken yeniden indeksleme yapılamaz")

    def work() -> dict:
        indexer = container.get_indexer()
        with session_scope() as db:
            return {"vectors": indexer.rebuild_vectors(db), "bm25": indexer.rebuild_bm25(db)}

    return await asyncio.to_thread(work)
