"""Hesaplayıcı kuralları: yönetmelik metninden harf notu tablosu, devam şartı, onur ve mezuniyet eşikleri."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.db.models import Chunk, Document
from app.db.session import session_scope
from app.main import create_app
from app.processing.academic_rules import (
    parse_attendance,
    parse_grade_table,
    parse_honors,
    parse_min_graduation_gpa,
    parse_semester_weeks,
)

# Üç yönetmelikteki gerçek tablo biçimleri (taranmış metinden)
ONLISANS_TABLE = (
    "MADDE 28 – (1) Başarı notunun hesaplanması ilişkin düzenlemeler ve tanımlamalar Yönerge ile belirlenir.\n"
    "(2) Ders başarı notları, aşağıda gösterilen harfler ve bunlara karşılık gelen 0.00 ile 4.00 arasında verilen "
    "katsayılar ile belirlenir. Not Aralığı | Harf Notu | Katsayı | Açıklaması Not Aralığı: 90-100 | Harf Notu: AA | "
    "Katsayı: 4,00 | Açıklaması: Üstün Başarılı Not Aralığı: 85-89 | Harf Notu: BA | Katsayı: 3,50 | Açıklaması: Çok "
    "İyi Not Aralığı: 80-84 | Harf Notu: BB | Katsayı: 3,00 | Açıklaması: İyi Not Aralığı: 75-79 | Harf Notu: CB | "
    "Katsayı: 2,50 | Açıklaması: Orta Not Aralığı: 70-74 | Harf Notu: CC | Katsayı: 2,00 | Açıklaması: Yeterli Not "
    "Aralığı: 60-69 | Harf Notu: DC | Katsayı: 1,50 | Açıklaması: Koşullu Başarılı 50-59 | DD | 1,00 Not Aralığı: "
    "40-49 | Harf Notu: FD | Katsayı: 0,50 | Açıklaması: Başarısız, tekrarı gerekir Not Aralığı: 30-39 | Harf Notu: "
    "FF | Katsayı: 0,00 | Açıklaması: Başarısız, tekrarı gerekir Not Aralığı: - | Harf Notu: Na | Katsayı: -"
)
LISANSUSTU_TABLE = (
    "MADDE 31 – (1) Yarıyıl sonu sınavı notunun başarı notuna etkisi %60’tır.\n(2) Öğrencilerin derslerdeki başarı "
    "durumu aşağıdaki tabloya göre hesaplanacak harf notları ile tanımlanır:\nHARF NOTU NOT DEĞERİ PUAN ARALIĞI\n"
    "AA 4,00 90 – 100 BA 3,50 85 – 89 BB 3,00 80 – 84 CB 2,50 75 – 79 CC 2,00 70 – 74 FF 0,00 00 – 69"
)
TIP_TABLE = (
    "(2) Başarılı sayılmak için en az 50 (DD) puan almış olmak gerekir. Dönem veya staj başarı notu 60 (CC) ve "
    "üstüdür.\n(4) Ham başarı notları aşağıdaki tabloda yer alan karşılıklarına göre harf notuna dönüştürülür: Not "
    "Aralığı Katsayısı Harf Notu 90-100 4,00 AA 80-89 3,50 BA 70-79 3,00 BB 65-69 2,50 CB 60-64 2,00 CC 55-59 1,50 "
    "DC 50-54 1,00 DD 40-49 0,50 FD 00-39 0 FF"
)


def _letters(rows):
    return [(r.letter, r.coefficient, r.min_score, r.max_score) for r in rows]


def test_onlisans_lisans_tablosu():
    rows = _letters(parse_grade_table(ONLISANS_TABLE))
    assert [r[0] for r in rows] == ["AA", "BA", "BB", "CB", "CC", "DC", "DD", "FD", "FF"]
    assert rows[0] == ("AA", 4.0, 90, 100) and rows[6] == ("DD", 1.0, 50, 59) and rows[-1] == ("FF", 0.0, 30, 39)


def test_lisansustu_tablosu_farkli_sirada():
    rows = _letters(parse_grade_table(LISANSUSTU_TABLE))
    assert [r[0] for r in rows] == ["AA", "BA", "BB", "CB", "CC", "FF"]  # DC/DD/FD yok
    assert rows[-1] == ("FF", 0.0, 0, 69)


def test_tip_tablosu_metindeki_harfler_yaniltmaz():
    rows = _letters(parse_grade_table(TIP_TABLE))  # "(DD)", "(CC)" tablodan önce geçiyor
    assert len(rows) == 9 and rows[1] == ("BA", 3.5, 80, 89) and rows[-1] == ("FF", 0.0, 0, 39)


def test_tablo_yoksa_bos():
    assert parse_grade_table("Öğrenciler derslere devam etmek zorundadır. Harf notu AA en yüksek nottur.") == []


@pytest.mark.parametrize("text, expected", [
    ("teorik derslere en az %70, uygulama ve laboratuvarlara en az %80 oranında devam etmek zorundadır", (70, 80)),
    ("Devam zorunluluğu; teorik dersler için %70, uygulamalı dersler için %80’dir.", (70, 80)),
    ("ders kurulundaki toplam teorik derslere %70 devam sağlamadığı belirlenen öğrenci ... herhangi bir anabilim/bilim "
     "dalı pratiğinde %80 devam sağlamayan öğrenci", (70, 80)),
    ("Hazırlık Programına kayıtlı öğrenciler her bir modülde derslerin %80’inine devam etmek zorundadır.", (80, 80)),
    ("Bu madde devamla ilgili değildir.", (None, None)),
])
def test_devam_sarti(text, expected):
    assert parse_attendance(text) == expected


def test_onur_ve_mezuniyet_esikleri():
    honors = parse_honors(
        "bir akademik yılsonunda GNO’su 3,50-4,00 arasında olan ve NA, FF notu olmayan ve disiplin cezası almayan "
        "öğrenciler yüksek onur öğrencisi, bir akademik yılsonunda GNO’su 3,00-3,49 arasında olan, NA, FF notu "
        "olmayan ve disiplin cezası almayan öğrenciler onur öğrencisi sayılırlar ve bunlara onur veya yüksek onur "
        "belgesi verilir.")
    assert honors == {"high_honor": (3.5, 4.0), "honor": (3.0, 3.49)}
    assert parse_min_graduation_gpa("lisansta 240 AKTS’yi tamamlayan, GNO’su en az 2,00 olan öğrencilere") == 2.0
    assert parse_semester_weeks("Eğitim ve öğretim yarıyıl esasına göre yapılır. Her akademik yarıyıl 70 iş günü olup") == 14


def _seed_regulation(doc_id: int, title: str, articles: list[tuple[str, str, str]]):
    with session_scope() as db:
        db.add(Document(id=doc_id, url=f"https://mevzuat.gov.tr/{doc_id}", title=title, source_type="yonetmelik",
                        tier=1, discovery_group="mevzuat", status="aktif"))
        db.flush()
        for pos, (no, heading, text) in enumerate(articles):
            meta = {"belge_adi": title, "belge_turu": "yonetmelik", "madde_no": no, "madde_basligi": heading,
                    "document_id": doc_id, "url": f"https://mevzuat.gov.tr/{doc_id}"}
            db.add(Chunk(id=f"{doc_id}:{pos}:x", document_id=doc_id, position=pos, text=text, meta=meta))


@pytest.fixture()
def client(container, test_settings):
    app = create_app(test_settings, container, run_startup_tasks=False, enable_scheduler=False)
    with TestClient(app) as c:
        yield c


def test_kurallar_uc_noktasi_yonetmelikten_okur(client):
    _seed_regulation(950, "İstanbul Arel Üniversitesi Önlisans ve Lisans Eğitim-Öğretim ve Sınav Yönetmeliği", [
        ("19", "Eğitim öğretim yılı", "MADDE 19 – (1) Her akademik yarıyıl 70 iş günü olup resmî tatiller dahil edilmez."),
        ("25", "Devam ve devamsızlık", "MADDE 25 – (1) Öğrenciler teorik derslere en az %70, uygulamalara en az %80 "
                                       "oranında devam etmek zorundadır."),
        ("28", "Başarı notu", ONLISANS_TABLE),
        ("28", "Başarı notu", "a) NA (Devamsız): “NA” notu ortalama hesaplarında not ortalamasına dahil edilen dersler "
                              "için “FF”, dahil edilmeyen dersler için “U” notu gibi işlem görür."),
        ("46", "Mezuniyet, diploma ve diploma eki", "GNO’su en az 2,00 olan öğrencilere diploma verilir."),
    ])
    body = client.get("/api/tools/rules").json()  # program verilmezse ön lisans/lisans
    assert body["program"] == "onlisans_lisans" and body["regulation"]["document_id"] == 950
    assert body["grades"]["extracted"] and body["grades"]["na_as_ff"] and len(body["grades"]["rows"]) == 9
    assert body["grades"]["source"]["article_no"] == "28" and "Madde 28" in body["grades"]["source"]["citation"]
    assert body["attendance"] == {**body["attendance"], "theory_min_pct": 70, "practice_min_pct": 80, "extracted": True}
    assert body["semester_weeks"]["weeks"] == 14 and body["semester_weeks"]["extracted"]
    assert body["graduation"]["min_gpa"] == 2.0 and body["honors"] is None


def test_yonetmelik_yoksa_varsayilanlar_isaretlenir(client):
    body = client.get("/api/tools/rules", params={"program": "lisansustu"}).json()
    assert body["regulation"] is None and body["grades"]["extracted"] is False and body["grades"]["source"] is None
    assert body["attendance"]["extracted"] is False and body["attendance"]["theory_min_pct"] == 70
    hazirlik = client.get("/api/tools/rules", params={"program": "hazirlik"}).json()
    assert hazirlik["grades"] is None  # hazırlıkta harf notu ortalaması yok
    assert client.get("/api/tools/rules", params={"program": "bilinmeyen"}).status_code == 422
