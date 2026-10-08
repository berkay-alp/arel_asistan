"""Sorudaki "nasıl cevap verilsin" istekleri ve dil algılama.

* **Uzunluk/biçim talimatları** ("kısa cevap ver", "özetle", "tek cümleyle", "madde madde", "detaylı anlat"):
  talimat arama sorgusundan çıkarılır ve cevap istemine açık bir kural olarak eklenir.
  - Mesaj yalnızca talimattan oluşuyorsa ("daha kısa anlat", "kısaltır mısın") bir önceki soru bu biçimde
    yeniden cevaplanır.
  - Yalnızca talimattan oluşan veya "bundan sonra / artık" içeren talimatlar sohbetin geri kalanında da
    geçerli olur ("bundan sonra kısa cevap ver").
* **Dil**: İngilizce sorulara İngilizce cevap verilir (arama Türkçe çeviriyle yapılır).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.llm.base import ChatMessage
from app.utils.text import ascii_fold

_SUFFIX = r"(?:[ia]?r\s*mi\s*sin(?:iz)?|[ia]?r\s*misin(?:iz)?|irsin(?:iz)?|in(?:iz)?|ir|ar|r|)"
_VERB = r"(?:ver|yaz|anlat|acikla|soyle|ozetle|gec|tut|yap)" + _SUFFIX
_NOUN = r"(?:cevap|yanit|aciklama|bilgi|ozet|anlatim)"
_OPT_VERB = r"(?:\s+" + _VERB + r")?"
_SHORT = r"(?:daha\s+|cok\s+)?kisa(?:\s+ve\s+(?:net|oz|ozlu))?"
_LONG = r"(?:daha\s+)?(?:detayli|detaylica|ayrintili|genisce|uzun\s+uzun|uzunca)"

# (biçim, desen) — desenler ASCII'ye katlanmış küçük harfli metinde aranır. İçerikte geçebilen sıfatlar
# ("kısa sınav", "süre uzatma", "kısa yazılı") yakalanmasın diye talimat fiili veya "cevap/bilgi" gibi bir isim aranır.
STYLE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("kisa", re.compile(
        r"\b(?:daha\s+|cok\s+)?kisaca\b" + _OPT_VERB + r"\b"
        r"|\b" + _SHORT + r"\s+(?:bir\s+)?" + _NOUN + _OPT_VERB + r"\b"
        r"|\b" + _SHORT + r"\s+" + _VERB + r"\b"
        r"|\bdaha\s+kisa\b"
        r"|\bozetle(?:r\s*misin(?:iz)?|yerek|yin|)\b|\bozet\s+(?:olarak\s+|halinde\s+)?" + _VERB + r"\b"
        r"|\b(?:tek|bir|iki)\s+(?:cumle|cumlede|cumleyle|cumlelik|kelime|kelimeyle)(?:\s+(?:bir\s+)?" + _NOUN + r")?"
        + _OPT_VERB + r"\b"
        r"|\bkisalt(?:ir\s*misin(?:iz)?|ir\s*mi\s*sin|in|)\b|\blafi\s+uzatma(?:dan)?\b|\buzatmadan\b"
        r"|\bnet\s+(?:bir\s+)?(?:cevap|yanit)" + _OPT_VERB + r"\b")),
    ("detayli", re.compile(
        r"\b" + _LONG + r"\s+(?:bir\s+)?" + _NOUN + _OPT_VERB + r"\b"
        r"|\b" + _LONG + r"\s+" + _VERB + r"\b"
        r"|\bdaha\s+(?:detayli|ayrintili)\b|\bdaha\s+fazla\s+(?:bilgi|detay|ayrinti)" + _OPT_VERB + r"\b"
        r"|\bdetaylandir\w*")),
    ("madde", re.compile(
        r"\b(?:madde\s+madde|maddeler\s+halinde|liste\s+halinde)" + _OPT_VERB + r"\b"
        r"|\bmaddele(?:r\s*misin(?:iz)?|yerek|yin)\b")),
]
STICKY_RE = re.compile(r"\b(?:bundan\s+sonra|bundan\s+boyle|artik|hep|her\s+zaman|surekli)\b")
# Talimat çıkarıldıktan sonra kalan ve anlam taşımayan sözcükler
FILLER_RE = re.compile(r"\b(?:lutfen|rica|ederim|bana|biraz|daha|bir|cevap|yanit|cevabi|soruyu|sorumu|onu|bunu|sunu|"
                       r"simdi|tekrar|yeniden|da|de|mi|mu|misin|ama|ve|olarak|sekilde|bi|ya|abi|hocam|lutf|"
                       r"bundan|sonra|boyle|artik|hep|her|zaman|surekli|ver|yaz|anlat|acikla|soyle|olsun|"
                       r"cevaplar|cevaplari|cevaplarin|yanitlar)\b")

EN_WORDS = {
    "the", "is", "are", "what", "how", "can", "i", "my", "do", "does", "when", "where", "which", "who", "of", "for",
    "to", "in", "exam", "exams", "course", "courses", "student", "students", "university", "please", "should",
    "will", "would", "get", "need", "many", "much", "there", "about", "and", "or", "if", "a", "an", "with", "on",
    "at", "be", "have", "has", "grade", "grades", "semester", "registration", "attendance", "summer", "school",
    "double", "major", "minor", "transfer", "scholarship", "deadline", "absence", "absences", "limit", "allowed",
    "take", "apply", "application", "requirements", "rules", "fee", "fees", "make", "up", "makeup", "retake",
}
TR_WORDS = {
    "ve", "bir", "ne", "nasil", "mi", "mu", "icin", "kac", "hangi", "nedir", "var", "olan", "bu", "da", "de", "ile",
    "gibi", "ders", "sinav", "ogrenci", "neler", "nelerdir", "midir", "olur", "yapilir", "alabilirim", "girebilir",
    "kimler", "zaman", "basvuru", "yaz", "okulu", "not", "ortalamasi", "sarti", "kayit",
}


@dataclass
class AnswerRequest:
    """Kullanıcı mesajının cevap üretimi için çözümlenmiş hali."""

    question: str  # aranacak/cevaplanacak soru (talimat ayıklanmış; yalnız talimatsa önceki soru)
    history: list[ChatMessage] = field(default_factory=list)  # sorgu yeniden yazımına verilecek geçmiş
    style: str | None = None  # kisa | detayli | madde
    language: str = "tr"  # tr | en
    reuses_previous: bool = False  # "daha kısa anlat" -> önceki soru yeniden cevaplanır


def _find_style(folded: str) -> tuple[str | None, list[tuple[int, int]]]:
    for style, pattern in STYLE_PATTERNS:
        spans = [m.span() for m in pattern.finditer(folded) if m.group(0).strip()]
        if spans:
            return style, spans
    return None, []


def _strip_spans(text: str, spans: list[tuple[int, int]]) -> str:
    out, last = [], 0
    for start, end in spans:
        out.append(text[last:start])
        last = end
    out.append(text[last:])
    return " ".join("".join(out).split()).strip(" ,.;:!-–")


def _is_bare(remainder: str) -> bool:
    folded = ascii_fold(remainder)
    folded = re.sub(r"[^\w\s]", " ", folded)
    return not FILLER_RE.sub(" ", folded).strip()


def parse_style(message: str) -> tuple[str | None, str, bool, bool]:
    """(biçim, talimatı ayıklanmış metin, yalnız talimat mı, kalıcı mı)."""
    folded = ascii_fold(message)
    style, spans = _find_style(folded)
    if style is None:
        return None, message, False, False
    cleaned = _strip_spans(message, spans) if len(folded) == len(message) else _strip_spans(folded, spans)
    bare = _is_bare(cleaned)
    return style, cleaned, bare, bare or bool(STICKY_RE.search(folded))


def detect_language(text: str) -> str:
    """'en' veya 'tr' (Türkçe karakter varsa daima Türkçe)."""
    if re.search(r"[çğışöüÇĞİŞÖÜ]", text):
        return "tr"
    words = re.findall(r"[a-z']+", text.lower())
    en = sum(w in EN_WORDS for w in words)
    tr = sum(ascii_fold(w) in TR_WORDS for w in words)
    return "en" if en >= 2 and en > tr else "tr"


def analyze_request(message: str, history: list[ChatMessage] | None = None) -> AnswerRequest:
    """Mesajdaki biçim talimatını, dili ve (yalnız talimatsa) yeniden cevaplanacak soruyu çözer."""
    history = list(history or [])
    style, cleaned, bare, _ = parse_style(message)
    request = AnswerRequest(question=cleaned or message, history=history, style=style)

    if style and bare:
        # "daha kısa anlat": son kullanıcı sorusu bu biçimde yeniden cevaplanır
        for i in range(len(history) - 1, -1, -1):
            msg = history[i]
            if msg.role != "user":
                continue
            prev_style, prev_clean, prev_bare, _ = parse_style(msg.content)
            if prev_bare:  # önceki mesaj da yalnız talimatsa daha geriye bak
                continue
            request.question = prev_clean if prev_style else msg.content
            request.history = history[:i]
            request.reuses_previous = True
            break
        else:
            request.question = message
    elif style is None:
        # Kalıcı talimat: sohbette daha önce "bundan sonra kısa cevap ver" denmişse geçerli olur
        for msg in reversed(history):
            if msg.role != "user":
                continue
            prev_style, _, _, prev_sticky = parse_style(msg.content)
            if prev_style and prev_sticky:
                request.style = prev_style
                break
    request.language = detect_language(request.question if not request.reuses_previous else message) \
        if not request.reuses_previous else detect_language(request.question)
    return request
