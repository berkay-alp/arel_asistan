"""Mevzuata duyarlı parçalayıcı testleri."""

from __future__ import annotations

from app.processing.legal_chunker import ChunkerInput, LegalChunker
from app.processing.pdf_extract import extract_pdf
from tests.helpers import cift_anadal_pdf, sample_regulation_text

TITLE = "İstanbul Arel Üniversitesi Örnek Eğitim-Öğretim ve Sınav Yönetmeliği"


def _chunks(strategy: str = "legal", article_max_tokens: int = 480, text: str | None = None):
    chunker = LegalChunker(article_max_tokens=article_max_tokens, strategy=strategy)
    return chunker.chunk(ChunkerInput(title=TITLE, source_type="yonetmelik", url="https://ornek/yonetmelik",
                                      tier=1, pages=[(None, text or sample_regulation_text())]))


def _articles(chunks):
    return [c for c in chunks if c.meta["madde_no"]]


def test_maddeler_sirasiyla_bulunur():
    chunks = _chunks()
    numbers = []
    for chunk in _articles(chunks):
        if chunk.meta["madde_no"] not in numbers:
            numbers.append(chunk.meta["madde_no"])
    # "MADDE 1 –", "MADDE 2-", "Madde 3:" ve iki satıra bölünmüş "MADDE / 4 –" biçimlerinin hepsi yakalanır.
    assert numbers == [str(i) for i in range(1, 10)]


def test_her_chunk_tek_madde_icerir_ve_atiflar_madde_sayilmaz():
    chunks = _articles(_chunks())
    for chunk in chunks:
        body = chunk.text.split("\n\n", 1)[1]
        # Gövdede başka bir maddenin başlangıcı olmamalı
        starts = [line for line in body.split("\n") if line.startswith(("MADDE", "Madde "))]
        assert len(starts) <= 1, chunk.text
    madde5 = next(c for c in chunks if c.meta["madde_no"] == "5")
    # "Madde 4 kapsamında ..." satırı metin içi atıftır; Madde 5'in içinde kalmalıdır.
    assert "Madde 4 kapsamında devamsız" in madde5.text


def test_madde_basliklari_ve_bolumler_yakalanir():
    by_no = {c.meta["madde_no"]: c for c in _articles(_chunks())}
    assert by_no["1"].meta["madde_basligi"] == "Amaç"
    assert by_no["3"].meta["madde_basligi"] == "Tanımlar"
    assert by_no["4"].meta["madde_basligi"] == "Devam zorunluluğu"
    assert by_no["5"].meta["madde_basligi"] == "Bütünleme sınavı"
    # İki satıra bölünmüş başlık birleştirilir.
    assert by_no["7"].meta["madde_basligi"] == "Kayıt dondurma ve izinli sayılma"
    assert by_no["1"].meta["bolum"] == "BİRİNCİ BÖLÜM – Genel Hükümler"
    assert by_no["4"].meta["bolum"] == "İKİNCİ BÖLÜM – Eğitim ve Öğretim"
    assert by_no["9"].meta["bolum"] == "ÜÇÜNCÜ BÖLÜM – Son Hükümler"


def test_chunk_basina_belge_bolum_ve_madde_basligi_eklenir():
    madde4 = next(c for c in _articles(_chunks()) if c.meta["madde_no"] == "4")
    header = madde4.text.split("\n\n", 1)[0]
    assert header.splitlines() == [TITLE, "İKİNCİ BÖLÜM – Eğitim ve Öğretim", "Madde 4 – Devam zorunluluğu"]
    assert "%70" in madde4.text and "%80" in madde4.text


def test_uzun_madde_fikra_sinirlarindan_bolunur():
    chunks = _articles(_chunks(article_max_tokens=120))
    parts = [c for c in chunks if c.meta["madde_no"] == "7"]
    assert len(parts) >= 2
    for i, part in enumerate(parts, start=1):
        header = part.text.split("\n\n", 1)[0]
        # Her parçaya madde numarası ve başlığı tekrar eklenir.
        assert "Madde 7 – Kayıt dondurma ve izinli sayılma" in header
        assert part.meta["parca"] == f"{i}/{len(parts)}"
        body = part.text.split("\n\n", 1)[1]
        assert body.lstrip().startswith(("MADDE 7", "(")), body[:40]  # fıkra sınırında başlar


def test_ek_bolumu_ayri_chunk_olur_ve_metadata_tamdir():
    chunks = _chunks()
    annex = [c for c in chunks if c.meta["chunk_type"] == "ek"]
    assert annex and "Başvuru Formu" in annex[0].text
    required = {"belge_adi", "belge_turu", "url", "madde_no", "madde_basligi", "bolum", "sayfa_no",
                "yayin_tarihi", "son_guncelleme", "katman"}
    for chunk in chunks:
        assert required <= set(chunk.meta)
        assert chunk.meta["belge_turu"] == "yonetmelik" and chunk.meta["katman"] == 1
    # "Yürütme" maddesi ekleri içermemeli
    madde9 = next(c for c in chunks if c.meta["madde_no"] == "9")
    assert "Öğrenci No" not in madde9.text


def test_sabit_boyutlu_strateji_madde_bilmez():
    chunks = _chunks(strategy="fixed")
    assert chunks and all(c.meta["madde_no"] is None for c in chunks)


def test_madde_yapisi_olmayan_metin_ozyinelemeli_bolunur():
    text = "\n\n".join(f"Paragraf {i}: " + "öğrenci kulüpleri ve etkinlikler hakkında bilgi " * 20 for i in range(12))
    chunker = LegalChunker(chunk_size=200, chunk_overlap=30)
    chunks = chunker.chunk(ChunkerInput(title="Öğrenci Dekanlığı", source_type="sayfa", url="u", tier=2,
                                        pages=[(None, text)]))
    assert len(chunks) > 3
    assert all(c.meta["chunk_type"] == "metin" for c in chunks)
    assert all(c.text.startswith("Öğrenci Dekanlığı") for c in chunks)
    assert all(c.token_count <= 200 + 20 for c in chunks)


def test_pdf_cikarma_ve_parcalama_birlikte_calisir():
    pdf = extract_pdf(cift_anadal_pdf(), ocr_enabled=False)
    assert pdf.page_count == 1 and "çift anadal" in pdf.text.lower()
    chunker = LegalChunker()
    chunks = chunker.chunk(ChunkerInput(title="Örnek Çift Anadal Yönergesi", source_type="yonerge", url="u",
                                        tier=1, pages=pdf.pages))
    by_no = {c.meta["madde_no"]: c for c in chunks if c.meta["madde_no"]}
    assert set(by_no) == {"1", "2", "3"}
    assert by_no["2"].meta["madde_basligi"] == "Başvuru koşulları"
    assert by_no["2"].meta["sayfa_no"] == 1
    assert "3,00" in by_no["2"].text
