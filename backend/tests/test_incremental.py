"""Artımlı indeksleme (değişiklik tespiti) testleri.

Senaryolar:
  * aynı içerik → hiçbir belge yeniden indekslenmez (koşullu GET 304 dahil),
  * ham bayt değişip metin aynı kalırsa → işlem yok,
  * içerik değişirse → yalnızca o belgenin eski chunk'ları silinir, yenileri eklenir,
  * başlangıç sayfasından kaldırılan veya 404 dönen belge → "kaldirildi" + indeksten çıkar,
  * değişiklik simülasyonu → yalnızca hedef belge yeniden indekslenir.
"""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import select

from app.crawler.pipeline import INTERRUPTED, CrawlAlreadyRunning
from app.db.models import ChangeLog, Chunk, CrawlRun, Document, SimulatedChange
from app.db.session import session_scope
from tests.helpers import (
    MEVZUAT_IFRAME,
    PDF_CIFT_ANADAL,
    PDF_ERASMUS,
    cift_anadal_pdf,
    mevzuat_iframe_html,
    seed_page_html,
    SEED_URL,
)

MEVZUAT_URL = "https://mevzuat.gov.tr/mevzuat?MevzuatNo=99999&MevzuatTertip=5&MevzuatTur=8"


def crawl(container, **kwargs) -> dict:
    return asyncio.run(container.crawl_manager.run(["mevzuat"], trigger="test", **kwargs))


def doc_state(url: str) -> dict:
    with session_scope() as db:
        doc = db.scalar(select(Document).where(Document.url == url))
        return {"id": doc.id, "status": doc.status, "chunk_ids": list(doc.chunk_ids), "hash": doc.content_hash}


def changes() -> list[tuple[str, str]]:
    with session_scope() as db:
        return [(c.url, c.change_type) for c in db.scalars(select(ChangeLog).order_by(ChangeLog.id))]


def index_ids(container) -> tuple[set[str], set[str]]:
    vector_ids = set(container.get_vector_store().collection.get(include=[])["ids"])
    bm25_ids = set(container.get_bm25()._items)
    return vector_ids, bm25_ids


def test_ilk_tarama_tum_belgeleri_ekler(container):
    result = crawl(container)
    assert result["status"] == "completed"
    assert result["counts"]["eklendi"] == 3  # 1 yönetmelik (mevzuat.gov.tr) + 2 yönerge PDF
    assert sorted(t for _, t in changes()) == ["eklendi"] * 3
    vector_ids, bm25_ids = index_ids(container)
    with session_scope() as db:
        chunk_ids = {c.id for c in db.scalars(select(Chunk))}
    assert chunk_ids and chunk_ids == vector_ids == bm25_ids
    yonetmelik = doc_state(MEVZUAT_URL)
    assert len(yonetmelik["chunk_ids"]) >= 9  # madde bazlı parçalandı


def test_ayni_icerik_ikinci_taramada_islem_yapilmaz(container, site):
    crawl(container)
    before = {url: doc_state(url) for url in (MEVZUAT_URL, PDF_CIFT_ANADAL, PDF_ERASMUS)}
    # Ham HTML değişsin ama metin aynı kalsın (ör. boşluklar, yan bloktaki duyuru listesi)
    site.set(MEVZUAT_IFRAME, mevzuat_iframe_html(extra_whitespace=True), etag=False)
    site.set(SEED_URL, seed_page_html(sidebar_note="yeni duyuru"), etag=False)

    result = crawl(container)
    assert result["counts"].get("degismedi") == 3
    assert "eklendi" not in result["counts"] and "guncellendi" not in result["counts"]
    assert len(changes()) == 3  # yeni change_log kaydı yok
    for url, state in before.items():
        assert doc_state(url)["chunk_ids"] == state["chunk_ids"]
    # PDF'ler koşullu GET ile istendi ve sunucu 304 döndü (içerik indirilmedi)
    assert site.statuses_for(PDF_CIFT_ANADAL)[-1] == 304


def test_degisen_belge_yeniden_indekslenir_digerleri_dokunulmaz(container, site):
    crawl(container)
    old = doc_state(PDF_CIFT_ANADAL)
    other = doc_state(PDF_ERASMUS)
    site.set(PDF_CIFT_ANADAL, cift_anadal_pdf(extra="Ek koşul: başvurular ÖBS üzerinden yapılır."),
             content_type="application/pdf")

    result = crawl(container)
    assert result["counts"].get("guncellendi") == 1
    assert result["counts"].get("degismedi") == 2
    new = doc_state(PDF_CIFT_ANADAL)
    assert new["hash"] != old["hash"]
    # Chunk kimlikleri içerikten türetilir: değişen chunk'ın kimliği değişir, aynı kalanlar korunur.
    stale = set(old["chunk_ids"]) - set(new["chunk_ids"])
    assert stale, "değişen chunk yeni kimlik almalı"
    vector_ids, bm25_ids = index_ids(container)
    assert not (stale & vector_ids) and not (stale & bm25_ids)  # eski chunk'lar silindi
    assert set(new["chunk_ids"]) <= vector_ids and set(new["chunk_ids"]) <= bm25_ids
    with session_scope() as db:
        stored = {c.id for c in db.scalars(select(Chunk).where(Chunk.document_id == new["id"]))}
    assert stored == set(new["chunk_ids"])
    assert doc_state(PDF_ERASMUS)["chunk_ids"] == other["chunk_ids"]  # diğer belge aynı
    assert changes()[-1] == (PDF_CIFT_ANADAL, "guncellendi")


