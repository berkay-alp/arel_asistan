"""Hibrit arama: vektör araması + BM25, Reciprocal Rank Fusion (RRF) ile birleştirme.

RRF skoru: her sonuç listesinde `1 / (k + sıra)` toplamı (k=60). Skor ölçeklerinden
bağımsız olduğu için kosinüs benzerliği ile BM25 puanını normalize etmeden
birleştirmenin basit ve sağlam bir yoludur (Cormack vd., 2009).

Ayrıca kaynak önceliği (source priority) uygulanır:
  * Tarih soruları ("ders kayıtları ne zaman?") için akademik takvim ve yeni
    duyurular öne çıkarılır.
  * Diğer sorularda mevzuat (yönetmelik/yönerge) küçük bir öncelik alır.
"""

from __future__ import annotations

import logging
import re
from dataclasses import replace
from datetime import datetime

from app.db.models import LEGAL_SOURCE_TYPES
from app.indexing.bm25_store import BM25Store
from app.indexing.embedder import Embedder
from app.indexing.types import SearchHit
from app.indexing.vector_store import VectorStore
from app.utils.dates import academic_year_start, parse_turkish_date, utcnow
from app.utils.text import ascii_fold

logger = logging.getLogger(__name__)

DATE_QUESTION_RE = re.compile(
    r"ne zaman|hangi tarih|tarih(?:i|leri)?\b|takvim|son gun|baslangic|bitis|kacinda|hangi gun|"
    r"ne vakit|kac(?:ta|inci)? hafta|basliyor|bitiyor|baslayacak|bitecek|acilacak|duyuru",
)


def is_date_question(query: str) -> bool:
    return bool(DATE_QUESTION_RE.search(ascii_fold(query)))


# Kapsam önceliği: belirli bir öğrenci grubuna özgü belgeler (lisansüstü, tıp, hazırlık...)
# soru o gruptan söz etmiyorsa hafifçe geri itilir; genel sorularda ön lisans/lisans
# yönetmeliği (öğrencilerin çoğunu ilgilendiren ana belge) hafifçe öne alınır.
SCOPE_RULES = [
    (re.compile(r"lisansustu"), re.compile(r"lisansustu|yuksek ?lisans|doktora|\btez\b|enstitu|master")),
    (re.compile(r"\btip fakultesi"), re.compile(r"\btip\b|tip fakultesi|hekim|intorn|klinik")),
    (re.compile(r"hazirlik"), re.compile(r"hazirlik|yabanci dil|ingilizce|ydyo|toefl|ielts|yeterlik|muafiyet")),
    (re.compile(r"uzaktan egitim"), re.compile(r"uzaktan")),
]
# Öğrencilerin çoğunu ilgilendiren varsayılan kapsam: ön lisans/lisans yönetmeliği ve lisans-ön lisans takvimi
MAIN_REGULATION_RE = re.compile(r"on ?lisans ve lisans egitim.?ogretim ve sinav yonetmeligi|lisans ?[-–] ?on ?lisans")
SCOPE_PENALTY = 0.20
MAIN_REGULATION_BOOST = 0.08

# Öğrencinin seçtiği program (arayüzdeki "Programım"): kapsam kuralları soruda bu program geçiyormuş gibi
# uygulanır, programın kendi belgeleri öne alınır; ön lisans/lisans seçilmişse diğer programlar daha sert itilir.
PROGRAM_SCOPE_TERMS = {"lisansustu": "lisansüstü", "tip": "tıp fakültesi", "hazirlik": "hazırlık"}
PROGRAM_DOC_RE = {"lisansustu": SCOPE_RULES[0][0], "tip": SCOPE_RULES[1][0], "hazirlik": SCOPE_RULES[2][0]}
PROGRAM_BOOST = 0.12
EXPLICIT_PROGRAM_PENALTY_FACTOR = 1.75


def with_program_scope(query: str, program: str | None) -> str:
    """Kapsam kuralları için sorguya öğrencinin programını ekler (arama sorgusunu değiştirmez)."""
    term = PROGRAM_SCOPE_TERMS.get(program or "")
    return f"{query} {term}" if term else query


def scope_title_filter(query: str):
    """Sorunun söz etmediği kapsamlara (tıp, lisansüstü, hazırlık...) ait belgeleri dışlayan filtre."""
    folded_query = ascii_fold(query)
    excluded = [doc_re for doc_re, q_re in SCOPE_RULES if not q_re.search(folded_query)]

    def allowed(title: str) -> bool:
        folded_title = ascii_fold(title)
        return not any(doc_re.search(folded_title) for doc_re in excluded)

    return allowed


def scope_adjustment(hit: SearchHit, folded_query: str) -> float:
    title = ascii_fold(str(hit.meta.get("belge_adi", "")))
    query_has_scope = any(q_re.search(folded_query) for _, q_re in SCOPE_RULES)
    for doc_re, q_re in SCOPE_RULES:
        if doc_re.search(title) and not q_re.search(folded_query):
            return -SCOPE_PENALTY
    if not query_has_scope and MAIN_REGULATION_RE.search(title):
        return MAIN_REGULATION_BOOST
    return 0.0


