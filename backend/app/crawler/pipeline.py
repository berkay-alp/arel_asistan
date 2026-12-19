"""Tarama hattı: keşif → indirme → değişiklik tespiti → metin çıkarma → indeksleme.

Artımlı güncelleme (her belge için, ucuzdan pahalıya):

  1. **lastmod kısayolu**: Site haritası / WordPress `modified` tarihi kayıtlı değerle
     aynıysa (ve belge son 7 gün içinde indirilmişse) belge hiç indirilmez.
  2. **Koşullu GET**: Kayıtlı ETag / Last-Modified ile `If-None-Match` /
     `If-Modified-Since` gönderilir; sunucu 304 dönerse içerik indirilmez.
  3. **Ham hash**: İndirilen baytların SHA-256'sı aynıysa metin çıkarılmaz.
  4. **İçerik hash'i**: Temizlenmiş metnin SHA-256'sı aynıysa hiçbir şey yapılmaz.
  5. Hash değiştiyse: eski chunk'lar vektör DB ve BM25'ten silinir, yenileri eklenir,
     `change_log` tablosuna "guncellendi" (veya yeni belge için "eklendi") yazılır.

Başlangıç sayfasından artık bağlantı verilmeyen ya da 404/410 dönen belgeler
"kaldirildi" olarak işaretlenip indeksten çıkarılır. Kaldırma tespiti yalnızca o
grubun başlangıç sayfası bu turda başarıyla okunduysa yapılır (geçici bir ağ hatası
indeksi boşaltmasın diye).

Aynı anda iki tarama çalışamaz: süreç içinde `asyncio.Lock`, süreçler arasında dosya
kilidi (`filelock`) kullanılır. Tarama API'yi bloklamaz: arka plan görevi olarak
çalışır, ağır işler (PDF ayrıştırma, embedding) iş parçacıklarında yürütülür.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from filelock import FileLock, Timeout
from sqlalchemy import select

from app.config import Settings
from app.crawler.discovery import (
    ALL_GROUPS,
    TIER_GROUPS,
    DiscoveredDoc,
    Discoverer,
    attachment_docs,
)
from app.crawler.fetcher import WAF_STATUS, Fetcher, FetchResult, OfflineFetcher
from app.crawler.wordpress import WordPressClient, WordPressIndex
from app.changes import SUMMARY_TYPES, record_change_summary, snapshot
from app.db.models import ChangeLog, ChangeType, Chunk, CrawlRun, DocStatus, Document, SimulatedChange
from app.db.session import session_scope
from app.processing.cleaner import ARTICLE_START_RE
from app.processing.html_extract import LinkInfo, extract_legal_html, extract_wordpress_page
from app.processing.legal_chunker import ANNEX_RE
from app.processing.pdf_extract import extract_pdf
from app.processing.privacy import looks_like_personal_data
from app.utils.dates import iso_z, parse_http_date, utcnow
from app.utils.text import collapse_ws

if TYPE_CHECKING:  # pragma: no cover
    from app.indexing.indexer import Indexer

logger = logging.getLogger(__name__)

REFETCH_AFTER = timedelta(days=7)  # lastmod kısayoluna rağmen en az haftada bir içerik doğrulanır
# 404/410 dönen (kırık) bağlantılar bu süre boyunca yeniden istenmez (sitenin güvenlik duvarı art arda
# gelen 404'leri tarama davranışı olarak işaretleyebilir).
NOT_FOUND_RETRY_AFTER = timedelta(hours=72)
BM25_SAVE_EVERY = 25
# Bir grupta aktif belgelerin bu oranından fazlası "kaldırılacak" görünüyorsa kaldırma yapılmaz
# (keşif sayfası beklenmedik biçimde değişmiş/engellenmiş olabilir; yönetici incelemeli).
MAX_REMOVAL_RATIO = 0.3

# Süreç tarama sırasında kapandığında (bilgisayar kapatıldı / yeniden başlatıldı) kayıt "running" kalır;
# bir sonraki açılışta veya taramada bu durumla kapatılır.
INTERRUPTED = "interrupted"
INTERRUPTED_MESSAGE = "Tarama yarıda kaldı: sunucu tarama sırasında kapandı (bilgisayar kapatıldı veya yeniden başlatıldı)."


class CrawlAlreadyRunning(RuntimeError):
    """Başka bir tarama çalışırken yeni tarama istendi."""


@dataclass
class ExtractedDoc:
    title: str
    pages: list[tuple[int | None, str]]
    method: str
    page_count: int | None = None
    published_at: datetime | None = None
    modified_at: datetime | None = None
    links: list[LinkInfo] = field(default_factory=list)
    personal_data: bool = False

    @property
    def text(self) -> str:
        return "\n\n".join(t for _, t in self.pages if t)


@dataclass
class CrawlProgress:
    """Çalışan taramanın canlı durumu (yönetim panelindeki ilerleme çubuğu)."""

    run_id: int | None = None
    running: bool = False
    groups: list[str] = field(default_factory=list)
    trigger: str = ""
    stage: str = "bekliyor"
    total: int = 0
    processed: int = 0
    current_url: str | None = None
    counts: Counter = field(default_factory=Counter)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    message: str | None = None

    def to_dict(self) -> dict:
        percent = round(100 * self.processed / self.total, 1) if self.total else (100.0 if self.finished_at else 0.0)
        return {
            "run_id": self.run_id, "running": self.running, "groups": self.groups, "trigger": self.trigger,
            "stage": self.stage, "total": self.total, "processed": self.processed, "percent": percent,
            "current_url": self.current_url, "counts": dict(self.counts),
            "started_at": iso_z(self.started_at), "finished_at": iso_z(self.finished_at), "message": self.message,
        }


def groups_for_tier(tier: str | int | None) -> list[str]:
    """'1', '2', '3', '4', 'all' veya grup adını keşif gruplarına çevirir."""
    if tier is None or str(tier).lower() in ("all", "hepsi", "tum", "tümü", "0", ""):
        return list(ALL_GROUPS)
    text = str(tier).lower()
    if text.isdigit() and int(text) in TIER_GROUPS:
        return list(TIER_GROUPS[int(text)])
    groups = [g.strip() for g in text.split(",") if g.strip() in ALL_GROUPS]
    if not groups:
        raise ValueError(f"Geçersiz katman/grup: {tier}")
    return groups


def text_hash(text: str) -> str:
    return hashlib.sha256(collapse_ws(text).encode("utf-8")).hexdigest()


# Değişiklik simülasyonu: "DEĞİŞTİR::eski::yeni" metindeki ilk eşleşmeyi değiştirir, diğer metinler sona eklenir
SIMULATION_REPLACE_PREFIX = "DEĞİŞTİR::"


def phrase_pattern(phrase: str) -> re.Pattern[str]:
    """Kelimeler arasındaki boşluk/satır sonu farklarına toleranslı ifade deseni."""
    return re.compile(r"\s+".join(re.escape(part) for part in phrase.split()))


def apply_simulation(pages: list[tuple[int | None, str]], patch: str) -> list[tuple[int | None, str]]:
    if patch.startswith(SIMULATION_REPLACE_PREFIX):
        old, _, new = patch[len(SIMULATION_REPLACE_PREFIX):].partition("::")
        pattern = phrase_pattern(old)
        for i, (page_no, text) in enumerate(pages):
            if old.strip() and pattern.search(text):
                return [*pages[:i], (page_no, pattern.sub(lambda _: new, text, count=1)), *pages[i + 1:]]
        return pages  # ifade artık yoksa (belge değişmiş) dokunulmaz
    page_no, page_text = pages[-1]
    lines = page_text.split("\n")
    annex = next((i for i, line in enumerate(lines) if ANNEX_RE.match(line)), None)
    if ARTICLE_START_RE.match(patch.strip()) and annex is not None:
        # Yeni madde, gerçek yönetmeliklerde olduğu gibi eklerden (EK-1 ...) önceye yazılır
        text = "\n".join([*lines[:annex], "", patch, "", *lines[annex:]])
    else:
        text = f"{page_text}\n\n{patch}"
    return [*pages[:-1], (page_no, text)]


class CrawlManager:
    """Taramaları başlatır, kilitler ve ilerlemeyi raporlar."""

    def __init__(self, settings: Settings, indexer_provider: Callable[[], "Indexer"],
                 transport=None) -> None:
        self.settings = settings
        self.indexer_provider = indexer_provider
        self.transport = transport  # testlerde sahte HTTP katmanı
        self.progress = CrawlProgress()
        self._lock = asyncio.Lock()
        self._task: asyncio.Task | None = None
        self._indexed_since_save = 0
        self._rechunk = False
        # Arka plan taraması bitince çağrılır (ör. değişiklik özetlerinin LLM ile yazılması); ServiceContainer bağlar
        self.after_run: Callable[[], Awaitable[object]] | None = None

    # ------------------------------------------------------------------ dış arayüz
    @property
    def is_running(self) -> bool:
        return self._lock.locked() or (self._task is not None and not self._task.done())

    def start_background(self, groups: list[str], trigger: str = "manual", *, force: bool = False,
                         only_urls: list[str] | None = None) -> bool:
        """Taramayı arka planda başlatır; zaten çalışıyorsa False döner."""
        if self.is_running:
            return False
        self._task = asyncio.create_task(self._run_safely(groups, trigger, force, only_urls))
        return True

    async def _run_safely(self, groups, trigger, force, only_urls) -> None:
        try:
            await self.run(groups, trigger=trigger, force=force, only_urls=only_urls)
        except CrawlAlreadyRunning as exc:
            logger.warning("tarama başlatılamadı", extra={"reason": str(exc)})
            return
        except Exception:  # pragma: no cover - beklenmeyen hata loglanır
            logger.exception("tarama beklenmeyen bir hatayla durdu")
        if self.after_run is not None:
            try:
                await self.after_run()
            except Exception:  # pragma: no cover
                logger.exception("tarama sonrası işlem başarısız")

    @staticmethod
    def _close_stale_runs() -> int:
        """Süreç tarama sırasında kapandığı için "running" kalmış kayıtları "interrupted" olarak kapatır.

        Yalnızca tarama dosya kilidi tutulurken çağrılır: o anda hiçbir süreç tarama yapamayacağından
        "running" durumundaki her kayıt yarıda kalmış bir taramaya aittir.
        """
        with session_scope() as db:
            rows = db.scalars(select(CrawlRun).where(CrawlRun.status == "running")).all()
            for row in rows:
                row.status = INTERRUPTED
                row.error = INTERRUPTED_MESSAGE
        if rows:
            logger.info("yarıda kalan tarama kayıtları kapatıldı", extra={"count": len(rows)})
        return len(rows)

    def close_interrupted_runs(self) -> int:
        """Açılışta çağrılır: tarama yapılmıyorsa yarıda kalan kayıtları kapatır (kilit doluysa dokunmaz)."""
        if self.is_running:
            return 0
        self.settings.ensure_dirs()
        file_lock = FileLock(str(self.settings.lock_path), timeout=0)
        try:
            file_lock.acquire()
        except Timeout:
            return 0  # başka bir süreç (ör. komut satırı) tarama yapıyor
        try:
            return self._close_stale_runs()
        finally:
            file_lock.release()

    async def wait(self) -> None:
        if self._task is not None:
            await asyncio.shield(self._task)

    async def run(self, groups: list[str], *, trigger: str = "manual", force: bool = False,
                  only_urls: list[str] | None = None, offline: bool = False, rechunk: bool = False) -> dict:
        """Taramayı çalıştırır (bitene kadar bekler) ve özet istatistikleri döndürür.

        `offline=True`: ağa çıkmadan, kaydedilmiş ham dosyalardan yeniden işler (yalnızca metni
        gerçekten değişen belgeler yeniden indekslenir).
        `rechunk=True`: metin aynı olsa da belgeleri yeniden parçalar/indeksler (parçalama ayarı değiştiğinde).
        """
        self._rechunk = rechunk
        if self._lock.locked():
            raise CrawlAlreadyRunning("Bu süreçte zaten bir tarama çalışıyor")
        async with self._lock:
            self.settings.ensure_dirs()
            file_lock = FileLock(str(self.settings.lock_path), timeout=0)
            try:
                file_lock.acquire()
            except Timeout as exc:
                raise CrawlAlreadyRunning("Başka bir süreç tarama yapıyor (kilit dosyası dolu)") from exc
            try:
                self._close_stale_runs()
                return await self._run_locked(groups, trigger, force, only_urls, offline)
            finally:
                file_lock.release()

    def _offline_fetcher(self, groups: list[str]) -> tuple[OfflineFetcher, list[str]]:
        """Gruplardaki aktif belgeler için ham dosya eşlemesi kurar."""
        files_dir = self.settings.raw_dir / "files"
        mapping: dict[str, object] = {}
        urls: list[str] = []
        with session_scope() as db:
            rows = db.scalars(select(Document).where(Document.discovery_group.in_(groups),
                                                     Document.status == DocStatus.AKTIF.value)).all()
            for row in rows:
                path = next((p for p in (files_dir / f"{row.id}.pdf", files_dir / f"{row.id}.html") if p.exists()), None)
                if path is None:
                    continue
                urls.append(row.url)
                mapping[row.url] = path
                if row.fetch_url:
                    mapping[row.fetch_url] = path
        return OfflineFetcher(mapping), urls

    # ------------------------------------------------------------------ çekirdek
    async def _run_locked(self, groups: list[str], trigger: str, force: bool,
                          only_urls: list[str] | None, offline: bool = False) -> dict:
        started = utcnow()
        self.progress = CrawlProgress(running=True, groups=list(groups), trigger=trigger,
                                      stage="modeller yükleniyor", started_at=started)
        with session_scope() as db:
            run = CrawlRun(groups=list(groups), trigger=trigger, status="running", started_at=started)
            db.add(run)
            db.flush()
            run_id = run.id
        self.progress.run_id = run_id
        logger.info("tarama başladı", extra={"run_id": run_id, "groups": groups, "trigger": trigger})

        status, error = "completed", None
        stats: dict = {}
        errors: list[str] = []
        try:
            indexer = await asyncio.to_thread(self.indexer_provider)
            if offline:
                fetcher_cm, offline_urls = self._offline_fetcher(groups)
                only_urls, force = offline_urls, True
            else:
                fetcher_cm = Fetcher(self.settings, transport=self.transport)
            async with fetcher_cm as fetcher:
                self.progress.stage = "keşif"
                if offline:
                    wp_index = WordPressIndex({}, "offline")
                else:
                    wp_index = await WordPressClient(fetcher, self.settings.site_base_url).build_index()
                if only_urls:
                    docs, group_ok = self._docs_from_db(only_urls), {}
                else:
                    discovery = await Discoverer(self.settings, fetcher, wp_index).discover(groups)
                    docs, group_ok = discovery.docs, discovery.group_ok
                    errors.extend(discovery.errors)
                self.progress.total = len(docs)
                self.progress.stage = "indirme ve indeksleme"

                seen: set[str] = set()
                queue: asyncio.Queue[DiscoveredDoc] = asyncio.Queue()
                for doc in docs:
                    queue.put_nowait(doc)

                async def worker() -> None:
                    while True:
                        doc = await queue.get()
                        try:
                            if doc.url in seen:
                                continue
                            seen.add(doc.url)
                            self.progress.current_url = doc.url
                            outcome, children = await self._process(doc, fetcher, indexer, run_id, force)
                            self.progress.counts[outcome] += 1
                            for child in children:
                                if child.url not in seen:
                                    queue.put_nowait(child)
                                    self.progress.total += 1
                        except Exception as exc:  # tek belge hatası taramayı durdurmaz
                            logger.exception("belge işlenemedi", extra={"url": doc.url})
                            self.progress.counts["hata"] += 1
                            errors.append(f"{doc.url}: {type(exc).__name__}: {exc}")
                        finally:
                            self.progress.processed += 1
                            queue.task_done()

                workers = [asyncio.create_task(worker()) for _ in range(max(1, self.settings.max_concurrency))]
                await queue.join()
                for w in workers:
                    w.cancel()

                if fetcher.blocked_domains:
                    # WAF engeli: bu turda kaldırma tespiti güvenilir değildir.
                    errors.append("WAF doğrulama sayfası alındı: " + ", ".join(sorted(fetcher.blocked_domains)))
                    logger.warning("WAF engeli nedeniyle kaldırma tespiti atlandı",
                                   extra={"domains": sorted(fetcher.blocked_domains)})
                elif not only_urls:
                    self.progress.stage = "kaldırılan belgeler"
                    removed = self._detect_removed(groups, group_ok, seen, indexer, run_id)
                    self.progress.counts["kaldirildi"] += removed
                stats = {
                    "discovered": len(docs), "processed": self.progress.processed,
                    "counts": dict(self.progress.counts), "wp_index": wp_index.source,
                    "wp_urls": len(wp_index), "fetch": dict(fetcher.stats),
                    "group_ok": group_ok, "blocked_domains": sorted(fetcher.blocked_domains),
                    "errors": errors[:50],
                }
                if fetcher.blocked_domains:
                    self.progress.message = ("Site güvenlik duvarı doğrulama istedi; tarama bu alan adı için "
                                             "durduruldu, mevcut indeks korundu.")
            with session_scope() as db:
                indexer.commit(db)
        except Exception as exc:
            status, error = "failed", f"{type(exc).__name__}: {exc}"
            logger.exception("tarama başarısız", extra={"run_id": run_id})
        finally:
            finished = utcnow()
            stats["duration_s"] = round((finished - started).total_seconds(), 1)
            with session_scope() as db:
                run = db.get(CrawlRun, run_id)
                if run is not None:
                    run.status, run.finished_at, run.stats, run.error = status, finished, stats, error
            self.progress.running = False
            self.progress.finished_at = finished
            self.progress.stage = "tamamlandı" if status == "completed" else "hata"
            self.progress.current_url = None
            if error:
                self.progress.message = error
            logger.info("tarama bitti", extra={"run_id": run_id, "status": status, "stats": stats.get("counts"),
                                               "duration_s": stats.get("duration_s")})
        return {"run_id": run_id, "status": status, "error": error, **stats}

    # ------------------------------------------------------------------ yardımcılar
    def _docs_from_db(self, urls: list[str]) -> list[DiscoveredDoc]:
        docs: list[DiscoveredDoc] = []
        with session_scope() as db:
            for url in urls:
                row = db.scalar(select(Document).where(Document.url == url))
                if row is None:
                    continue
                docs.append(DiscoveredDoc(
                    url=row.url, title=row.title, source_type=row.source_type, tier=row.tier,
                    group=row.discovery_group, kind=row.content_kind or "html", fetch_url=row.fetch_url,
                    parent_url=row.parent_url, published_at=row.published_at, wp_modified=row.wp_modified,
                ))
        return docs

    @staticmethod
    def _active_patch(db, url: str) -> str | None:
        row = db.scalar(select(SimulatedChange).where(SimulatedChange.url == url, SimulatedChange.active.is_(True)))
        return row.patch_text if row else None

    @staticmethod
    def _log(db, document: Document, change_type: str, run_id: int | None, detail: str | None = None,
             old_hash: str | None = None, new_hash: str | None = None,
             before: int | None = None, after: int | None = None) -> ChangeLog:
        row = ChangeLog(
            document_id=document.id, url=document.url, title=document.title, source_type=document.source_type,
            change_type=change_type, detail=detail, old_hash=old_hash, new_hash=new_hash,
            chunks_before=before, chunks_after=after, crawl_run_id=run_id,
        )
        db.add(row)
        return row

    def _existing_children(self, parent_url: str) -> list[DiscoveredDoc]:
        with session_scope() as db:
            rows = db.scalars(select(Document).where(Document.parent_url == parent_url,
                                                     Document.status != DocStatus.KALDIRILDI.value)).all()
            return [DiscoveredDoc(url=r.url, title=r.title, source_type=r.source_type, tier=r.tier,
                                  group=r.discovery_group, kind=r.content_kind or "pdf", parent_url=parent_url,
                                  published_at=r.published_at, fetch_url=r.fetch_url) for r in rows]

    def _save_raw(self, doc_id: int, result: FetchResult, extracted: ExtractedDoc, doc: DiscoveredDoc) -> None:
        if not self.settings.save_raw_files:
            return
        try:
            files_dir = self.settings.raw_dir / "files"
            text_dir = self.settings.raw_dir / "text"
            files_dir.mkdir(parents=True, exist_ok=True)
            text_dir.mkdir(parents=True, exist_ok=True)
            ext = "pdf" if result.is_pdf else "html"
            (files_dir / f"{doc_id}.{ext}").write_bytes(result.content)
            payload = {
                "document_id": doc_id, "url": doc.url, "title": extracted.title, "source_type": doc.source_type,
                "tier": doc.tier, "group": doc.group, "method": extracted.method,
                "published_at": iso_z(doc.published_at or extracted.published_at),
                "pages": [[p, t] for p, t in extracted.pages],
            }
            (text_dir / f"{doc_id}.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        except OSError as exc:  # pragma: no cover
            logger.warning("ham dosya kaydedilemedi", extra={"error": str(exc)})

    def _extract(self, doc: DiscoveredDoc, result: FetchResult) -> ExtractedDoc:
        """İndirilen içerikten metin çıkarır (iş parçacığında çalışır)."""
        s = self.settings
        if result.is_pdf:
            pdf = extract_pdf(result.content, ocr_enabled=s.ocr_enabled, ocr_lang=s.ocr_lang,
                              tesseract_cmd=s.tesseract_cmd, min_chars_per_page=s.ocr_min_chars_per_page)
            extracted = ExtractedDoc(title=doc.title or pdf.title, pages=pdf.pages, method=pdf.method,
                                     page_count=pdf.page_count)
            # Duyuru ekleri ve diğer ekler için içerik tabanlı kişisel veri kontrolü
            if doc.parent_url and (doc.group == "duyuru" or doc.source_type == "duyuru"):
                extracted.personal_data = looks_like_personal_data(extracted.text)
            return extracted
        if doc.kind == "pdf":
            raise ValueError(f"PDF bekleniyordu, gelen içerik türü: {result.content_type or 'bilinmiyor'}")
        html = result.text()
        if doc.kind == "mevzuat":
            ex = extract_legal_html(html, doc.url)
            return ExtractedDoc(title=doc.title or ex.title, pages=[(None, ex.text)], method=ex.method)
        ex = extract_wordpress_page(html, doc.url)
        title = doc.title if doc.source_type in ("duyuru", "akademik_takvim") and doc.title else (ex.title or doc.title)
        return ExtractedDoc(title=title, pages=[(None, ex.text)], method=ex.method,
                            published_at=ex.published_at, modified_at=ex.modified_at, links=ex.links)

    # ------------------------------------------------------------------ tek belge
    async def _process(self, doc: DiscoveredDoc, fetcher: Fetcher, indexer: "Indexer", run_id: int,
                       force: bool) -> tuple[str, list[DiscoveredDoc]]:
        """Bir belgeyi işler. Döndürür: (sonuç, ek belge listesi)."""
        now = utcnow()
        with session_scope() as db:
            existing = db.scalar(select(Document).where(Document.url == doc.url))
            snap = None
            if existing is not None:
                snap = {
                    "id": existing.id, "status": existing.status, "wp_modified": existing.wp_modified,
                    "etag": existing.etag, "last_modified": existing.last_modified, "raw_hash": existing.raw_hash,
                    "content_hash": existing.content_hash, "last_fetched": existing.last_fetched_at,
                    "chunk_count": existing.chunk_count, "error": existing.error,
                    "last_crawled": existing.last_crawled_at,
                }
            patch = self._active_patch(db, doc.url)
        # Yakın zamanda 404/410 dönmüş kırık bağlantı: yeniden isteme
        if (snap is not None and not force and snap["status"] == DocStatus.KALDIRILDI.value
                and (snap["error"] or "").startswith(("HTTP 404", "HTTP 410"))
                and snap["last_crawled"] and now - snap["last_crawled"] < NOT_FOUND_RETRY_AFTER):
            return "atlandi", []
        simulated = patch is not None
        is_active = snap is not None and snap["status"] == DocStatus.AKTIF.value and bool(snap["content_hash"])
        shortcut_ok = is_active and not force and not simulated

        def mark_unchanged(**updates) -> None:
            with session_scope() as db:
                row = db.get(Document, snap["id"])
                row.last_crawled_at = now
                row.error = None
                for key, value in updates.items():
                    setattr(row, key, value)

        # 1) lastmod kısayolu
        if (shortcut_ok and doc.wp_modified and snap["wp_modified"] == doc.wp_modified
                and snap["last_fetched"] and now - snap["last_fetched"] < REFETCH_AFTER):
            mark_unchanged()
            children = self._existing_children(doc.url) if doc.follow_attachments else []
            return "degismedi", children

        # 2) indirme (koşullu GET)
        result = await fetcher.fetch(
            doc.download_url,
            etag=snap["etag"] if shortcut_ok else None,
            last_modified=snap["last_modified"] if shortcut_ok else None,
        )
        if result.not_modified:
            mark_unchanged(last_fetched_at=now, wp_modified=doc.wp_modified or snap["wp_modified"])
            children = self._existing_children(doc.url) if doc.follow_attachments else []
            return "degismedi", children

        if result.status in (404, 410):
            if snap is not None and snap["status"] != DocStatus.KALDIRILDI.value:
                with session_scope() as db:
                    row = db.get(Document, snap["id"])
                    before = indexer.remove(db, row)
                    row.status, row.error, row.last_crawled_at = DocStatus.KALDIRILDI.value, f"HTTP {result.status}", now
                    row.last_changed_at = now
                    self._log(db, row, ChangeType.KALDIRILDI.value, run_id, f"Kaynak {result.status} döndü",
                              old_hash=snap["content_hash"], before=before, after=0)
                return "kaldirildi", []
            # Hiç indekslenmemiş kırık bağlantı: bir süre yeniden istenmemesi için kaydı tutulur.
            with session_scope() as db:
                row = db.get(Document, snap["id"]) if snap else self._new_document(db, doc, now)
                row.status, row.error, row.last_crawled_at = DocStatus.KALDIRILDI.value, f"HTTP {result.status}", now
            return "atlandi", []

        if result.status == WAF_STATUS:
            # Güvenlik duvarı engeli: yeni kayıt açılmaz, mevcut belge ve chunk'ları korunur.
            if snap is not None:
                with session_scope() as db:
                    row = db.get(Document, snap["id"])
                    row.error, row.last_crawled_at = result.error, now
            children = self._existing_children(doc.url) if doc.follow_attachments else []
            return "waf_engeli", children

        if not result.ok:
            message = result.error or f"HTTP {result.status}"
            with session_scope() as db:
                if snap is None:
                    row = self._new_document(db, doc, now)
                    row.status, row.error = DocStatus.HATA.value, message
                    db.flush()
                    self._log(db, row, ChangeType.HATA.value, run_id, message)
                else:
                    row = db.get(Document, snap["id"])
                    row.error, row.last_crawled_at = message, now
            return "hata", []

        # 3) ham hash
        raw_hash = hashlib.sha256(result.content).hexdigest()
        if shortcut_ok and snap["raw_hash"] == raw_hash:
            mark_unchanged(last_fetched_at=now, etag=result.etag, last_modified=result.last_modified,
                           wp_modified=doc.wp_modified or snap["wp_modified"])
            children = self._existing_children(doc.url) if doc.follow_attachments else []
            return "degismedi", children

        # 4) metin çıkarma
        try:
            extracted = await asyncio.to_thread(self._extract, doc, result)
        except Exception as exc:
            message = f"metin çıkarılamadı: {exc}"
            logger.warning("çıkarma hatası", extra={"url": doc.url, "error": str(exc)})
            with session_scope() as db:
                row = db.get(Document, snap["id"]) if snap else self._new_document(db, doc, now)
                row.error, row.last_crawled_at = message, now
                if snap is None:
                    row.status = DocStatus.HATA.value
            return "hata", []

        if extracted.personal_data:
            logger.info("kişisel veri içeren ek indekslenmedi", extra={"url": doc.url})
            if snap is not None and snap["status"] == DocStatus.AKTIF.value:
                with session_scope() as db:
                    row = db.get(Document, snap["id"])
                    before = indexer.remove(db, row)
                    row.status, row.error = DocStatus.KALDIRILDI.value, "kişisel veri içeriyor"
                    self._log(db, row, ChangeType.KALDIRILDI.value, run_id, "Kişisel veri içerdiği için indeksten çıkarıldı",
                              before=before, after=0)
            return "atlandi", []

        children: list[DiscoveredDoc] = []
        if doc.follow_attachments and extracted.links:
            children, skipped = attachment_docs(doc, extracted.links, self.settings.max_attachments_per_page)
            if skipped:
                self.progress.counts["kisisel_veri_eki_atlandi"] += skipped

        if simulated and extracted.pages:
            extracted.pages = apply_simulation(extracted.pages, patch)
        full_text = extracted.text
        if len(collapse_ws(full_text)) < 30:
            with session_scope() as db:
                row = db.get(Document, snap["id"]) if snap else self._new_document(db, doc, now)
                row.error, row.last_crawled_at = "anlamlı metin çıkarılamadı (taranmış PDF olabilir)", now
                row.raw_hash, row.etag, row.last_modified = raw_hash, result.etag, result.last_modified
                if snap is None:
                    row.status = DocStatus.HATA.value
                    db.flush()
                    self._log(db, row, ChangeType.HATA.value, run_id, row.error)
            return "hata", children

        content_hash = text_hash(full_text)
        if is_active and snap["content_hash"] == content_hash and not self._rechunk:
            mark_unchanged(last_fetched_at=now, raw_hash=raw_hash, etag=result.etag,
                           last_modified=result.last_modified, wp_modified=doc.wp_modified or snap["wp_modified"])
            return "degismedi", children

        # 5) (yeniden) indeksleme
        with session_scope() as db:
            row = db.get(Document, snap["id"]) if snap else self._new_document(db, doc, now)
            db.flush()
            doc_id = row.id
        updated_at = (doc.wp_modified or extracted.modified_at or parse_http_date(result.last_modified) or now)
        published_at = doc.published_at or extracted.published_at
        prepared = await asyncio.to_thread(
            indexer.prepare, document_id=doc_id, title=extracted.title or doc.title, source_type=doc.source_type,
            url=doc.url, tier=doc.tier, pages=extracted.pages, published_at=published_at, updated_at=updated_at,
        )
        with session_scope() as db:
            row = db.get(Document, doc_id)
            was_active = row.status == DocStatus.AKTIF.value and bool(row.content_hash)
            old_hash = row.content_hash
            # Değişiklik özeti için eski parçalar silinmeden önce okunur (yalnızca kütüphanedeki belge türleri)
            old_chunks = (snapshot(db.scalars(select(Chunk).where(Chunk.document_id == doc_id)).all())
                          if was_active and doc.source_type in SUMMARY_TYPES else None)
            before, after = indexer.apply(db, row, prepared)
            row.title = extracted.title or doc.title or row.title
            row.status, row.error = DocStatus.AKTIF.value, None
            row.content_hash, row.raw_hash = content_hash, raw_hash
            row.etag, row.last_modified = result.etag, result.last_modified
            row.wp_modified = doc.wp_modified or row.wp_modified
            row.published_at = published_at
            row.last_crawled_at = row.last_fetched_at = row.last_changed_at = now
            row.char_count = len(full_text)
            row.page_count = extracted.page_count
            row.extraction_method = extracted.method
            row.content_kind = "pdf" if result.is_pdf else doc.kind
            change = ChangeType.GUNCELLENDI.value if was_active else ChangeType.EKLENDI.value
            detail = f"{before} → {after} chunk" if was_active else f"{after} chunk eklendi"
            if simulated:
                detail += " (değişiklik simülasyonu)"
            log = self._log(db, row, change, run_id, detail, old_hash=old_hash, new_hash=content_hash,
                            before=before if was_active else None, after=after)
            if change == ChangeType.GUNCELLENDI.value and old_chunks is not None:
                db.flush()  # değişiklik kaydının kimliği ve yeni parçalar
                new_chunks = db.scalars(select(Chunk).where(Chunk.document_id == doc_id)).all()
                record_change_summary(db, log, row, old_chunks, new_chunks,
                                      simulated=simulated or self.progress.trigger.startswith("simulasyon"))
            self._indexed_since_save += 1
            if self._indexed_since_save >= BM25_SAVE_EVERY:
                indexer.commit(db)
                self._indexed_since_save = 0
        self._save_raw(doc_id, result, extracted, doc)
        logger.info("belge indekslendi", extra={"url": doc.url, "change": change, "chunks": after,
                                                "method": extracted.method})
        return change, children

    def _new_document(self, db, doc: DiscoveredDoc, now: datetime) -> Document:
        row = Document(
            url=doc.url, fetch_url=doc.fetch_url, title=doc.title or doc.url, source_type=doc.source_type,
            tier=doc.tier, discovery_group=doc.group, parent_url=doc.parent_url, content_kind=doc.kind,
            wp_modified=doc.wp_modified, published_at=doc.published_at, status=DocStatus.AKTIF.value,
            last_crawled_at=now, chunk_ids=[], chunk_count=0,
        )
        db.add(row)
        db.flush()
        return row

    # ------------------------------------------------------------------ kaldırma tespiti
    def _detect_removed(self, groups: list[str], group_ok: dict[str, bool], seen: set[str],
                        indexer: "Indexer", run_id: int) -> int:
        removed = 0
        now = utcnow()
        with session_scope() as db:
            for group in groups:
                if not group_ok.get(group):
                    logger.warning("keşif başarısız olduğu için kaldırma tespiti atlandı", extra={"group": group})
                    continue
                rows = db.scalars(select(Document).where(
                    Document.discovery_group == group, Document.status != DocStatus.KALDIRILDI.value)).all()
                doomed = [row for row in rows if row.url not in seen]
                active_count = sum(1 for row in rows if row.status == DocStatus.AKTIF.value)
                if active_count >= 10 and len(doomed) > MAX_REMOVAL_RATIO * active_count:
                    logger.warning("şüpheli toplu kaldırma atlandı; keşif sayfasını kontrol edin",
                                   extra={"group": group, "candidates": len(doomed), "active": active_count})
                    continue
                for row in doomed:
                    before = indexer.remove(db, row)
                    row.status, row.last_changed_at, row.last_crawled_at = DocStatus.KALDIRILDI.value, now, now
                    reason = ("Duyuru, indekslenen zaman penceresinin dışına çıktı" if group == "duyuru" and not row.parent_url
                              else "Başlangıç sayfasından artık bağlantı verilmiyor")
                    row.error = reason
                    self._log(db, row, ChangeType.KALDIRILDI.value, run_id, reason,
                              old_hash=row.content_hash, before=before, after=0)
                    removed += 1
        if removed:
            logger.info("kaldırılan belgeler işaretlendi", extra={"count": removed})
        return removed