def test_baglantisi_kaldirilan_belge_indeksten_cikar(container, site):
    crawl(container)
    removed_ids = doc_state(PDF_ERASMUS)["chunk_ids"]
    site.set(SEED_URL, seed_page_html(include_erasmus=False), etag=False)

    result = crawl(container)
    assert result["counts"].get("kaldirildi") == 1
    state = doc_state(PDF_ERASMUS)
    assert state["status"] == "kaldirildi" and state["chunk_ids"] == []
    vector_ids, bm25_ids = index_ids(container)
    assert not (set(removed_ids) & vector_ids) and not (set(removed_ids) & bm25_ids)
    with session_scope() as db:
        assert db.query(Chunk).filter(Chunk.document_id == state["id"]).count() == 0
    assert changes()[-1] == (PDF_ERASMUS, "kaldirildi")


def test_404_donen_belge_kaldirildi_olarak_isaretlenir(container, site):
    crawl(container)
    site.remove(PDF_CIFT_ANADAL)
    result = crawl(container)
    assert result["counts"].get("kaldirildi") == 1
    assert doc_state(PDF_CIFT_ANADAL)["status"] == "kaldirildi"


def test_baslangic_sayfasi_okunamazsa_hicbir_belge_silinmez(container, site):
    crawl(container)
    site.remove(SEED_URL)
    result = crawl(container)
    assert result["counts"].get("kaldirildi", 0) == 0
    assert doc_state(PDF_ERASMUS)["status"] == "aktif"


def test_degisiklik_simulasyonu_yalnizca_hedef_belgeyi_gunceller(container):
    crawl(container)
    target_before = doc_state(MEVZUAT_URL)
    other_before = doc_state(PDF_ERASMUS)
    with session_scope() as db:
        db.add(SimulatedChange(url=MEVZUAT_URL, patch_text="[TEST] Simülasyon paragrafı.", active=True))
    result = asyncio.run(container.crawl_manager.run([], trigger="test", force=True, only_urls=[MEVZUAT_URL]))
    assert result["counts"] == {"guncellendi": 1}
    assert doc_state(MEVZUAT_URL)["hash"] != target_before["hash"]
    assert doc_state(PDF_ERASMUS) == other_before
    with session_scope() as db:
        last = db.scalars(select(ChangeLog).order_by(ChangeLog.id.desc())).first()
        assert last.change_type == "guncellendi" and "simülasyon" in last.detail


CAPTCHA_HTML = ("<html><body><title>Validation request</title><h3>User validation required to continue..</h3>"
                "<form action='/captcha_resp'><input name='captcha_resp_txt'></form></body></html>")


def test_waf_dogrulama_sayfasi_indekslenmez_ve_hicbir_belge_silinmez(container, site):
    crawl(container)
    before = {url: doc_state(url) for url in (PDF_CIFT_ANADAL, PDF_ERASMUS)}
    # Site güvenlik duvarı her isteğe 200 + CAPTCHA sayfası döndürmeye başlasın
    for url in list(site.pages):
        if "arel.edu.tr" in url and not url.endswith("robots.txt"):
            site.set(url, CAPTCHA_HTML, etag=False)
    log_start = len(site.log)
    result = crawl(container, force=True)
    assert result["blocked_domains"] == ["arel.edu.tr"]
    assert result["counts"].get("kaldirildi", 0) == 0 and "eklendi" not in result["counts"]
    for url, state in before.items():
        assert doc_state(url)["status"] == "aktif"
        assert doc_state(url)["chunk_ids"] == state["chunk_ids"]
    with session_scope() as db:
        assert db.query(Chunk).filter(Chunk.text.contains("User validation required")).count() == 0
    # Devre kesici: ilk CAPTCHA yanıtından sonra arel.edu.tr'ye hiç istek gönderilmez
    run_log = site.log[log_start:]
    first_captcha = next(i for i, (u, s) in enumerate(run_log) if u.startswith("https://arel.edu.tr/universite"))
    assert not [u for u, _ in run_log[first_captcha + 1:] if "arel.edu.tr" in u]


def test_ayni_anda_iki_tarama_baslatilamaz(container):
    async def scenario():
        manager = container.crawl_manager
        async with manager._lock:  # çalışan bir taramayı taklit et
            assert manager.is_running
            assert manager.start_background(["mevzuat"]) is False
            with pytest.raises(CrawlAlreadyRunning):
                await manager.run(["mevzuat"])

    asyncio.run(scenario())


def _yarida_kalan_kayit() -> int:
    with session_scope() as db:
        run = CrawlRun(groups=["duyuru"], trigger="test", status="running")
        db.add(run)
        db.flush()
        return run.id


def test_yarida_kalan_tarama_kaydi_acilista_kapatilir(container):
    run_id = _yarida_kalan_kayit()
    assert container.crawl_manager.close_interrupted_runs() == 1
    with session_scope() as db:
        run = db.get(CrawlRun, run_id)
        assert run.status == INTERRUPTED and "yarıda kaldı" in run.error
    assert container.crawl_manager.close_interrupted_runs() == 0  # ikinci kez dokunulmaz


def test_yarida_kalan_tarama_kaydi_yeni_taramada_kapatilir(container):
    run_id = _yarida_kalan_kayit()
    result = crawl(container)
    with session_scope() as db:
        assert db.get(CrawlRun, run_id).status == INTERRUPTED
        assert db.get(CrawlRun, result["run_id"]).status == "completed"


def test_kilit_doluyken_yarida_kalan_kayda_dokunulmaz(container):
    from filelock import FileLock

    run_id = _yarida_kalan_kayit()
    container.settings.ensure_dirs()
    with FileLock(str(container.settings.lock_path)):  # başka bir süreç tarama yapıyor
        assert container.crawl_manager.close_interrupted_runs() == 0
    with session_scope() as db:
        assert db.get(CrawlRun, run_id).status == "running"
