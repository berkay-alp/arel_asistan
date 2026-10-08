"""Cevap biçimi talimatları, konu değişimi, program kapsamı ve dil algılama testleri."""

from __future__ import annotations

import asyncio

import pytest

from app.indexing.types import SearchHit
from app.llm.base import ChatMessage
from app.llm.prompts import build_answer_messages
from app.retrieval.hybrid_search import program_adjustment, scope_adjustment
from app.retrieval.intent import analyze_request, detect_language, parse_style
from app.retrieval.query_rewriter import QueryRewriter
from app.utils.text import ascii_fold
from tests.helpers import FakeLLM


@pytest.mark.parametrize("message, style, bare", [
    ("kısa cevap ver", "kisa", True), ("Kısaca anlatır mısın", "kisa", True), ("daha kısa", "kisa", True),
    ("kısaltır mısın", "kisa", True), ("özetler misin", "kisa", True), ("tek cümleyle cevap ver", "kisa", True),
    ("Devamsızlık sınırı nedir? kısaca anlat", "kisa", False), ("Erasmus hakkında kısa bilgi verir misin", "kisa", False),
    ("detaylı anlat", "detayli", True), ("daha ayrıntılı açıklar mısın", "detayli", True), ("madde madde yaz", "madde", True),
])
def test_bicim_talimati_algilanir(message, style, bare):
    found, cleaned, is_bare, _ = parse_style(message)
    assert found == style and is_bare == bare
    if not bare:
        assert "kısa" not in cleaned.lower() and cleaned


@pytest.mark.parametrize("message", [
    "Kısa sınav notu ortalamaya etki eder mi?", "Kayıt süresi uzatma talebi nasıl yapılır?", "Kısa yazılı sınavlar var mı?",
    "Madde 25 ne diyor?", "Detaylı ders programı nerede?", "kısa süreli kayıt dondurma mümkün mü",
])
def test_icerikteki_sifatlar_talimat_sayilmaz(message):
    assert parse_style(message)[0] is None


def test_yalniz_talimat_onceki_soruyu_yeniden_cevaplatir():
    history = [ChatMessage("user", "Devamsızlık sınırı nedir?"), ChatMessage("assistant", "Uzun bir cevap...")]
    request = analyze_request("daha kısa anlatır mısın", history)
    assert request.question == "Devamsızlık sınırı nedir?" and request.style == "kisa" and request.reuses_previous
    assert request.history == []  # önceki sorunun kendi geçmişi


def test_kalici_talimat_sonraki_sorulara_uygulanir():
    history = [ChatMessage("user", "bundan sonra kısa cevap ver"), ChatMessage("assistant", "Tamam.")]
    assert analyze_request("Yaz okulunda kaç ders alabilirim?", history).style == "kisa"
    once = [ChatMessage("user", "Erasmus hakkında kısa bilgi verir misin"), ChatMessage("assistant", "...")]
    assert analyze_request("Yatay geçiş nasıl yapılır?", once).style is None  # tek seferlik talimat taşınmaz


@pytest.mark.parametrize("text, language", [
    ("How many absences are allowed?", "en"), ("Who can take the makeup exam?", "en"),
    ("Erasmus application deadline", "en"), ("Bütünleme ne zaman", "tr"), ("devamsizlik siniri nedir", "tr"),
])
def test_dil_algilama(text, language):
    assert detect_language(text) == language


def test_bagimsiz_yeni_soru_onceki_konuya_baglanmaz():
    # LLM her şeyi önceki konuya bağlayan kötü bir yeniden yazım yapsa bile kapı bağımsız soruda onu çağırmaz
    rewriter = QueryRewriter(FakeLLM(condensed="Devamsızlık sınırı yaz okulunda kaç ders"))
    history = [ChatMessage("user", "Devamsızlık sınırı nedir?"), ChatMessage("assistant", "%70 ...")]
    independent = asyncio.run(rewriter.rewrite("Yaz okulunda kaç ders alabilirim?", history))
    assert independent.standalone == "Yaz okulunda kaç ders alabilirim?" and not independent.is_followup
    followup = asyncio.run(rewriter.rewrite("Peki yaz okulunda?", history))
    assert followup.method == "llm_condense" and followup.is_followup


def test_ingilizce_soru_turkce_aranir():
    result = asyncio.run(QueryRewriter(FakeLLM()).rewrite("Who can take the makeup exam?", [], language="en"))
    assert result.method == "llm_translate" and result.standalone == "Bütünleme sınavına kimler girebilir?"


def _hit(title: str) -> SearchHit:
    return SearchHit(chunk_id="x", text="metin", meta={"belge_adi": title, "belge_turu": "yonetmelik"})


def test_program_kapsami():
    lisansustu = _hit("İstanbul Arel Üniversitesi Lisansüstü Eğitim-Öğretim ve Sınav Yönetmeliği")
    query = ascii_fold("Bütünleme sınavına kimler girebilir?")
    base = scope_adjustment(lisansustu, query)
    assert base < 0  # soruda lisansüstü geçmiyor
    assert program_adjustment(lisansustu, "onlisans_lisans", base) < 0  # ön lisans/lisans seçilince daha sert
    assert program_adjustment(lisansustu, "lisansustu", 0.0) > 0  # kendi programının belgesi öne çıkar


def test_cevap_istemine_ozel_talimatlar_eklenir():
    hits = [_hit("İstanbul Arel Üniversitesi Önlisans ve Lisans Eğitim-Öğretim ve Sınav Yönetmeliği")]
    prompt = build_answer_messages("Who can take the makeup exam?", "Bütünleme sınavına kimler girebilir?", hits,
                                   style="kisa", language="en", program="onlisans_lisans")[-1].content
    assert "KISA CEVAP" in prompt and "ANSWER IN ENGLISH" in prompt and "ön lisans / lisans" in prompt
    assert "Bütünleme sınavına kimler girebilir?" in prompt  # Türkçe karşılığı da verilir
