"""FastAPI uygulaması.

Çalıştırma:
    uvicorn app.main:app --host 0.0.0.0 --port 8000

Başlangıçta (lifespan):
  1. Veri dizinleri ve SQLite tabloları oluşturulur.
  2. Embedding modeli, reranker ve indeksler arka planda yüklenir (API hemen cevap verir).
  3. Zamanlayıcı başlatılır (duyurular 2 saatte bir, mevzuat her gece, diğerleri haftalık).
  4. İndeks boşsa tam tarama otomatik olarak başlar.
"""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select

from app import __version__
from app.api import admin, auth, chat, feedback, home, library, share, sources, tools
from app.config import Settings, get_settings
from app.crawler.discovery import ALL_GROUPS
from app.db.models import Chunk, DocStatus, Document
from app.db.session import configure_engine, init_db, session_scope
from app.scheduler.jobs import create_scheduler, overdue_groups
from app.services import ServiceContainer
from app.utils.logging import setup_logging
from app.utils.ratelimit import SlidingWindowRateLimiter

logger = logging.getLogger("app")


async def _startup_tasks(app: FastAPI) -> None:
    """Modelleri yükler, indeksi hizalar ve gerekiyorsa ilk taramayı başlatır."""
    container: ServiceContainer = app.state.container
    settings: Settings = app.state.settings
    try:  # önceki çalışmada yarıda kalan tarama kayıtları panelde "çalışıyor" görünmesin
        container.crawl_manager.close_interrupted_runs()
    except Exception as exc:  # pragma: no cover
        logger.warning("yarıda kalan tarama kayıtları kapatılamadı", extra={"error": str(exc)[:200]})
    try:
        await asyncio.to_thread(container.warmup)
    except Exception:
        logger.exception("model/indeks yüklemesi başarısız")
        return
    # Arama hattını ısıt (ilk embedding/reranker çağrısındaki ~1 sn'lik gecikme ilk öğrenciye yansımasın)
    try:
        await container.get_pipeline().retrieve("Devamsızlık sınırı nedir?", rewrite=False)
    except Exception as exc:  # pragma: no cover
        logger.warning("arama hattı ısıtılamadı", extra={"error": str(exc)[:200]})
    # LLM'i ısıt: yerel modeller (Ollama) ilk istekte belleğe yüklenir; ilk öğrenci beklemesin.
    llm = container.get_llm()
    if not llm.is_extractive and llm.available()[0]:
        try:
            from app.llm.base import ChatMessage

            await asyncio.wait_for(llm.agenerate([ChatMessage("user", "Merhaba, tek kelimeyle cevap ver: hazır mısın?")]), 120)
            logger.info("LLM ısıtıldı", extra={"llm": llm.label})
        except Exception as exc:
            logger.warning("LLM ısıtılamadı", extra={"llm": llm.label, "error": str(exc)[:200]})
    # Önceki taramalardan (ör. komut satırı) kalan değişiklik özetleri
    try:
        if await container.summarize_changes():
            logger.info("bekleyen değişiklik özetleri yazıldı")
    except Exception as exc:  # pragma: no cover
        logger.warning("değişiklik özetleri yazılamadı", extra={"error": str(exc)[:200]})
    with session_scope() as db:
        active = db.scalar(select(func.count()).where(Document.status == DocStatus.AKTIF.value)) or 0
        overdue = overdue_groups(settings, db) if active else []
    if active == 0 and settings.auto_crawl_on_empty:
        logger.info("indeks boş: ilk tam tarama otomatik başlatılıyor")
        container.crawl_manager.start_background(list(ALL_GROUPS), trigger="baslangic")
    elif overdue and settings.catch_up_missed_crawls and container.scheduler is not None:
        # Bilgisayar kapalıyken kaçırılan zamanlanmış taramalar tek seferde telafi edilir
        logger.info("kaçırılan taramalar telafi ediliyor", extra={"groups": overdue})
        container.crawl_manager.start_background(overdue, trigger="zamanlayici:telafi")


def mount_frontend(app: FastAPI, dist: Path) -> bool:
    """Derlenmiş React arayüzünü sunar (Docker ve nginx olmadan tek adres).

    `/assets/...` statik dosyaları doğrudan, diğer tüm yollar (`/`, `/admin` gibi tarayıcı tarafı sayfalar)
    `index.html` ile cevaplanır. API, `/health` ve `/docs` yolları önce kaydedildiği için etkilenmez.
    """
    dist = Path(dist).resolve()
    index = dist / "index.html"
    if not index.is_file():
        logger.info("arayüz derlemesi bulunamadı; yalnızca API sunuluyor", extra={"path": str(dist)})
        return False
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith(("api/", "docs", "redoc", "openapi")):
            raise HTTPException(status_code=404)
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and dist in candidate.parents:
            return FileResponse(candidate)  # favicon.svg vb.
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return True


def create_app(settings: Settings | None = None, container: ServiceContainer | None = None,
               run_startup_tasks: bool = True, enable_scheduler: bool | None = None) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_level, settings.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings.ensure_dirs()
        configure_engine(path=settings.sqlite_path)
        init_db()
        scheduler = None
        use_scheduler = settings.scheduler_enabled if enable_scheduler is None else enable_scheduler
        if use_scheduler:
            scheduler = create_scheduler(settings, app.state.container.crawl_manager)
            scheduler.start()
            logger.info("zamanlayıcı başlatıldı", extra={"jobs": [j.id for j in scheduler.get_jobs()]})
        app.state.container.scheduler = scheduler
        startup = asyncio.create_task(_startup_tasks(app)) if run_startup_tasks else None
        yield
        if startup is not None and not startup.done():
            startup.cancel()
        if scheduler is not None:
            scheduler.shutdown(wait=False)

    app = FastAPI(
        title="AREL Asistan API",
        version=__version__,
        description="İstanbul Arel Üniversitesi yönetmelik ve bilgi soru-cevap asistanı (RAG).",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.container = container or ServiceContainer(settings)
    app.state.chat_limiter = SlidingWindowRateLimiter(settings.rate_limit_per_minute, 60.0)
    app.state.login_limiter = SlidingWindowRateLimiter(10, 60.0)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def access_log(request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        if request.url.path != "/health":
            logger.info("istek", extra={
                "method": request.method, "path": request.url.path, "status": response.status_code,
                "duration_ms": int((time.perf_counter() - started) * 1000),
                "client": request.client.host if request.client else None,
            })
        return response

    @app.get("/health", tags=["sistem"])
    def health():
        with session_scope() as db:
            documents = db.scalar(select(func.count()).where(Document.status == DocStatus.AKTIF.value)) or 0
            chunks = db.scalar(select(func.count()).select_from(Chunk)) or 0
        c: ServiceContainer = app.state.container
        return {"status": "ok", "version": __version__, "ready": c.ready, "documents": documents,
                "chunks": chunks, "crawl_running": c.crawl_manager.is_running}

    app.include_router(chat.router)
    app.include_router(sources.router)
    app.include_router(feedback.router)
    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(home.router)
    app.include_router(tools.router)
    app.include_router(library.router)
    app.include_router(share.router)
    if settings.serve_frontend:
        mount_frontend(app, settings.frontend_dist)
    return app


app = create_app()

