"""URL normalizasyonu ve tekilleştirme testleri."""

from __future__ import annotations

import pytest

from app.utils.urls import dedupe_urls, is_pdf_url, normalize_url

CANONICAL = "https://arel.edu.tr/akademik-takvim/"


@pytest.mark.parametrize("variant", [
    "https://arel.edu.tr/akademik-takvim/",
    "https://arel.edu.tr/akademik-takvim",
    "http://arel.edu.tr/akademik-takvim/",
    "https://www.arel.edu.tr/akademik-takvim",
    "http://www.arel.edu.tr/akademik-takvim/#ust",
    "HTTPS://ARel.EDU.tr/akademik-takvim/?utm_source=x&utm_medium=y",
    "https://arel.edu.tr:443/akademik-takvim//",
    "https://arel.edu.tr/./akademik-takvim/",
])
def test_ayni_sayfanin_farkli_yazimlari_tek_bicime_iner(variant):
    assert normalize_url(variant) == CANONICAL


def test_dosya_yollarina_slash_eklenmez_ve_kodlama_tek_tiptir():
    a = normalize_url("https://www.arel.edu.tr/wp-content/uploads/2024/02/Eğitim-Öğretim.pdf")
    b = normalize_url("https://arel.edu.tr/wp-content/uploads/2024/02/E%C4%9Fitim-%C3%96%C4%9Fretim.pdf")
    assert a == b
    assert a.endswith(".pdf") and is_pdf_url(a)


def test_mevzuat_adresinin_yolu_korunur_sorgu_siralanir():
    url = normalize_url("https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=39715&MevzuatTur=8&MevzuatTertip=5")
    assert url == "https://mevzuat.gov.tr/mevzuat?MevzuatNo=39715&MevzuatTertip=5&MevzuatTur=8"
    # mevzuat.gov.tr WordPress değildir: yola "/" eklenmez
    assert "/mevzuat?" in url


def test_goreli_baglanti_cozulur():
    assert normalize_url("../yaz-okulu", base="https://arel.edu.tr/ogrenci-isleri-ofisi/sss/") == \
        "https://arel.edu.tr/ogrenci-isleri-ofisi/yaz-okulu/"


def test_tekillestirme_sirayi_korur():
    urls = [
        "https://arel.edu.tr/a/", "http://www.arel.edu.tr/a", "https://arel.edu.tr/b", "https://arel.edu.tr/a/#x",
    ]
    assert dedupe_urls(urls) == ["https://arel.edu.tr/a/", "https://arel.edu.tr/b/"]
