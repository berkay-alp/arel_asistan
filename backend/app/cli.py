"""Komut satırı arayüzü.

Örnekler (backend/ dizininde):
    python -m app.cli crawl --katman all          # tam tarama
    python -m app.cli crawl --katman 1            # yalnızca yönetmelik/yönergeler
    python -m app.cli status                      # indeks özeti
    python -m app.cli ask "Devamsızlık sınırı nedir?"
    python -m app.cli simulate-change --document-id 5          # değişiklik simülasyonu
    python -m app.cli simulate-change --document-id 5 --revert
    python -m app.cli reindex                     # vektör + BM25'i SQLite'tan yeniden kur
    python -m app.cli download-models             # modelleri önceden indir

Not: API sunucusu çalışırken tarama için `POST /api/admin/crawl` kullanılmalıdır
(Makefile'daki `make crawl` bunu otomatik yapar); iki süreç aynı anda tarayamaz.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from sqlalchemy import func, select

from app.config import get_settings
from app.crawler.pipeline import groups_for_tier
from app.db.models import ChangeLog, Chunk, CrawlRun, Document, SimulatedChange
from app.db.session import configure_engine, init_db, session_scope
from app.services import ServiceContainer
from app.utils.dates import utcnow
from app.utils.logging import setup_logging


def _container() -> ServiceContainer:
    settings = get_settings()
    settings.ensure_dirs()
    configure_engine(path=settings.sqlite_path)
    init_db()
    return ServiceContainer(settings)


def cmd_crawl(args) -> int:
    container = _container()
    groups = groups_for_tier(args.katman)
    result = asyncio.run(container.crawl_manager.run(groups, trigger="cli", force=args.force))
    print(json.dumps({k: result.get(k) for k in ("run_id", "status", "counts", "duration_s", "error")},
                     ensure_ascii=False, indent=2, default=str))
    return 0 if result.get("status") == "completed" else 1


def cmd_reprocess(args) -> int:
    """Ağa çıkmadan ham dosyalardan yeniden işler (çıkarıcı/parçalayıcı değiştiğinde)."""
    container = _container()
    groups = groups_for_tier(args.katman)
    result = asyncio.run(container.crawl_manager.run(groups, trigger="cli:yeniden-isleme", offline=True,
                                                     rechunk=args.rechunk))
    print(json.dumps({k: result.get(k) for k in ("run_id", "status", "counts", "duration_s", "error")},
                     ensure_ascii=False, indent=2, default=str))
    return 0 if result.get("status") == "completed" else 1


def cmd_status(_args) -> int:
    _container()
    with session_scope() as db:
        by_type = db.execute(select(Document.source_type, Document.status, func.count())
                             .group_by(Document.source_type, Document.status)).all()
        chunks = db.scalar(select(func.count()).select_from(Chunk))
        last = db.scalar(select(CrawlRun).order_by(CrawlRun.id.desc()).limit(1))
        changes = db.scalar(select(func.count()).select_from(ChangeLog))
    print("Belge türü / durum / adet:")
    for source_type, status, count in sorted(by_type):
        print(f"  {source_type:<16} {status:<11} {count}")
    print(f"Toplam chunk: {chunks}   change_log kaydı: {changes}")
    if last:
        print(f"Son tarama: #{last.id} {last.status} {last.groups} {last.started_at:%Y-%m-%d %H:%M} "
              f"{(last.stats or {}).get('counts')}")
    return 0


def cmd_ask(args) -> int:
    container = _container()
    container.warmup()
    result = asyncio.run(container.get_pipeline().answer(args.question))
    print("\n=== CEVAP ===\n" + result["answer"])
    print("\n=== KAYNAKLAR ===")
    for src in result["sources"]:
        print(f"  {src['index']}. {src['citation']}  (skor {src['score']})  {src['url']}")
    print(f"\n[meta] {json.dumps(result['meta'], ensure_ascii=False)}  [sağlayıcı] {result['done'].get('provider')}")
    return 0


def cmd_simulate(args) -> int:
    container = _container()
    with session_scope() as db:
        doc = db.get(Document, args.document_id) if args.document_id else \
            db.scalar(select(Document).where(Document.url == args.url))
        if doc is None:
            print("Belge bulunamadı", file=sys.stderr)
            return 1
        url = doc.url
        row = db.scalar(select(SimulatedChange).where(SimulatedChange.url == url))
        if args.revert:
            if row:
                row.active = False
        else:
            patch = f"[TEST DEĞİŞİKLİĞİ – {utcnow():%d.%m.%Y %H:%M:%S} UTC] Artımlı güncelleme testi için eklenen paragraf."
            if row is None:
                db.add(SimulatedChange(url=url, patch_text=patch, active=True))
            else:
                row.patch_text, row.active = patch, True
    result = asyncio.run(container.crawl_manager.run([], trigger="cli:simulasyon", force=True, only_urls=[url]))
    print(json.dumps({k: result.get(k) for k in ("run_id", "status", "counts")}, ensure_ascii=False, default=str))
    return 0


INVALID_TEXT_SIGNATURES = ("User validation required", "captcha_resp", "Please type the text you see in the image",
                           "Validation request")


def cmd_purge(args) -> int:
    """Geçersiz içerikli belgeleri (WAF/CAPTCHA sayfası indekslenmiş olanlar ve isteğe bağlı olarak
    'hata' durumundakiler) indeksten tamamen siler; bir sonraki taramada yeniden eklenirler."""
    from sqlalchemy import or_

    from app.db.models import ChangeLog, DocStatus

    container = _container()
    indexer = container.get_indexer()
    with session_scope() as db:
        bad_ids = set(db.scalars(select(Chunk.document_id).where(
            or_(*[Chunk.text.contains(sig) for sig in INVALID_TEXT_SIGNATURES]))).all())
        if args.errors:
            bad_ids |= set(db.scalars(select(Document.id).where(Document.status == DocStatus.HATA.value)).all())
        purged = 0
        for doc in db.scalars(select(Document).where(Document.id.in_(bad_ids))).all():
            before = indexer.remove(db, doc)
            if doc.status == DocStatus.AKTIF.value:
                db.add(ChangeLog(document_id=doc.id, url=doc.url, title=doc.title, source_type=doc.source_type,
                                 change_type="kaldirildi", detail="Geçersiz içerik (WAF doğrulama sayfası) temizlendi",
                                 chunks_before=before, chunks_after=0))
            db.delete(doc)
            purged += 1
        indexer.commit(db)
    print(f"Temizlenen belge: {purged}")
    return 0


def cmd_reindex(_args) -> int:
    container = _container()
    indexer = container.get_indexer()
    with session_scope() as db:
        vectors = indexer.rebuild_vectors(db, progress=lambda d, t: print(f"\r  vektör: {d}/{t}", end=""))
        print()
        bm25 = indexer.rebuild_bm25(db)
    print(f"Yeniden indekslendi: {vectors} vektör, {bm25} BM25 kaydı")
    return 0


def cmd_download(_args) -> int:
    settings = get_settings()
    from app.indexing.embedder import build_embedder
    from app.retrieval.reranker import Reranker

    build_embedder(settings)
    if settings.reranker_enabled:
        Reranker(settings.reranker_model, device="cpu")
    print("Modeller indirildi/önbellekte.")
    return 0


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    setup_logging(settings.log_level, json_logs=False)
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="AREL Asistan komut satırı aracı")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("crawl", help="tarama çalıştırır")
    p.add_argument("--katman", default="all", help="1, 2, 3, 4, all veya grup adları (mevzuat,takvim,ogrenci,duyuru,akademik)")
    p.add_argument("--force", action="store_true", help="lastmod/304 kısayollarını atla")
    p.set_defaults(func=cmd_crawl)

    p = sub.add_parser("reprocess", help="ham dosyalardan ağsız yeniden işler (yalnızca değişenler indekslenir)")
    p.add_argument("--katman", default="all", help="1-4, all veya grup adları (mevzuat,takvim,ogrenci,duyuru,akademik)")
    p.add_argument("--rechunk", action="store_true", help="metin aynı olsa da yeniden parçala (parçalama ayarı değiştiyse)")
    p.set_defaults(func=cmd_reprocess)

    sub.add_parser("status", help="indeks özetini gösterir").set_defaults(func=cmd_status)

    p = sub.add_parser("ask", help="tek bir soru sorar")
    p.add_argument("question")
    p.set_defaults(func=cmd_ask)

    p = sub.add_parser("simulate-change", help="bir belgede içerik değişikliği simüle eder")
    p.add_argument("--document-id", type=int)
    p.add_argument("--url")
    p.add_argument("--revert", action="store_true")
    p.set_defaults(func=cmd_simulate)

    p = sub.add_parser("purge-invalid", help="WAF/CAPTCHA içerikli (ve isteğe bağlı hatalı) belgeleri indeksten siler")
    p.add_argument("--errors", action="store_true", help="'hata' durumundaki belgeleri de sil (yeniden denensin)")
    p.set_defaults(func=cmd_purge)

    sub.add_parser("reindex", help="vektör ve BM25 indekslerini yeniden kurar").set_defaults(func=cmd_reindex)
    sub.add_parser("download-models", help="embedding/reranker modellerini indirir").set_defaults(func=cmd_download)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
