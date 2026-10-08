"""Türkçe metin yardımcıları: Unicode normalizasyonu, büyük/küçük harf, BM25 tokenizasyonu.

Türkçede `I/ı` ve `İ/i` harfleri Python'un varsayılan `lower()` davranışıyla bozulur
(`"İ".lower()` -> `"i̇"`), bu yüzden dönüşümler özel olarak yapılır.

BM25 için kullanılan tokenizasyon:
  1. Türkçe kurallarına göre küçük harfe çevirme,
  2. Türkçe karakterlerin ASCII karşılıklarına katlanması (ı->i, ş->s ...): öğrenciler
     sık sık Türkçe karakter kullanmadan yazar ("devamsizlik siniri"),
  3. durak kelimelerin atılması,
  4. "ilk 5 karakter" kökleme (F5 stemming). Eklemeli bir dil olan Türkçede
     "devamsızlığı", "devamsızlık" gibi çekimli biçimleri aynı köke indirger; Türkçe
     bilgi erişimi literatüründe basit ama etkili bir yöntem olarak bilinir.
"""

from __future__ import annotations

import re
import unicodedata

_TR_LOWER_MAP = str.maketrans({"I": "ı", "İ": "i"})
_TR_UPPER_MAP = str.maketrans({"i": "İ", "ı": "I"})
_ASCII_FOLD_MAP = str.maketrans({
    "ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u",
    "â": "a", "î": "i", "û": "u", "Ç": "c", "Ğ": "g", "İ": "i", "Ö": "o", "Ş": "s", "Ü": "u",
})

# Bazı PDF'lerde Windows-1254 yazı tipi eşlemesi bozuk olduğundan Türkçe harfler
# Latin-1 karşılıklarıyla görünür (Ý, þ, ð, Þ, Ð, ý). Yalnızca bariz bozulmalarda kullanılır.
_CP1254_MOJIBAKE = str.maketrans({"Ý": "İ", "ý": "ı", "Þ": "Ş", "þ": "ş", "Ð": "Ğ", "ð": "ğ"})
_LIGATURES = {"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"}

TURKISH_STOPWORDS = {
    "acaba", "ama", "ancak", "aslında", "az", "bazı", "belki", "ben", "beni", "benim", "bile",
    "bir", "birkaç", "birçok", "biri", "birisi", "bu", "buna", "bunda", "bundan", "bunlar",
    "bunu", "bunun", "da", "daha", "de", "değil", "diye", "en", "gibi", "göre", "hem", "hep",
    "hepsi", "her", "hiç", "için", "ile", "ise", "işte", "kadar", "ki", "kim", "kimler", "mi",
    "mı", "mu", "mü", "nasıl", "ne", "neden", "nedir", "nerede", "nereye", "niye", "o", "olan",
    "olarak", "oldu", "olduğu", "olduğunu", "olmak", "olur", "on", "ona", "ondan", "onlar",
    "onu", "onun", "sen", "siz", "şu", "şey", "tüm", "ve", "veya", "ya", "yani", "çok",
    "çünkü", "üzere", "var", "yok", "dir", "dır", "dur", "dür", "tir", "tır", "tur", "tür",
    "midir", "mıdır", "musunuz", "miyim", "mıyım", "lütfen", "acaba", "peki", "hangi",
    "hangisi", "kaç", "zaman", "sonra", "önce", "arasında", "kendi", "ayrıca",
}
_STOPWORDS_FOLDED = {w.translate(_ASCII_FOLD_MAP) for w in TURKISH_STOPWORDS}

_TOKEN_RE = re.compile(r"[0-9a-zçğıöşüâîû]+", re.IGNORECASE)
_CONTROL_RE = re.compile(r"[\u0000-\u0008\u000b\u000e-\u001f\u007f­​-‍﻿]")


def nfc(text: str) -> str:
    """Unicode NFC normalizasyonu (birleşik karakterleri tek kod noktasına indirir)."""
    return unicodedata.normalize("NFC", text or "")


def fix_mojibake(text: str) -> str:
    """Bozuk yazı tipi eşlemesinden kaynaklanan Türkçe karakter hatalarını onarır.

    Yalnızca metinde bu karakterler belirgin sıklıkta görülüyorsa uygulanır; aksi halde
    (ör. gerçekten "Ý" içeren yabancı bir ad) metne dokunulmaz.
    """
    if not text:
        return text
    suspicious = sum(text.count(c) for c in "Ýýþð")
    if suspicious >= 3 and suspicious > len(text) / 2000:
        text = text.translate(_CP1254_MOJIBAKE)
    for lig, repl in _LIGATURES.items():
        text = text.replace(lig, repl)
    return text


def clean_text(text: str) -> str:
    """NFC normalizasyonu, kontrol karakterlerinin silinmesi ve boşluk düzeltmesi."""
    text = nfc(fix_mojibake(text or ""))
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ").replace("\t", " ")
    text = _CONTROL_RE.sub("", text)
    text = re.sub(r"[  -   　]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def collapse_ws(text: str) -> str:
    """Tüm boşlukları tek boşluğa indirir."""
    return " ".join((text or "").split())


def tr_lower(text: str) -> str:
    """Türkçe kurallarına uygun küçük harfe çevirme."""
    return (text or "").translate(_TR_LOWER_MAP).lower()


def tr_upper(text: str) -> str:
    """Türkçe kurallarına uygun büyük harfe çevirme."""
    return (text or "").translate(_TR_UPPER_MAP).upper()


def ascii_fold(text: str) -> str:
    """Türkçe karakterleri ASCII karşılıklarına katlar (küçük harfe de çevirir)."""
    return tr_lower(text).translate(_ASCII_FOLD_MAP)


def stem_f5(token: str) -> str:
    """İlk 5 karakter kökleme (sayılar olduğu gibi bırakılır)."""
    if token.isdigit():
        return token
    return token[:5]


def tokenize_tr(text: str, *, stem: bool = True, remove_stopwords: bool = True) -> list[str]:
    """BM25 için Türkçe tokenizasyon."""
    tokens = []
    for raw in _TOKEN_RE.findall(ascii_fold(text)):
        if remove_stopwords and raw in _STOPWORDS_FOLDED:
            continue
        if len(raw) == 1 and not raw.isdigit():
            continue
        tokens.append(stem_f5(raw) if stem else raw)
    return tokens


def approx_token_count(text: str) -> int:
    """Tokenizer yoksa kaba token tahmini (Türkçe için ~4 karakter/token)."""
    return max(1, len(text or "") // 4)


def truncate(text: str, max_chars: int) -> str:
    """Metni kelime sınırında keser ve sonuna … ekler."""
    text = collapse_ws(text)
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars].rsplit(" ", 1)[0]
    return cut.rstrip(",;:.") + "…"


def slugify(text: str) -> str:
    """Dosya/koleksiyon adı için güvenli kısa ad üretir."""
    folded = ascii_fold(text)
    folded = re.sub(r"[^a-z0-9]+", "_", folded).strip("_")
    return folded or "x"
