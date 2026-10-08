"""Açılış ekranı (duyurular, yaklaşan tarihler) ve yönetim paneli (istatistik, cevaplanamayanlar, LAN) testleri."""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.analytics import topic_of
from app.db.models import Chunk, Document
from app.db.session import session_scope
from app.main import create_app
from app.processing.calendar_events import parse_calendar_events, pick_calendar, upcoming_events

ADMIN = {"Authorization": "Bearer test-token"}

CALENDAR_TEXT = """2026-2027 Akademik Takvimi – Lisans-Önlisans
GÜZ YARIYILI | Başlangıç Tarihi | Bitiş Tarihi
Akademik Faaliyet: KAYIT DONDURMA BAŞVURUSU | Başlangıç Tarihi: 22 Eylül 2026 Salı | Bitiş Tarihi: 23 Ekim 2026 Cuma
Akademik Faaliyet: DERSLERİN BAŞLAMASI/SONA ERMESİ | Başlangıç Tarihi: 22 Eylül 2026 Salı | Bitiş Tarihi: 16 Aralık 2026 Çarşamba
Akademik Faaliyet: FİNAL SINAVLARI | Başlangıç Tarihi: 23 Aralık 2026 Çarşamba | Bitiş Tarihi: 06 Ocak 2026 Çarşamba
GÜZ YARIYILI: Cumhuriyet Bayramı | Başlangıç Tarihi: 28 Ekim 2026 Çarşamba | Bitiş Tarihi: 29 Ekim 2026 Perşembe
Yılbaşı | 01 Ocak 2027 Cuma
Akademik Faaliyet: Eski etkinlik | Başlangıç Tarihi: 01 Eylül 2026 Salı | Bitiş Tarihi: 05 Eylül 2026 Cumartesi"""


def test_takvim_etkinlikleri_ayristirilir():
    events = {e.title: e for e in parse_calendar_events([CALENDAR_TEXT, CALENDAR_TEXT])}  # tekrarlar tekilleşir
    assert "Kayıt dondurma başvurusu" in events  # "Akademik Faaliyet:" öneki atıldı, büyük harf düzeltildi
    final = events["Final sınavları"]
    assert (final.start.date().isoformat(), final.end.date().isoformat()) == ("2026-12-23", "2027-01-06")  # yıl hatası
    assert events["Cumhuriyet Bayramı"].semester == "Güz yarıyılı"


def test_yaklasan_tarihler_onem_sirasina_gore():
    today = datetime(2026, 10, 8)
    items = upcoming_events(parse_calendar_events([CALENDAR_TEXT]), today, limit=10)
    titles = [i["title"] for i in items]
    assert titles[0] == "Kayıt dondurma başvurusu" and items[0]["ongoing"] and items[0]["days_to_end"] == 15
    assert "Derslerin başlaması/sona ermesi" not in titles  # dönem boyu süren etkinlik gösterilmez
    assert "Eski etkinlik" not in titles and "Cumhuriyet Bayramı" in titles


def test_programa_gore_takvim_secilir():
    docs = [(1, "2025-2026 Akademik Takvimi – Lisans-Önlisans", "u1"), (2, "2026-2027 Akademik Takvimi – Lisans-Önlisans", "u2"),
            (3, "2026-2027 Akademik Takvimi – Lisansüstü Eğitim Enstitüsü", "u3"), (4, "Yaz Okulu Akademik Takvimi", "u4")]
    assert pick_calendar(docs, None)[0] == 2 and pick_calendar(docs, "lisansustu")[0] == 3
    assert pick_calendar(docs, "tip")[0] == 2  # o programın takvimi yoksa genel takvim


@pytest.mark.parametrize("question, topic", [
    ("Devamsızlık sınırı nedir?", "Devam / devamsızlık"), ("Bütünleme ne zaman?", "Sınavlar ve bütünleme"),
    ("Yaz okulunda kaç ders alabilirim?", "Yaz okulu"), ("Kampüste kaç ağaç var?", "Diğer"),
])
def test_konu_siniflandirma(question, topic):
    assert topic_of(question) == topic


@pytest.fixture()
def client(container, test_settings):
    app = create_app(test_settings, container, run_startup_tasks=False, enable_scheduler=False)
    with TestClient(app) as c:
        yield c


def test_ana_ekran_duyurular_ve_takvim(client):
    from datetime import timedelta

    from app.utils.dates import format_tr_date, utcnow

    today = utcnow()
    text = (f"Akademik Faaliyet: Ders ekleme-bırakma | Başlangıç Tarihi: {format_tr_date(today - timedelta(days=3))} | "
            f"Bitiş Tarihi: {format_tr_date(today + timedelta(days=4))}\n"
            f"Mazeret sınavları | {format_tr_date(today + timedelta(days=20))}")
    with session_scope() as db:
        db.add(Document(id=901, url="https://arel.edu.tr/duyuru-1/", title="Ders kayıtları başladı", source_type="duyuru",
                        tier=3, discovery_group="duyuru", status="aktif", published_at=datetime(2026, 10, 1)))
        db.add(Document(id=902, url="https://arel.edu.tr/takvim/", title="2026-2027 Akademik Takvimi – Lisans-Önlisans",
                        source_type="akademik_takvim", tier=2, discovery_group="takvim", status="aktif"))
        db.flush()
        db.add(Chunk(id="902:0:x", document_id=902, position=0, text=text, meta={}))
    body = client.get("/api/home").json()
    assert any(a["title"] == "Ders kayıtları başladı" for a in body["announcements"])
    events = body["upcoming"]["events"]
    assert body["upcoming"]["calendar"].startswith("2026-2027")
    assert [e["title"] for e in events] == ["Ders ekleme-bırakma", "Mazeret sınavları"] and events[0]["ongoing"]


def test_yonetim_istatistik_ve_cevaplanamayanlar(client):
    client.post("/api/chat", json={"soru": "Kampüste kaç ağaç var?", "stream": False})
    client.post("/api/chat", json={"soru": "Kampüste kaç ağaç var?", "stream": False})
    client.post("/api/chat", json={"soru": "Merhaba", "stream": False})
    assert client.get("/api/admin/insights").status_code == 401
    insights = client.get("/api/admin/insights", headers=ADMIN).json()
    assert insights["totals"]["questions"] >= 3 and insights["totals"]["not_answered"] >= 2
    assert sum(d["smalltalk"] for d in insights["daily"]) >= 1
    unanswered = client.get("/api/admin/unanswered", headers=ADMIN).json()
    top = unanswered["not_found"][0]
    assert top["question"] == "Kampüste kaç ağaç var?" and top["count"] >= 2


def test_telefon_erisimi_bilgisi(client):
    body = client.get("/api/admin/lan", headers=ADMIN).json()
    assert body["enabled"] is False and body["qr_svg"] is None and isinstance(body["urls"], list)


def test_qr_kodu_resim_olarak_gosterilebilir():
    from app.lan import qr_svg

    svg = qr_svg("http://192.168.1.10:8000")
    # <img src="data:image/svg+xml,..."> olarak açılabilmesi için SVG ad alanı şart
    assert svg.startswith("<svg") and 'xmlns="http://www.w3.org/2000/svg"' in svg and "#00326e" in svg