def rrf_fuse(result_lists: list[list[SearchHit]], k: int = 60,
             weights: list[float] | None = None) -> list[SearchHit]:
    """Birden çok sıralı listeyi RRF ile birleştirir."""
    weights = weights or [1.0] * len(result_lists)
    fused: dict[str, SearchHit] = {}
    scores: dict[str, float] = {}
    for hits, weight in zip(result_lists, weights):
        for rank, hit in enumerate(hits, start=1):
            scores[hit.chunk_id] = scores.get(hit.chunk_id, 0.0) + weight / (k + rank)
            if hit.chunk_id not in fused:
                fused[hit.chunk_id] = replace(hit)
            else:  # diğer listedeki skorları birleştir
                existing = fused[hit.chunk_id]
                if hit.vector_score is not None:
                    existing.vector_score, existing.vector_rank = hit.vector_score, hit.vector_rank
                if hit.bm25_score is not None:
                    existing.bm25_score, existing.bm25_rank = hit.bm25_score, hit.bm25_rank
    result = []
    for chunk_id, hit in fused.items():
        hit.rrf_score = scores[chunk_id]
        hit.score = scores[chunk_id]
        result.append(hit)
    result.sort(key=lambda h: h.score, reverse=True)
    return result


def _hit_date(hit: SearchHit) -> datetime | None:
    return parse_turkish_date(hit.meta.get("yayin_tarihi") or hit.meta.get("son_guncelleme") or "")


def priority_boost(hit: SearchHit, date_question: bool, now: datetime | None = None) -> float:
    """Kaynak türüne ve güncelliğe göre skor eki."""
    now = now or utcnow()
    source_type = hit.meta.get("belge_turu")
    boost = 0.0
    if date_question:
        if source_type == "akademik_takvim":
            boost += 0.12
            title = str(hit.meta.get("belge_adi", ""))
            current = academic_year_start(now)
            if f"{current}-{current + 1}" in title:
                boost += 0.15  # güncel akademik yılın takvimi (eski yılların takvimleri geri planda kalır)
        elif source_type == "duyuru":
            published = _hit_date(hit)
            if published:
                age_days = max((now - published).days, 0)
                boost += 0.10 * max(0.0, 1 - age_days / 180)
    else:
        if source_type in LEGAL_SOURCE_TYPES:
            boost += 0.04
        elif source_type == "duyuru":
            boost -= 0.02
    return boost


def program_adjustment(hit: SearchHit, program: str | None, scope_delta: float) -> float:
    """Seçilen programın belgelerine ek, (ön lisans/lisans seçilmişse) diğer programlara daha sert ceza."""
    if not program:
        return 0.0
    title = ascii_fold(str(hit.meta.get("belge_adi", "")))
    if program in PROGRAM_DOC_RE and PROGRAM_DOC_RE[program].search(title):
        return PROGRAM_BOOST
    if program == "onlisans_lisans" and scope_delta < 0:
        return scope_delta * (EXPLICIT_PROGRAM_PENALTY_FACTOR - 1)
    return 0.0


def apply_source_priority(hits: list[SearchHit], query: str, now: datetime | None = None,
                          program: str | None = None) -> list[SearchHit]:
    """Tür/güncellik önceliği ve kapsam önceliğini skora ekleyip yeniden sıralar."""
    date_question = is_date_question(query)
    folded = ascii_fold(with_program_scope(query, program))
    for hit in hits:
        scope_delta = scope_adjustment(hit, folded)
        hit.priority_boost = (priority_boost(hit, date_question, now) + scope_delta
                              + program_adjustment(hit, program, scope_delta))
        hit.score = hit.score + hit.priority_boost
    hits.sort(key=lambda h: h.score, reverse=True)
    return hits


class HybridSearcher:
    """Vektör + BM25 araması."""

    def __init__(self, embedder: Embedder, vector_store: VectorStore, bm25: BM25Store, rrf_k: int = 60) -> None:
        self.embedder = embedder
        self.vector_store = vector_store
        self.bm25 = bm25
        self.rrf_k = rrf_k

    def vector_search(self, query: str, k: int = 20) -> list[SearchHit]:
        return self.vector_store.query(self.embedder.embed_query(query), k)

    def bm25_search(self, query: str, k: int = 20) -> list[SearchHit]:
        return self.bm25.search(query, k)

    def search(self, query: str, *, bm25_query: str | None = None, vector_k: int = 20, bm25_k: int = 20,
               mode: str = "hybrid") -> list[SearchHit]:
        """mode: 'vector' | 'bm25' | 'hybrid'.

        `query` vektör araması için (doğal cümle), `bm25_query` anahtar kelime araması içindir
        (kısaltmaların hem açık hem kısa hali; verilmezse `query` kullanılır).
        """
        bm25_query = bm25_query or query
        if mode == "vector":
            return self.vector_search(query, vector_k)
        if mode == "bm25":
            return self.bm25_search(bm25_query, bm25_k)
        vector_hits = self.vector_search(query, vector_k)
        bm25_hits = self.bm25_search(bm25_query, bm25_k)
        return rrf_fuse([vector_hits, bm25_hits], k=self.rrf_k)

    def search_types(self, query: str, source_types: tuple[str, ...], *, bm25_query: str | None = None,
                     k: int = 5, title_filter=None) -> list[SearchHit]:
        """Yalnızca belirli belge türlerinde (ör. akademik takvim) hibrit arama.

        Takvim tabloları düz metin sorularla anlamsal olarak zayıf eşleştiğinden genel aramada ilk
        20'ye giremeyebilir; tarih sorularında bu kanal onları reranker'ın önüne getirir.
        `title_filter` belge adına göre ek süzme yapar (ör. sorunun söz etmediği kapsamları dışlamak).
        """

        def allowed(meta: dict) -> bool:
            return meta.get("belge_turu") in source_types and (
                title_filter is None or title_filter(str(meta.get("belge_adi", ""))))

        where = {"belge_turu": {"$in": list(source_types)}}
        vector_hits = [h for h in self.vector_store.query(self.embedder.embed_query(query), k * 6, where=where)
                       if allowed(h.meta)][: k * 2]
        bm25_hits = self.bm25.search(bm25_query or query, k * 2, filter_fn=allowed)
        return rrf_fuse([vector_hits, bm25_hits], k=self.rrf_k)[:k]
