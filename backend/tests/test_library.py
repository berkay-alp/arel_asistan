"""Yönetmelik kütüphanesi: maddelerin birleştirilmesi, metin içinde arama ve uç noktalar."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.db.models import ChatMessage, Chunk, Document
from app.db.session import session_scope
from app.library import article_key, build_sections, search_sections, searchable
from app.main import create_app

TITLE = "İstanbul Arel Üniversitesi Önlisans ve Lisans Eğitim-Öğretim ve Sınav Yönetmeliği"


def _chunk(doc_id: int, pos: int, kind: str, body: str, *, no: str | None = None, heading: str | None = None,
           part: str | None = None, bolum: str | None = None) -> Chunk:
    header = f"{TITLE}\n{bolum or ''}\nMadde {no} – {heading}" if no else TITLE
    meta = {"belge_adi": TITLE, "belge_turu": "yonetmelik", "chunk_type": kind, "madde_no": no,
            "madde_basligi": heading, "bolum": bolum, "parca": part, "document_id": doc_id,
            "url": f"https://mevzuat.gov.tr/{doc_id}"}
    return Chunk(id=f"{doc_id}:{pos}:x", document_id=doc_id, position=pos, text=f"{header}\n\n{body}", meta=meta)


def _regulation_chunks(doc_id: int) -> list[Chunk]:
    return [
        _chunk(doc_id, 0, "giris", "Resmî Gazete Tarihi: 3/11/2017 Sayı: 30229"),
        _chunk(doc_id, 1, "madde", "MADDE 1 – (1) Bu Yönetmeliğin amacı kayıt-kabul esaslarını düzenlemektir.",
               no="1", heading="Amaç", bolum="BİRİNCİ BÖLÜM"),
        _chunk(doc_id, 2, "madde_parca", "MADDE 25 – (1) Öğrenciler teorik derslere en az %70 devam etmek zorundadır.",
               no="25", heading="Devam ve devamsızlık", part="1/2", bolum="ÜÇÜNCÜ BÖLÜM"),
        _chunk(doc_id, 3, "madde_parca", "(2) Sağlık raporlu günlerde devam zorunluluğu aranmaz.",
               no="25", heading="Devam ve devamsızlık", part="2/2", bolum="ÜÇÜNCÜ BÖLÜM"),
        _chunk(doc_id, 4, "madde", "MADDE 43 – (1) Öğrenciler kayıt dondurma talebinde bulunabilirler.",
               no="43", heading="Kayıt dondurma", bolum="BEŞİNCİ BÖLÜM"),
        _chunk(doc_id, 5, "madde", "GEÇİCİ MADDE 1 – (1) Önceki öğrencilere eski hükümler uygulanır.",
               no="Geçici 1", heading="Geçiş hükmü"),
        _chunk(doc_id, 6, "ek", "EK-1 Başvuru dilekçesi"),
        _chunk(doc_id, 7, "ek", "EK-2 Taahhütname"),
    ]


def test_madde_anahtari():
    assert article_key("28") == "madde-28" and article_key("Geçici 1") == "madde-gecici-1"


def test_bolunmus_maddeler_birlestirilir():
    sections = build_sections(_regulation_chunks(1))
    assert [s.key for s in sections] == ["giris", "madde-1", "madde-25", "madde-43", "madde-gecici-1", "ekler"]
    article = sections[2].to_dict()
    assert article["title"] == "Devam ve devamsızlık" and article["part"] == "ÜÇÜNCÜ BÖLÜM"
    assert "%70" in article["text"] and "Sağlık raporlu" in article["text"] and len(article["chunk_ids"]) == 2
    assert not article["text"].startswith(TITLE)  # başlık bloğu atıldı
    assert "EK-1" in sections[-1].to_dict()["text"] and "EK-2" in sections[-1].to_dict()["text"]


def test_arama_turkce_karakterden_bagimsiz_ve_siralı():
    items = searchable(build_sections(_regulation_chunks(1)))
    count, best, hits = search_sections(items, ["kayit", "dondurma"])
    assert count == 1 and best == 3 and hits[0]["key"] == "madde-43"  # madde başlığında geçiyor
    count, best, hits = search_sections(items, ["saglik", "rapor"])
    assert count == 1 and hits[0]["key"] == "madde-25" and "Sağlık raporlu" in hits[0]["snippet"]
    assert search_sections(items, ["olmayan", "kelime"])[0] == 0


@pytest.fixture()
def client(container, test_settings):
    app = create_app(test_settings, container, run_startup_tasks=False, enable_scheduler=False)
    with TestClient(app) as c:
        yield c


def _seed():
    with session_scope() as db:
        db.add(Document(id=970, url="https://mevzuat.gov.tr/970", title=TITLE, source_type="yonetmelik", tier=1,
                        discovery_group="mevzuat", status="aktif"))
        db.add(Document(id=971, url="https://arel.edu.tr/duyuru/", title="Kayıt dondurma duyurusu", source_type="duyuru",
                        tier=3, discovery_group="duyuru", status="aktif"))
        db.flush()
        for chunk in _regulation_chunks(970):
            db.add(chunk)
        db.add(Chunk(id="971:0:x", document_id=971, position=0, text="Kayıt dondurma başvuruları başladı.", meta={}))
        db.add(ChatMessage(session_id="s1", role="assistant", content="...", sources=[{"document_id": 970}]))


def test_kutuphane_uc_noktalari(client):
    _seed()
    listing = client.get("/api/library").json()
    assert [x["id"] for x in listing["items"]] == [970]  # duyurular kütüphanede değil
    item = listing["items"][0]
    assert item["articles"] == 4 and item["program"] == "Ön lisans / Lisans" and listing["featured"] == [970]

    results = client.get("/api/library/search", params={"q": "kayit dondurma"}).json()["results"]
    assert [r["id"] for r in results] == [970] and results[0]["hits"][0]["key"] == "madde-43"

    doc = client.get("/api/library/970").json()
    assert [s["key"] for s in doc["sections"]][:3] == ["giris", "madde-1", "madde-25"] and doc["articles"] == 4
    assert client.get("/api/library/971").status_code == 404
    assert client.get("/api/library/search", params={"q": "a"}).status_code == 422
