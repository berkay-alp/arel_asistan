"""Değişiklik özetleri: madde bazlı fark, kural tabanlı özet, LLM özeti ve uç noktalar."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.changes import ChunkSnapshot, clean_summary, compute_diff, fallback_summary, summarize_pending
from app.db.models import ChangeSummary, Document, SimulatedChange
from app.db.session import session_scope
from app.main import create_app
from tests.helpers import PDF_CIFT_ANADAL, cift_anadal_pdf

TITLE = "İstanbul Arel Üniversitesi Önlisans ve Lisans Eğitim-Öğretim ve Sınav Yönetmeliği"
MEVZUAT_URL = "https://mevzuat.gov.tr/mevzuat?MevzuatNo=99999&MevzuatTertip=5&MevzuatTur=8"


def _article(pos: int, no: str, heading: str, body: str) -> ChunkSnapshot:
    meta = {"belge_adi": TITLE, "chunk_type": "madde", "madde_no": no, "madde_basligi": heading}
    return ChunkSnapshot(f"x:{pos}", pos, f"{TITLE}\nMadde {no} – {heading}\n\n{body}", meta)


OLD = [
    _article(0, "1", "Amaç", "MADDE 1 – (1) Bu Yönetmeliğin amacı eğitim esaslarını düzenlemektir."),
    _article(1, "25", "Devam ve devamsızlık", "MADDE 25 – (1) Öğrenciler teorik derslere en az %70 devam etmek "
             "zorundadır. (2) Sağlık raporlu günlerde devam aranmaz."),
    _article(2, "30", "Mazeret sınavı", "MADDE 30 – (1) Mazeret sınavı bir kez yapılır."),
]
NEW = [
    OLD[0],
    _article(1, "25", "Devam ve devamsızlık", "MADDE 25 – (1) Öğrenciler teorik derslere en az %60 devam etmek "
             "zorundadır. (2) Sağlık raporlu günlerde devam aranmaz."),
    _article(3, "54", "Yaz okulu", "MADDE 54 – (1) Yaz okulunda en fazla dört ders alınabilir."),
]


def test_madde_bazli_fark():
    diff = compute_diff(OLD, NEW)
    assert [m["key"] for m in diff["modified"]] == ["madde-25"]
    change = diff["modified"][0]["changes"][0]
    assert "%70" in change["before"] and "%60" in change["after"] and "Sağlık" not in change["after"]  # yalnızca değişen fıkra
    assert [a["label"] for a in diff["added"]] == ["Madde 54"] and "dört ders" in diff["added"][0]["text"]
    assert [r["label"] for r in diff["removed"]] == ["Madde 30"]
    assert fallback_summary(diff) == "Madde 25 değişti; Madde 54 eklendi; Madde 30 kaldırıldı."


def test_madde_yapisi_olmayan_belgede_satir_farki():
    old = [ChunkSnapshot("t:0", 0, "Takvim\n\nFinal sınavları | 05 Ocak 2027\nBütünleme | 20 Ocak 2027", {})]
    new = [ChunkSnapshot("t:0", 0, "Takvim\n\nFinal sınavları | 07 Ocak 2027\nBütünleme | 20 Ocak 2027", {})]
    diff = compute_diff(old, new)
    assert diff["modified"][0]["label"] == "Metin"
    assert diff["modified"][0]["changes"] == [{"before": "Final sınavları | 05 Ocak 2027",
                                               "after": "Final sınavları | 07 Ocak 2027"}]
    assert compute_diff(old, old) == {"added": [], "removed": [], "modified": []}


def test_llm_ciktisi_temizlenir():
    raw = "Özet:\n1. Madde 25: devam şartı %70'ten %60'a indi.\n* Madde 54: yeni madde eklendi.\n\n- a"
    assert clean_summary(raw) == "- Madde 25: devam şartı %70'ten %60'a indi.\n- Madde 54: yeni madde eklendi."
    many = "\n".join(f"- Madde {i}: değişti." for i in range(1, 6))
    assert clean_summary(many).count("\n") == 2  # en fazla üç satır


def _summaries() -> list[ChangeSummary]:
    with session_scope() as db:
        rows = db.scalars(select(ChangeSummary).order_by(ChangeSummary.id)).all()
        db.expunge_all()
        return rows


def test_guncellenen_belge_icin_ozet_uretilir(container, site, test_settings):
    asyncio.run(container.crawl_manager.run(["mevzuat"], trigger="test"))
    assert _summaries() == []  # ilk eklemede özet yok
    site.set(PDF_CIFT_ANADAL, cift_anadal_pdf(extra="Ek koşul: başvurular ÖBS üzerinden yapılır."),
             content_type="application/pdf")
    asyncio.run(container.crawl_manager.run(["mevzuat"], trigger="test"))
    [row] = _summaries()
    assert row.status == "bekliyor" and not row.simulated and "değişti" in row.summary  # kural tabanlı özet
    assert any("ÖBS" in (c.get("after") or "") for m in row.diff["modified"] for c in m["changes"])

    assert asyncio.run(summarize_pending(container.get_llm())) == 1
    [row] = _summaries()
    assert row.status == "hazir" and row.summary.startswith("- Madde") and row.model == "fake:fake-model"

    app = create_app(test_settings, container, run_startup_tasks=False, enable_scheduler=False)
    with TestClient(app) as client:
        home = client.get("/api/home").json()
        assert home["changes"][0]["document_id"] == row.document_id and home["changes"][0]["summary"] == row.summary
        doc = client.get(f"/api/library/{row.document_id}").json()
        key = row.diff["modified"][0]["key"]
        assert doc["changed_sections"][key]["kind"] == "modified" and doc["summaries"][0]["status"] == "hazir"
        timeline = client.get("/api/changes").json()["items"]
        assert timeline[0]["change_type"] == "guncellendi" and timeline[0]["summary"] == row.summary


def _simulate(container, patch: str) -> list[ChangeSummary]:
    asyncio.run(container.crawl_manager.run(["mevzuat"], trigger="test"))
    with session_scope() as db:
        db.add(SimulatedChange(url=MEVZUAT_URL, active=True, patch_text=patch))
    asyncio.run(container.crawl_manager.run([], trigger="simulasyon:apply", force=True, only_urls=[MEVZUAT_URL]))
    return _summaries()


def test_simulasyonla_eklenen_madde_ozetlenir(container):
    # Örnek yönetmelik 9 maddelik: yeni madde 10 (parçalayıcı atıf sanmasın diye numara sıralı olmalı)
    [row] = _simulate(container, "MADDE 10 – (1) Yaz okulunda en fazla dört ders alınabilir. [TEST DEĞİŞİKLİĞİ]")
    assert row.simulated and [a["label"] for a in row.diff["added"]] == ["Madde 10"]
    assert row.summary == "Madde 10 eklendi."


def test_simulasyonla_degistirilen_ifade_once_sonra_gosterilir(container):
    [row] = _simulate(container, "DEĞİŞTİR::teorik derslere en az %70::teorik derslere en az %60")
    [modified] = row.diff["modified"]
    assert modified["label"] == "Madde 4" and row.summary == "Madde 4 değişti."
    assert "%70" in modified["changes"][0]["before"] and "%60" in modified["changes"][0]["after"]


def test_llm_kullanilamazsa_kural_tabanli_ozet_kalir(container, site, monkeypatch):
    asyncio.run(container.crawl_manager.run(["mevzuat"], trigger="test"))
    site.set(PDF_CIFT_ANADAL, cift_anadal_pdf(extra="Ek koşul: başvurular ÖBS üzerinden yapılır."),
             content_type="application/pdf")
    asyncio.run(container.crawl_manager.run(["mevzuat"], trigger="test"))
    llm = container.get_llm()

    async def failing(_messages):  # kota/ağ hatası
        raise RuntimeError("429 kota doldu")

    monkeypatch.setattr(llm, "agenerate", failing)
    for _ in range(3):  # üç denemeden sonra vazgeçilir
        asyncio.run(summarize_pending(llm))
    [row] = _summaries()
    assert row.status == "otomatik" and row.attempts == 3 and "değişti" in row.summary


@pytest.fixture()
def client(container, test_settings):
    app = create_app(test_settings, container, run_startup_tasks=False, enable_scheduler=False)
    with TestClient(app) as c:
        yield c


def _wait(predicate, seconds: float = 30.0):
    import time

    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.1)
    raise AssertionError("beklenen durum oluşmadı")


def test_yonetim_simulasyonu_uctan_uca(container, client):
    """Gerçek uç nokta: arka plan taraması uygulamanın olay döngüsünde başlar, bitince özet yazılır."""
    asyncio.run(container.crawl_manager.run(["mevzuat"], trigger="test"))
    with session_scope() as db:
        doc_id = db.scalar(select(Document.id).where(Document.url == MEVZUAT_URL))
    admin = {"Authorization": "Bearer test-token"}
    response = client.post("/api/admin/simulate-change", headers=admin,
                           json={"document_id": doc_id, "action": "apply", "metin": "en az %70 => en az %60"})
    assert response.status_code == 202, response.text
    _wait(lambda: not client.get("/api/admin/crawl/status", headers=admin).json()["progress"]["running"])
    changes = _wait(lambda: [c for c in client.get("/api/home").json()["changes"] if c["status"] == "hazir"])
    assert changes[0]["simulated"] and changes[0]["sections"][0]["label"] == "Madde 4"
    assert changes[0]["summary"] == "- Madde 4: kural güncellendi."


def test_simulasyon_metni_dogrulanir(client):
    with session_scope() as db:
        db.add(Document(id=990, url="https://mevzuat.gov.tr/990", title=TITLE, source_type="yonetmelik", tier=1,
                        discovery_group="mevzuat", status="aktif"))
    admin = {"Authorization": "Bearer test-token"}

    def post(metin: str):
        return client.post("/api/admin/simulate-change", headers=admin,
                           json={"document_id": 990, "action": "apply", "metin": metin})

    assert post("x" * 1501).status_code == 422
    assert post("olmayan ifade => yeni").status_code == 400  # değiştirilecek ifade belgede yok
    assert post(" => yeni").status_code == 400
