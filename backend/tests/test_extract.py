"""HTML/PDF çıkarma, temizleme ve kişisel veri filtresi testleri."""

from __future__ import annotations

from app.crawler.discovery import DiscoveredDoc, attachment_docs, is_allowed_url
from app.processing.cleaner import is_article_start, prepare_pdf_pages, reflow
from app.processing.html_extract import extract_legal_html, extract_wordpress_page
from app.processing.privacy import is_pii_attachment, looks_like_personal_data
from app.utils.text import clean_text, tokenize_tr, tr_lower
from tests.helpers import FIXTURES, mevzuat_iframe_html


def _wp():
    html = (FIXTURES / "wp_sayfa.html").read_text(encoding="utf-8")
    return extract_wordpress_page(html, "https://arel.edu.tr/2026-2027-akademik-takvim-lisans-onlisans/")


def test_wordpress_sayfasindan_menu_ve_yan_blok_atilir():
    ex = _wp()
    assert ex.title == "2026-2027 Akademik Takvim"
    for leak in ("HIZLI ERİŞİM", "AKADEMİK PORTAL", "Arel Duyurular", "Reverse Mentoring", "Eğitim-Öğretim Bilgi Sistemi"):
        assert leak not in ex.text
    # Yıl listesi gibi bağlantı yoğun gezinme blokları atılır
    assert "2023-2024" not in ex.text
    assert ex.published_at is not None and ex.modified_at is not None


def test_tablo_satirlari_baslikla_okunabilir_metne_doner():
    text = _wp().text
    assert "Akademik Faaliyet: Güz dönemi ders kayıtları | Başlangıç Tarihi: 21 Eylül 2026 Pazartesi" in text
    assert "Bitiş Tarihi: 31 Ocak 2027 Pazar" in text


def test_ek_baglantilari_ve_kisisel_veri_filtresi():
    ex = _wp()
    parent = DiscoveredDoc(url="https://arel.edu.tr/x/", title="Akademik Takvim", source_type="akademik_takvim",
                           tier=2, group="takvim", follow_attachments=True)
    children, skipped = attachment_docs(parent, ex.links, limit=10)
    urls = [c.url for c in children]
    assert any(u.endswith("Akademik-Takvim-2026-2027.pdf") for u in urls)
    assert not any("Sonuclari" in u for u in urls)  # "sonuç listesi" eki indirilmez
    assert skipped == 1


def test_kisisel_veri_tespiti():
    assert is_pii_attachment("tıklayınız", "https://arel.edu.tr/wp-content/uploads/2026/10/Sinav-Sonuclari.pdf")
    assert is_pii_attachment("Ek", "https://arel.edu.tr/a.pdf", parent_title="Erasmus Sözlü Sınav Sınıf Listeleri")
    assert not is_pii_attachment("Hazırlık Sınıfı Bilgilendirme", "https://arel.edu.tr/hazirlik-bilgi.pdf")
    listing = "\n".join(f"{i}. Ahmet YILMAZ 2304050{i:03d}" for i in range(12))
    assert looks_like_personal_data("Öğrenci No | Ad Soyad\n" + listing)
    assert not looks_like_personal_data("Bütünleme sınavları 25 Ocak 2027 tarihinde başlar.")


def test_mevzuat_html_yerlesim_tablosu_paragraflari_korunur():
    ex = extract_legal_html(mevzuat_iframe_html(), "https://mevzuat.gov.tr/x")
    lines = ex.text.split("\n")
    assert "Devam zorunluluğu" in lines
    assert any(line.startswith("MADDE 5 – (1) Final sınavına") for line in lines)
    assert ex.title.startswith("İSTANBUL AREL ÜNİVERSİTESİ")


def test_turkce_karakterler_ve_nfc_korunur():
    decomposed = "Öğrenci İşleri"  # birleşik olmayan (NFD) yazım
    assert clean_text(decomposed) == "Öğrenci İşleri"
    assert tr_lower("İSTANBUL IŞIK") == "istanbul ışık"
    # ASCII katlama sayesinde Türkçe karakter kullanmadan yazılan sorgu da eşleşir
    assert tokenize_tr("devamsizlik siniri") == tokenize_tr("devamsızlık sınırı")


def test_pdf_satir_temizligi_ve_yeniden_akitma():
    pages = [
        "ÜST BİLGİ YÖNERGE\nMADDE\n1 – (1) Bu yönergenin\namacı esasları\nbelirlemektir.\n1",
        "ÜST BİLGİ YÖNERGE\n(2) İkinci fıkra metni.\n2",
        "ÜST BİLGİ YÖNERGE\nMADDE 2 – (1) Kapsam.\n3",
    ]
    cleaned = prepare_pdf_pages(pages)
    assert all("ÜST BİLGİ" not in p for p in cleaned)  # tekrar eden üst bilgi atıldı
    assert cleaned[0].startswith("MADDE 1 – (1)")  # bölünmüş "MADDE" satırı birleşti
    assert not cleaned[0].rstrip().endswith("1")  # sayfa numarası atıldı
    assert reflow(cleaned[0]) == "MADDE 1 – (1) Bu yönergenin amacı esasları belirlemektir."
    assert is_article_start("MADDE-15 Bilgi Teknolojileri") and not is_article_start("Madde 4 kapsamında")


def test_kapsam_disi_adresler_taranmaz():
    assert not is_allowed_url("https://obs.arel.edu.tr/oibs/")
    assert not is_allowed_url("https://arel.edu.tr/en/academic-calendar/")
    assert not is_allowed_url("https://arel.edu.tr/haberler/odul/")
    assert not is_allowed_url("https://arel.edu.tr/wp-content/uploads/2026/01/afis.jpg")
    assert not is_allowed_url("https://www.instagram.com/arel")
    assert is_allowed_url("https://arel.edu.tr/ogrenci-isleri-ofisi/")
    assert is_allowed_url("https://dilmer.arel.edu.tr/wp-content/uploads/2026/10/kilavuz.pdf")
