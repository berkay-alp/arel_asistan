"""Günlük sohbet algılama: selamlaşma/teşekkür/kimlik ve konu dışı istekler; gerçek sorular hatta gider."""

from __future__ import annotations

import pytest

from app.retrieval.smalltalk import detect_smalltalk


@pytest.mark.parametrize("message, intent", [
    ("Merhaba", "selam"), ("selam!", "selam"), ("Günaydın", "selam"),
    ("merhaba nasılsın?", "nasilsin"), ("naber", "nasilsin"),
    ("teşekkürler", "tesekkur"), ("çok teşekkür ederim 🙏", "tesekkur"), ("sağol hocam", "tesekkur"),
    ("görüşürüz", "veda"), ("sen kimsin?", "kimlik"), ("neler sorabilirim", "kimlik"), ("yardım", "kimlik"),
    ("tamam anladım", "onay"), ("peki", "onay"),
    ("Bugün hava nasıl?", "konu_disi"), ("dolar kaç tl", "konu_disi"),
    ("galatasaray maçı kim kazandı", "konu_disi"), ("bana yemek tarifi ver", "konu_disi"),
])
def test_sohbet_mesajlari_algilanir(message, intent):
    result = detect_smalltalk(message)
    assert result is not None and result.intent == intent and result.answer


@pytest.mark.parametrize("message", [
    "Merhaba, devamsızlık sınırı nedir?", "teşekkürler, peki yaz okulunda?", "Peki mazeretim olursa?",
    "büt ne zaman", "Yemekhane saatleri nedir?", "kampüste hava durumu nedeniyle sınav ertelenir mi",
    "Bütünleme sınavına kimler girebilir?", "çift anadal", "burs için yardım",
])
def test_gercek_sorular_sohbet_sayilmaz(message):
    assert detect_smalltalk(message) is None


def test_gunaydin_selamina_uygun_karsilik():
    assert detect_smalltalk("günaydın").answer.startswith("Günaydın!")
