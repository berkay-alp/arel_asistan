"""RAG hattı: sorgu yeniden yazma → hibrit arama → reranker → kaynak önceliği → LLM.

    soru ──► QueryRewriter ──► HybridSearcher (vektör top20 + BM25 top20, RRF)
                                     │
                                     ▼
                     Reranker (bge-reranker-v2-m3, ilk 20 → en iyi 5)
                                     │
                       kaynak önceliği (tarih soruları, mevzuat)
                                     │
             en iyi skor eşiğin altında mı? ──evet──► "bilgi bulamadım"
                                     │ hayır
                                     ▼
                     LLM (akış halinde) + kaynak listesi

LLM kullanılamıyorsa (anahtar yok, kota, ağ) alıntı tabanlı yedek cevap üretilir.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import OrderedDict
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from app.config import Settings
from app.db.models import SOURCE_TYPE_LABELS
from app.indexing.types import SearchHit
from app.llm.base import ChatMessage, LLMError, LLMProvider
from app.llm.extractive import ExtractiveProvider
from app.llm.prompts import (
    NOT_FOUND_MESSAGE,
    NOT_FOUND_MESSAGE_EN,
    _body_without_header,
    build_answer_messages,
    citation_label,
    short_title,
)
from app.retrieval.hybrid_search import (
    HybridSearcher,
    apply_source_priority,
    is_date_question,
    scope_title_filter,
    with_program_scope,
)
from app.retrieval.intent import analyze_request
from app.retrieval.query_rewriter import QueryRewriter, RewriteResult, expand_abbreviations
from app.retrieval.reranker import Reranker
from app.retrieval.smalltalk import detect_smalltalk
from app.security import REFUSAL_EN, REFUSAL_TR, LeakGuard, detect_injection
from app.utils.text import ascii_fold, truncate

logger = logging.getLogger(__name__)

RETRIEVAL_MODES = ("vector", "bm25", "hybrid", "hybrid_rerank")
SUGGESTION_MARKER_RE = re.compile(r"<<\s*(?:ÖNER[İI]LER|ONERILER)\s*>>", re.IGNORECASE)
_HELD_TAIL = " \t\n*_`-"


class SuggestionSplitter:
    """Akan cevap metnini sondaki "<<ONERILER>> soru | soru" bölümünden ayırır.

    Öneriler ayrı bir LLM çağrısı yerine cevapla aynı çağrıda üretilir (ücretsiz kotada çağrı sayısı yarıya iner,
    ek bekleme olmaz). İşaretin parçalar arasında bölünmesine karşı olası işaret başlangıcı ve satır sonundaki
    boşluk/biçim karakterleri bir sonraki parçaya kadar bekletilir.
    """

    def __init__(self) -> None:
        self.buffer = ""
        self.tail: str | None = None

    def feed(self, text: str) -> str:
        if self.tail is not None:
            self.tail += text
            return ""
        self.buffer += text
        match = SUGGESTION_MARKER_RE.search(self.buffer)
        if match:
            out = self.buffer[:match.start()].rstrip(_HELD_TAIL)
            self.tail, self.buffer = self.buffer[match.end():], ""
            return out
        hold = len(self.buffer)
        lt = self.buffer.find("<", max(0, hold - 24))  # olası işaretin ("<<...") ilk karakteri
        if lt != -1:
            hold = lt
        out = self.buffer[:hold].rstrip(_HELD_TAIL)
        self.buffer = self.buffer[len(out):]
        return out

    def finish(self) -> tuple[str, list[str]]:
        """(henüz gönderilmemiş cevap metni, öneriler)."""
        rest = "" if self.tail is not None else self.buffer
        return rest, parse_suggestions(self.tail or "")


def parse_suggestions(raw: str, limit: int = 3) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for part in re.split(r"\s*\|\s*|\n+", raw):
        part = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", part).strip().strip('"“”*_ ')
        if not (6 <= len(part) <= 90):
            continue
        if not part.endswith("?"):
            part += "?"
        key = ascii_fold(part)
        if key not in seen:
            seen.add(key)
            out.append(part)
        if len(out) == limit:
            break
    return out


@dataclass
class RetrievalResult:
    rewrite: RewriteResult
    hits: list[SearchHit]
    candidates: list[SearchHit] = field(default_factory=list)
    date_question: bool = False
    timings_ms: dict[str, int] = field(default_factory=dict)

    @property
    def top_score(self) -> float | None:
        if not self.hits:
            return None
        hit = self.hits[0]
        return hit.rerank_score if hit.rerank_score is not None else hit.score


def source_payload(hit: SearchHit, index: int) -> dict:
    """Arayüzdeki kaynak kartı için veri."""
    meta = hit.meta
    body = _body_without_header(hit.text).strip()
    return {
        "index": index,
        "chunk_id": hit.chunk_id,
        "document_id": meta.get("document_id"),
        "title": meta.get("belge_adi", ""),
        "short_title": short_title(meta.get("belge_adi", "")),
        "source_type": meta.get("belge_turu"),
        "source_type_label": SOURCE_TYPE_LABELS.get(meta.get("belge_turu", ""), ""),
        "article_no": meta.get("madde_no"),
        "article_title": meta.get("madde_basligi"),
        "section": meta.get("bolum"),
        "page": meta.get("sayfa_no"),
        "url": meta.get("url"),
        "date": meta.get("yayin_tarihi") or meta.get("son_guncelleme"),
        "citation": citation_label(meta),
        "quote": truncate(body, 320),
        "text": hit.text,
        "score": round(hit.rerank_score if hit.rerank_score is not None else hit.score, 4),
        "scores": hit.debug_scores(),
    }


class RAGPipeline:
    """Soru-cevap hattı."""

    def __init__(self, settings: Settings, searcher: HybridSearcher, reranker: Reranker | None,
                 llm: LLMProvider, rewriter: QueryRewriter) -> None:
        self.settings = settings
        self.searcher = searcher
        self.reranker = reranker
        self.llm = llm
        self.rewriter = rewriter
        self.extractive = ExtractiveProvider()
        # Aynı soru (geçmişsiz) tekrar sorulursa cevap anında önbellekten gelir; indeks değişince geçersizleşir
        self._cache: OrderedDict[tuple, tuple[float, list[dict]]] = OrderedDict()

    # ------------------------------------------------------------------ arama
    async def retrieve(self, question: str, history: list[ChatMessage] | None = None, *,
                       mode: str = "hybrid_rerank", top_k: int | None = None,
                       rewrite: bool = True, program: str | None = None, language: str = "tr") -> RetrievalResult:
        s = self.settings
        top_k = top_k or s.final_top_k
        timings: dict[str, int] = {}
        t0 = time.perf_counter()
        if rewrite:
            rewritten = await self.rewriter.rewrite(question, history, language=language)
        else:  # LLM'siz, deterministik: yalnızca kısaltma sözlüğü
            rewritten = RewriteResult(question, question, expand_abbreviations(question), "none")
        timings["rewrite"] = int((time.perf_counter() - t0) * 1000)

        t1 = time.perf_counter()
        search_mode = "hybrid" if mode == "hybrid_rerank" else mode
        on_cpu = self.reranker is not None and not str(getattr(self.reranker, "device", "cuda")).startswith("cuda")
        k = max(s.rerank_cpu_candidates if on_cpu else s.rerank_candidates, top_k)
        candidates = await asyncio.to_thread(
            self.searcher.search, rewritten.semantic_query, bm25_query=rewritten.search_query,
            vector_k=max(s.vector_top_k, k), bm25_k=max(s.bm25_top_k, k), mode=search_mode,
        )
        candidates = candidates[:k]
        date_q = is_date_question(rewritten.standalone)
        if date_q and mode == "hybrid_rerank":
            # Tarih sorusu: akademik takvim ve duyurulardan ek adaylar (reranker ve tarih önceliği karar verir)
            seen = {h.chunk_id for h in candidates}
            title_filter = scope_title_filter(with_program_scope(rewritten.rerank_query, program))
            channels = ((("akademik_takvim",), 4), (("duyuru",), 2)) if on_cpu else \
                ((("akademik_takvim",), 8), (("duyuru",), 3))
            for types, n in channels:
                extra = await asyncio.to_thread(self.searcher.search_types, rewritten.semantic_query, types,
                                                bm25_query=rewritten.search_query, k=n, title_filter=title_filter)
                for hit in extra:
                    if hit.chunk_id not in seen:
                        seen.add(hit.chunk_id)
                        candidates.append(hit)
        timings["search"] = int((time.perf_counter() - t1) * 1000)

        hits = list(candidates)
        if mode == "hybrid_rerank" and self.reranker is not None and hits:
            t2 = time.perf_counter()
            # Reranker kullanıcının (bağımsız) sorusuyla karşılaştırır; LLM genişletmesi yalnızca adayları bulmaya yarar.
            extra = [rewritten.alt_rerank_query] if rewritten.alt_rerank_query else None
            hits = await asyncio.to_thread(self.reranker.rerank, rewritten.rerank_query, hits, None, extra)
            timings["rerank"] = int((time.perf_counter() - t2) * 1000)
        if mode == "hybrid_rerank":
            hits = apply_source_priority(hits, rewritten.rerank_query, program=program)
            if program:
                # Program seçildiyse soruda geçmeyen diğer programların belgeleri cevaba hiç girmez
                allowed = scope_title_filter(with_program_scope(rewritten.rerank_query, program))
                in_scope = [h for h in hits if allowed(str(h.meta.get("belge_adi", "")))]
                if len(in_scope) >= 2:
                    hits = in_scope
        return RetrievalResult(rewrite=rewritten, hits=hits[:top_k], candidates=candidates,
                               date_question=date_q, timings_ms=timings)

    def is_answerable(self, result: RetrievalResult) -> bool:
        if not result.hits:
            return False
        top = result.hits[0]
        if top.rerank_score is None:  # reranker kapalıysa eşik uygulanmaz
            return True
        return top.rerank_score >= self.settings.no_answer_threshold

    # ------------------------------------------------------------------ cevap (akış)
    async def answer_stream(self, question: str, history: list[ChatMessage] | None = None, *,
                            program: str | None = None) -> AsyncIterator[dict]:
        """Olay akışı üretir: meta → token* → sources → suggestions → done."""
        started = time.perf_counter()
        injection = detect_injection(question)
        if injection is not None:  # istem enjeksiyonu denemesi: LLM'e gitmeden kibarca reddedilir
            logger.warning("istem enjeksiyonu denemesi engellendi", extra={"category": injection.category})
            yield {"event": "meta", "data": {"standalone_query": question, "search_query": "", "semantic_query": "",
                                             "rewrite_method": "koruma", "date_question": False, "top_score": None,
                                             "answerable": True, "intent": injection.category,
                                             "language": injection.language, "timings_ms": {}}}
            yield {"event": "token", "data": {"text": injection.refusal}}
            yield {"event": "sources", "data": []}
            yield {"event": "suggestions", "data": injection.suggestions}
            yield {"event": "done", "data": {"provider": "koruma", "answer": injection.refusal,
                                             "latency_ms": int((time.perf_counter() - started) * 1000),
                                             "top_score": None, "security": injection.category}}
            return
        smalltalk = detect_smalltalk(question)
        if smalltalk is not None:  # selamlaşma, teşekkür, konu dışı istek: belge aramadan anında cevap
            yield {"event": "meta", "data": {"standalone_query": question, "search_query": "", "semantic_query": "",
                                             "rewrite_method": "sohbet", "date_question": False, "top_score": None,
                                             "answerable": True, "intent": smalltalk.intent,
                                             "language": smalltalk.language, "timings_ms": {}}}
            yield {"event": "token", "data": {"text": smalltalk.answer}}
            yield {"event": "sources", "data": []}
            if smalltalk.suggestions:
                yield {"event": "suggestions", "data": smalltalk.suggestions}
            yield {"event": "done", "data": {"provider": "sohbet", "answer": smalltalk.answer,
                                             "latency_ms": int((time.perf_counter() - started) * 1000),
                                             "top_score": None, "intent": smalltalk.intent}}
            return

        cache_key = self._cache_key(question, program) if not history else None
        cached = self._cache_get(cache_key)
        if cached is not None:
            for event in cached:
                data = dict(event["data"]) if isinstance(event["data"], dict) else event["data"]
                if event["event"] == "done":
                    data.update(latency_ms=int((time.perf_counter() - started) * 1000), cached=True)
                yield {"event": event["event"], "data": data}
            return
        recorded: list[dict] = []
        async for event in self._answer_events(question, history, started, program):
            recorded.append(event)
            yield event
        done = recorded[-1]["data"] if recorded and recorded[-1]["event"] == "done" else {}
        if (cache_key and not done.get("fallback_reason")
                and done.get("provider") not in ("extractive", "koruma")):
            text = "".join(e["data"]["text"] for e in recorded if e["event"] == "token")
            compact = [e for e in recorded if e["event"] not in ("token", "done")]
            after = next((i + 1 for i, e in enumerate(compact) if e["event"] == "sources"), 1)
            compact.insert(after, {"event": "token", "data": {"text": text}})  # akıştaki sıra: kaynaklar, cevap
            compact.append(recorded[-1])
            self._cache_put(cache_key, compact)

    # ------------------------------------------------------------------ cevap önbelleği
    CACHE_SIZE = 256
    CACHE_TTL_S = 6 * 3600

    def _cache_key(self, question: str, program: str | None = None) -> tuple:
        normalized = " ".join(re.sub(r"[^\w\s]", " ", ascii_fold(question)).split())
        generation = getattr(getattr(self.searcher, "bm25", None), "generation", 0)
        return normalized, program or "", generation, self.llm.label

    def _cache_get(self, key: tuple | None) -> list[dict] | None:
        if key is None or key not in self._cache:
            return None
        stamp, events = self._cache[key]
        if time.monotonic() - stamp > self.CACHE_TTL_S:
            del self._cache[key]
            return None
        self._cache.move_to_end(key)
        return events

    def _cache_put(self, key: tuple, events: list[dict]) -> None:
        self._cache[key] = (time.monotonic(), events)
        self._cache.move_to_end(key)
        while len(self._cache) > self.CACHE_SIZE:
            self._cache.popitem(last=False)

    async def _answer_events(self, question: str, history: list[ChatMessage] | None, started: float,
                             program: str | None = None) -> AsyncIterator[dict]:
        request = analyze_request(question, history)
        result = await self.retrieve(request.question, request.history, program=program, language=request.language)
        answerable = self.is_answerable(result)
        yield {"event": "meta", "data": {
            "standalone_query": result.rewrite.standalone,
            "search_query": result.rewrite.search_query,
            "semantic_query": result.rewrite.semantic_query,
            "rewrite_method": result.rewrite.method,
            "date_question": result.date_question,
            "top_score": result.top_score,
            "answerable": answerable,
            "style": request.style,
            "language": request.language,
            "program": program,
            "reused_previous": request.reuses_previous,
            "timings_ms": result.timings_ms,
        }}

        provider_label = self.llm.label
        not_found = NOT_FOUND_MESSAGE_EN if request.language == "en" else NOT_FOUND_MESSAGE
        if not answerable:
            yield {"event": "token", "data": {"text": not_found}}
            yield {"event": "sources", "data": []}
            yield {"event": "done", "data": {"provider": "esik", "answer": not_found,
                                             "latency_ms": int((time.perf_counter() - started) * 1000),
                                             "top_score": result.top_score}}
            return

        sources = [source_payload(h, i) for i, h in enumerate(result.hits, start=1)]
        # Kaynaklar cevaptan önce gönderilir: arayüz metindeki [Belge, Madde X] etiketlerini akış sırasında
        # numaralı kaynaklara (¹ ²) dönüştürebilir.
        yield {"event": "sources", "data": sources}
        answer_parts: list[str] = []
        fallback_reason: str | None = None
        suggestions: list[str] = []
        if self.llm.is_extractive:
            fallback_reason = None
        else:
            ok, reason = self.llm.available()
            if not ok:
                fallback_reason = reason
            else:
                # Geçmiş yalnızca takip sorularında verilir: bağımsız yeni soruda model önceki konuya kaymaz
                answer_history = request.history if result.rewrite.is_followup else None
                messages = build_answer_messages(request.question, result.rewrite.standalone, result.hits,
                                                 answer_history, style=request.style, language=request.language,
                                                 program=program)
                splitter = SuggestionSplitter()
                guard = LeakGuard()  # sistem talimatı sızarsa akış kesilir
                try:
                    async for part in self.llm.astream(messages):
                        text = guard.feed(splitter.feed(part))
                        if guard.leaked:
                            break
                        if text:
                            answer_parts.append(text)
                            yield {"event": "token", "data": {"text": text}}
                    if guard.leaked:
                        logger.warning("cevapta sistem talimatı sızıntısı engellendi")
                        refusal = REFUSAL_EN if request.language == "en" else REFUSAL_TR
                        answer_parts = [refusal]
                        yield {"event": "replace", "data": {"text": refusal}}  # gösterilen kısmı da değiştirir
                        yield {"event": "done", "data": {
                            "provider": "koruma", "answer": refusal, "security": "sizinti",
                            "latency_ms": int((time.perf_counter() - started) * 1000), "top_score": result.top_score}}
                        return
                    rest, suggestions = splitter.finish()
                    rest = guard.feed(rest) + guard.finish()
                    if rest.strip():
                        answer_parts.append(rest)
                        yield {"event": "token", "data": {"text": rest}}
                    used_model = getattr(self.llm, "last_model", None)
                    if used_model:  # yedek modele geçildiyse cevabı üreten gerçek model gösterilir
                        provider_label = f"{self.llm.name}:{used_model}"
                except LLMError as exc:
                    fallback_reason = str(exc)
                    if answer_parts:  # akış yarıda kesildi: kesik cevabı sessizce bırakma
                        note = ("\n\n_(The answer was interrupted by a connection problem. Please ask again.)_"
                                if request.language == "en" else
                                "\n\n_(Bağlantı sorunu nedeniyle cevap yarıda kesildi. Lütfen soruyu tekrar gönderin.)_")
                        answer_parts.append(note)
                        yield {"event": "token", "data": {"text": note}}
        if not answer_parts:
            if fallback_reason and not self.settings.llm_fallback_to_extractive:
                text = f"Dil modeline şu anda ulaşılamıyor: {fallback_reason}"
            else:
                text = self.extractive.answer_from_hits(result.hits, None)
                provider_label = "extractive"
                if fallback_reason:
                    logger.warning("LLM kullanılamadı, alıntı moduna geçildi", extra={"reason": fallback_reason[:200]})
            answer_parts.append(text)
            yield {"event": "token", "data": {"text": text}}

        if suggestions and provider_label != "extractive":
            yield {"event": "suggestions", "data": suggestions}
        yield {"event": "done", "data": {
            "provider": provider_label, "answer": "".join(answer_parts),
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "top_score": result.top_score, "fallback_reason": fallback_reason,
        }}

    async def answer(self, question: str, history: list[ChatMessage] | None = None, *,
                     program: str | None = None) -> dict:
        """Akışsız cevap (değerlendirme ve testler için)."""
        answer, sources, meta, done, suggestions = [], [], {}, {}, []
        async for event in self.answer_stream(question, history, program=program):
            if event["event"] == "token":
                answer.append(event["data"]["text"])
            elif event["event"] == "replace":  # güvenlik: o ana kadarki cevap atılır
                answer = [event["data"]["text"]]
            elif event["event"] == "sources":
                sources = event["data"]
            elif event["event"] == "meta":
                meta = event["data"]
            elif event["event"] == "suggestions":
                suggestions = event["data"]
            elif event["event"] == "done":
                done = event["data"]
        return {"answer": "".join(answer), "sources": sources, "meta": meta, "done": done, "suggestions": suggestions}
