"""Hibrit arama (vektör + BM25 + RRF), sorgu yeniden yazma ve kaynak önceliği testleri."""

from __future__ import annotations

import asyncio

from app.indexing.bm25_store import BM25Store
from app.indexing.embedder import HashingEmbedder
from app.indexing.types import SearchHit
from app.indexing.vector_store import VectorStore
from app.llm.base import ChatMessage
from app.processing.legal_chunker import ChunkerInput, LegalChunker
from app.retrieval.hybrid_search import HybridSearcher, apply_source_priority, is_date_question, rrf_fuse
from app.retrieval.query_rewriter import QueryRewriter, expand_abbreviations, replace_abbreviations
from tests.helpers import FakeLLM, sample_regulation_text

NOISE = [
    ("Kütüphane Yönergesi", "Kütüphane hafta içi 08.30-22.00 saatleri arasında açıktır. Ödünç kitap süresi 15 gündür."),
    ("Konukevi Yönergesi", "Konukevi odaları misafir öğretim üyelerine tahsis edilir; ücretler Mütevelli Heyetince belirlenir."),
    ("Kafe ve Restoranlar", "Yerleşkelerde öğle yemeği 11.30-14.30 arasında servis edilir. Menü haftalık olarak yayınlanır."),
    ("Ulaşım Hizmetleri", "Tepekent yerleşkesine Sefaköy ve Avcılar'dan ring servisleri bulunmaktadır."),
]


def build_searcher(tmp_path) -> tuple[HybridSearcher, list]:
    embedder = HashingEmbedder()
    store = VectorStore(tmp_path / "chroma", "test_hybrid")
    bm25 = BM25Store()
    chunker = LegalChunker()
    chunks = chunker.chunk(ChunkerInput(title="Örnek Eğitim-Öğretim ve Sınav Yönetmeliği", source_type="yonetmelik",
                                        url="https://ornek/yonetmelik", tier=1, pages=[(None, sample_regulation_text())]))
    items = [(f"reg-{i}", c.text, {**c.meta, "document_id": 1}) for i, c in enumerate(chunks)]
    for j, (title, text) in enumerate(NOISE):
        items.append((f"noise-{j}", f"{title}\n\n{text}", {"belge_adi": title, "belge_turu": "sayfa", "document_id": 100 + j}))
    ids, texts, metas = zip(*items)
    store.upsert(list(ids), embedder.embed_documents(list(texts)), list(texts), list(metas))
    bm25.add(items)
    return HybridSearcher(embedder, store, bm25), items


def test_bilinen_soru_icin_dogru_madde_ilk_5_te(tmp_path):
    searcher, _ = build_searcher(tmp_path)
    for question, expected in [
        ("Devamsızlık sınırı nedir? Derslere yüzde kaç devam zorunlu?", "4"),
        ("Bütünleme sınavına kimler girebilir?", "5"),
        ("Yaz öğretiminde en fazla kaç ders alınabilir?", "6"),
        ("kayit dondurma suresi ne kadar", "7"),  # Türkçe karaktersiz yazım
    ]:
        hits = searcher.search(question, vector_k=10, bm25_k=10)
        top5 = [h.meta.get("madde_no") for h in hits[:5]]
        assert expected in top5, (question, top5)


def test_hibrit_arama_iki_listeyi_birlestirir(tmp_path):
    searcher, _ = build_searcher(tmp_path)
    hits = searcher.search("bütünleme sınavı DC notu", vector_k=10, bm25_k=10)
    best = hits[0]
    assert best.meta.get("madde_no") == "5"
    assert best.rrf_score is not None and best.vector_rank is not None and best.bm25_rank is not None


def test_rrf_birlesimi_iki_listede_ust_siradakini_one_alir():
    a = [SearchHit("x", "x"), SearchHit("y", "y"), SearchHit("z", "z")]
    b = [SearchHit("y", "y"), SearchHit("w", "w"), SearchHit("x", "x")]
    fused = rrf_fuse([a, b], k=60)
    assert [h.chunk_id for h in fused][:2] == ["y", "x"]
    assert abs(fused[0].rrf_score - (1 / 62 + 1 / 61)) < 1e-9


def test_kisaltmalar_acilir():
    assert replace_abbreviations("bütte kimler girer") == "bütünleme kimler girer"
    assert "genel ağırlıklı not ortalaması" in expand_abbreviations("GANO kaç olmalı")
    assert "(GANO)" in expand_abbreviations("GANO kaç olmalı")
    assert "çift anadal programı" in replace_abbreviations("ÇAP başvurusu")
    # Sıradan kelimeler bozulmaz
    assert replace_abbreviations("Sınav hakkım yok mu bütün dersler için?") == "Sınav hakkım yok mu bütün dersler için?"


def test_takip_sorusu_bagimsiz_soruya_donusturulur():
    llm = FakeLLM(condensed="Yaz öğretiminde devam zorunluluğu nedir?")
    rewriter = QueryRewriter(llm, enabled=True)
    history = [ChatMessage("user", "Devamsızlık sınırı nedir?"), ChatMessage("assistant", "Teorik derslerde %70...")]
    result = asyncio.run(rewriter.rewrite("Peki yaz okulunda?", history))
    assert result.method == "llm_condense"
    assert result.standalone == "Yaz öğretiminde devam zorunluluğu nedir?"
    # LLM yoksa kural tabanlı yedek: önceki soru ile birleştirilir
    fallback = asyncio.run(QueryRewriter(None).rewrite("Peki yaz okulunda?", history))
    assert fallback.method == "heuristic_followup" and "Devamsızlık" in fallback.standalone


def test_tarih_sorulari_takvim_ve_yeni_duyurulari_one_cikarir():
    assert is_date_question("Ders kayıtları ne zaman başlıyor?")
    assert not is_date_question("Devamsızlık sınırı nedir?")
    regulation = SearchHit("r", "r", {"belge_turu": "yonetmelik", "belge_adi": "Yönetmelik"}, score=0.50)
    calendar = SearchHit("c", "c", {"belge_turu": "akademik_takvim", "belge_adi": "2026-2027 Akademik Takvimi"}, score=0.45)
    ranked = apply_source_priority([regulation, calendar], "Ders kayıtları ne zaman?")
    assert ranked[0].chunk_id == "c"
    # Tarih sorusu değilse mevzuat önceliklidir
    regulation.score, calendar.score = 0.50, 0.50
    ranked = apply_source_priority([calendar, regulation], "Kayıt yenileme koşulları nelerdir?")
    assert ranked[0].chunk_id == "r"
