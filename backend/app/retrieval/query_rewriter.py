"""Sorgu ön işleme.

1. **Türkçe normalizasyon** (NFC, boşluklar).
2. **Kısaltma sözlüğü**: büt → bütünleme, GANO → genel ağırlıklı not ortalaması,
   ÇAP → çift anadal, vize → ara sınav ... (kısaltma parantez içinde korunur ki BM25
   her iki biçimi de eşleştirsin).
3. **Takip soruları**: Konuşma geçmişi varsa LLM ile bağımsız soruya dönüştürülür
   ("peki yaz okulunda?" → "Yaz öğretiminde devamsızlık sınırı nedir?").
4. **Kısa/belirsiz sorular**: LLM ile arama dostu bir sorguya genişletilir
   ("bütte kimler girer" → "bütünleme sınavına girme koşulları").

LLM yoksa veya hata verirse kural tabanlı yedekler kullanılır.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from app.llm.base import ChatMessage, LLMProvider
from app.llm.prompts import CONDENSE_PROMPT, EXPAND_PROMPT, TRANSLATE_PROMPT, format_history
from app.utils.text import ascii_fold, clean_text, collapse_ws

logger = logging.getLogger(__name__)

# (desen, açılım) — desenler ASCII'ye katlanmış küçük harfli metinde aranır.
ABBREVIATIONS: list[tuple[str, str]] = [
    (r"\bbut(?:e|te|ten|u|ler|lere|leme)?\b(?!un)", "bütünleme"),
    (r"\bvize(?:ler|ye|de|den|si|nin)?\b", "ara sınav"),
    (r"\bfinal(?:ler|e|de|den|i|in)?\b", "yarıyıl sonu (final) sınavı"),
    (r"\bgano\b", "genel ağırlıklı not ortalaması"),
    (r"\bagno\b", "ağırlıklı genel not ortalaması"),
    (r"\bgno\b", "genel not ortalaması"),
    (r"\byano\b", "yarıyıl ağırlıklı not ortalaması"),
    (r"\bakts\b", "Avrupa Kredi Transfer Sistemi kredisi"),
    (r"\bcap\b", "çift anadal programı"),
    (r"\bcift ana ?dal\b", "çift anadal"),
    (r"\bdgs\b", "dikey geçiş"),
    (r"\boio\b", "Öğrenci İşleri Ofisi"),
    (r"\bobs\b", "Öğrenci Bilgi Sistemi"),
    (r"\bmyo\b", "meslek yüksekokulu"),
    (r"\byaz okulu(?:nda|na|nu|ndan)?\b", "yaz öğretimi"),
    (r"\bhazirlik(?:ta|tan|a)?\b", "yabancı dil hazırlık sınıfı"),
    (r"\bdevamsizlik\b", "devam zorunluluğu devamsızlık"),
    (r"\bmezun olm", "mezuniyet koşulları"),
    (r"\bkayit dondur", "kayıt dondurma"),
]
_COMPILED = [(re.compile(p), r) for p, r in ABBREVIATIONS]

FOLLOWUP_CUES = re.compile(
    r"^(peki|ya |ya\b|o zaman|bunun|onun|bunda|onda|bu durumda|o durumda|aynı|ayni|şunu|sunu|"
    r"hani|bunu|onu|orada|bundan|ondan|bu|o)\b", re.IGNORECASE)


@dataclass
class RewriteResult:
    original: str
    standalone: str  # bağımsız soru (cevap üretiminde kullanılır)
    search_query: str  # BM25 sorgusu: kısaltmalar açılmış + orijinal kısaltma parantez içinde
    method: str  # none | dictionary | llm_condense | llm_expand | heuristic_followup
    semantic_query: str = ""  # vektör araması sorgusu: kısaltmalar doğrudan açılmış (+ LLM genişletmesi)
    rerank_query: str = ""  # reranker sorgusu: daima kullanıcının (bağımsız) sorusu
    # LLM genişletmesi varsa reranker iki sorgunun skor ortalamasını kullanır: argo/kısa sorularda genişletme
    # yardımcı olur, genişletme konudan saparsa asıl soru dengeler.
    alt_rerank_query: str | None = None

    @property
    def is_followup(self) -> bool:
        """Soru önceki konuşmaya bağlanarak yeniden yazıldı mı? (Cevap modeline geçmiş yalnızca o zaman verilir.)"""
        return self.method in ("llm_condense", "heuristic_followup") and \
            self.standalone.strip().lower() != self.original.strip().lower()

    def __post_init__(self) -> None:
        if not self.semantic_query:
            self.semantic_query = replace_abbreviations(self.standalone)
        if not self.rerank_query:
            # Reranker son hakemdir: LLM genişletmesinin eklediği terimlerle değil, sorunun kendisiyle
            # karşılaştırma yapmalıdır (küçük modellerin "sorgu kayması"nı önler).
            self.rerank_query = replace_abbreviations(self.standalone)


def replace_abbreviations(text: str) -> str:
    """Kısaltmaları açılımlarıyla değiştirir ("bütte kimler girer" -> "bütünleme kimler girer").

    Embedding modeli ve reranker doğal cümleyle daha iyi çalıştığından parantez eklenmez.
    """
    out: list[str] = []
    for word in text.split():
        folded = ascii_fold(re.sub(r"[^\wçğıöşüÇĞİÖŞÜ]", "", word))
        replacement = None
        for pattern, expansion in _COMPILED:
            if " " in pattern.pattern:
                continue
            if pattern.fullmatch(folded) or (pattern.match(folded) and len(folded) <= 12):
                replacement = expansion
                break
        out.append(replacement if replacement and ascii_fold(replacement) not in ascii_fold(text) else word)
    return collapse_ws(" ".join(out))


def expand_abbreviations(text: str) -> str:
    """Kısaltmaları açar; orijinal ifade parantez içinde korunur."""
    words = text.split()
    out: list[str] = []
    for word in words:
        folded = ascii_fold(re.sub(r"[^\wçğıöşüÇĞİÖŞÜ]", "", word))
        replacement = None
        for pattern, expansion in _COMPILED:
            if " " in pattern.pattern:
                continue
            if pattern.fullmatch(folded) or (pattern.match(folded) and len(folded) <= 12):
                replacement = expansion
                break
        if replacement and ascii_fold(replacement) not in ascii_fold(text):
            out.append(f"{replacement} ({word})")
        else:
            out.append(word)
    expanded = " ".join(out)
    # Çok kelimeli kalıplar (ör. "yaz okulu", "çift ana dal")
    folded_text = ascii_fold(expanded)
    for pattern, expansion in _COMPILED:
        if " " in pattern.pattern and pattern.search(folded_text) and ascii_fold(expansion) not in folded_text:
            expanded += f" ({expansion})"
    return collapse_ws(expanded)


# Önceki konuya atıf yapan ifadeler (sorunun herhangi bir yerinde)
ANAPHORA_RE = re.compile(
    r"\b(?:bunun|bunu|bunda|bundan|buna|bunlar\w*|onun|onu|onda|ondan|ona|onlar\w*|bu\s+durumda|o\s+durumda|"
    r"ayni\s+sey\w*|sunun|orada|oradan|o\s+zaman|boyle\s+bir|oyle\s+bir|(?:bu|o|ayni)\s+(?:ders|sinav|kural|madde|"
    r"belge|yonetmelik|program|basvuru|sure)\w*)\b")


def looks_like_followup(question: str) -> bool:
    """Önceki konuya bağlı bir takip sorusu mu? ("peki yaz okulunda?", "bunun için ne gerekiyor?", çok kısa sorular)

    Kendi konusu olan bağımsız sorular (ör. devamsızlıktan sonra "Yaz okulunda kaç ders alabilirim?")
    önceki konuyla birleştirilmez.
    """
    folded = ascii_fold(question).strip()
    return bool(FOLLOWUP_CUES.match(question.strip())) or bool(ANAPHORA_RE.search(folded)) or len(question.split()) <= 3


def needs_expansion(question: str) -> bool:
    """Yalnızca belirsiz sorular LLM ile genişletilir: soru kalıbı olmayan 1-2 kelimelik ifadeler ("çap",
    "yatay geçiş") veya argo kısaltma (büt, vize, final) içerenler. Genişletme ~1 sn sürer ve yeniden sıralamayı
    iki kez çalıştırır; "Devamsızlık sınırı nedir?" gibi açık sorular sözlük genişletmesiyle zaten iyi bulunur."""
    words = question.split()
    if len(words) <= 2:
        return True
    folded = ascii_fold(question)
    return any(p.search(folded) for p, _ in _COMPILED[:3])


def _clean_llm_line(text: str, fallback: str) -> str:
    line = next((l.strip() for l in text.strip().splitlines() if l.strip()), "")
    line = re.sub(r"^(bağımsız soru|sorgu|soru)\s*:\s*", "", line, flags=re.IGNORECASE).strip().strip('"“”')
    if not line or len(line) > 400:
        return fallback
    return line


class QueryRewriter:
    """Sorguyu arama ve cevap üretimi için hazırlar."""

    def __init__(self, llm: LLMProvider | None, enabled: bool = True) -> None:
        self.llm = llm
        self.enabled = enabled

    def _llm_ready(self) -> bool:
        if not self.enabled or self.llm is None or self.llm.is_extractive:
            return False
        ok, _ = self.llm.available()
        return ok

    async def rewrite(self, question: str, history: list[ChatMessage] | None = None,
                      language: str = "tr") -> RewriteResult:
        question = clean_text(question)
        history = history or []
        standalone, method = question, "none"

        if history and looks_like_followup(question):
            if self._llm_ready():
                try:
                    prompt = CONDENSE_PROMPT.format(history=format_history(history[-5:]), question=question)
                    raw = await self.llm.agenerate([ChatMessage("user", prompt)])
                    standalone, method = _clean_llm_line(raw, question), "llm_condense"
                except Exception as exc:
                    logger.warning("takip sorusu yeniden yazılamadı", extra={"error": str(exc)[:200]})
            if method == "none" and FOLLOWUP_CUES.match(question.strip()):
                previous = next((m.content for m in reversed(history) if m.role == "user"), "")
                if previous:
                    standalone, method = f"{previous} — {question}", "heuristic_followup"

        if language == "en" and self._llm_ready():
            # İngilizce soru: belgeler Türkçe olduğundan arama resmi Türkçe terimlerle yapılır
            try:
                raw = await self.llm.agenerate([ChatMessage("user", TRANSLATE_PROMPT.format(question=standalone))])
                translated = _clean_llm_line(raw, standalone)
                if translated != standalone:
                    standalone, method = translated, "llm_translate"
            except Exception as exc:
                logger.warning("soru Türkçeye çevrilemedi", extra={"error": str(exc)[:200]})
        elif method == "none" and needs_expansion(question) and self._llm_ready():
            try:
                raw = await self.llm.agenerate([ChatMessage("user", EXPAND_PROMPT.format(question=question))])
                expanded = _clean_llm_line(raw, question)
                if expanded != question:
                    search = expand_abbreviations(f"{question} {expanded}")
                    semantic = replace_abbreviations(f"{question} {expanded}")
                    return RewriteResult(question, question, search, "llm_expand", semantic_query=semantic,
                                         alt_rerank_query=replace_abbreviations(expanded))
            except Exception as exc:
                logger.warning("sorgu genişletilemedi", extra={"error": str(exc)[:200]})

        search_query = expand_abbreviations(standalone)
        if method == "none" and search_query != standalone:
            method = "dictionary"
        return RewriteResult(question, standalone, search_query, method)
