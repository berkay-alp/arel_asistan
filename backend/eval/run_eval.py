"""AREL Asistan değerlendirme betiği.

Kullanım (backend/ dizininde):
    python eval/run_eval.py                    # retrieval metrikleri + reddetme + karşılaştırmalı deneyler
    python eval/run_eval.py --ragas            # + LLM ile cevap üretimi ve RAGAS metrikleri
    python eval/run_eval.py --ragas --ragas-limit 15
    python eval/run_eval.py --answers          # + LLM cevapları (results/cevaplar.json), RAGAS puanlaması yok
    python eval/run_eval.py --ragas-only --ragas-workers 1   # kayıtlı cevaplarla yalnızca RAGAS (yerel Ollama)
    python eval/run_eval.py --skip-experiments # yalnızca ana sistem

Ölçülenler
    1. Retrieval: Hit@1, Hit@5 ve MRR@10 — beklenen madde/kaynak ilk sıralarda mı?
    2. Reddetme: cevapsız sorularda sistemin "bilgi bulamadım" demesi (doğru reddetme oranı)
       ve cevaplanabilir sorularda gereksiz reddetme (yanlış reddetme oranı).
    3. RAGAS (LLM gerektirir): faithfulness, answer_relevancy, context_precision, context_recall.
    4. Karşılaştırmalı deneyler (aynı belge metinlerinden ayrı, geçici indeksler kurularak):
       (a) sabit boyutlu parçalama  vs  madde bazlı parçalama
       (b) yalnızca vektör  vs  BM25  vs  hibrit (RRF)  vs  hibrit + reranker
       (c) iki embedding modeli: intfloat/multilingual-e5-large  vs  BAAI/bge-m3

Çıktılar eval/results/ altına yazılır: CSV dosyaları, results.md (Markdown tablolar),
summary.json (yönetim paneli bunu gösterir) ve PNG grafikler.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import gc
import json
import logging
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db.models import Chunk, DocStatus, Document  # noqa: E402
from app.db.session import configure_engine, init_db, session_scope  # noqa: E402
from app.indexing.bm25_store import BM25Store  # noqa: E402
from app.indexing.embedder import SentenceTransformerEmbedder, as_langchain_embeddings  # noqa: E402
from app.indexing.types import SearchHit  # noqa: E402
from app.indexing.vector_store import VectorStore, collection_name_for  # noqa: E402
from app.processing.legal_chunker import ChunkerInput, LegalChunker  # noqa: E402
from app.retrieval.hybrid_search import HybridSearcher, apply_source_priority  # noqa: E402
from app.retrieval.query_rewriter import QueryRewriter, RewriteResult  # noqa: E402
from app.services import ServiceContainer  # noqa: E402
from app.utils.dates import format_tr_date, utcnow  # noqa: E402
from app.utils.logging import setup_logging  # noqa: E402
from app.utils.text import ascii_fold, collapse_ws  # noqa: E402

logger = logging.getLogger("eval")

EVAL_DIR = BACKEND_DIR / "eval"
RESULTS_DIR = EVAL_DIR / "results"
SECOND_EMBEDDING_MODEL = "BAAI/bge-m3"
REFUSAL_MARKERS = ("bilgi bulamadım", "bulamadım", "kapsamın dışında", "kapsam dışı", "kapsamı dışında")

# Grafik paleti (dataviz referans paleti, açık tema; validate_palette.js ile doğrulandı)
SURFACE, INK, INK_2, MUTED, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a"]  # mavi, turuncu, aqua (kategorik sıra sabit)
RAGAS_NAMES = {"faithfulness": "Faithfulness (sadakat)", "answer_relevancy": "Answer relevancy (ilgililik)",
               "context_precision": "Context precision", "context_recall": "Context recall"}
RAGAS_JUDGE_NUM_CTX = 16384  # yerel (Ollama) yargıç modelin bağlam penceresi
RAGAS_JUDGE_MAX_TOKENS = 4096  # yargıcın en uzun çıktısı (faithfulness NLI: ifade başına gerekçe + karar)


# ---------------------------------------------------------------------------- yardımcılar
def norm(text: str | None) -> str:
    return ascii_fold(collapse_ws(text or "")).replace("’", "'").replace("‘", "'")


def is_relevant(hit: SearchHit, expected: list[dict]) -> bool:
    """Chunk, beklenen kaynaklardan birine mi ait? (belge adı + maddedeki ayırt edici ifade)"""
    title = norm(hit.meta.get("belge_adi"))
    body = norm(hit.text)
    for exp in expected:
        if norm(exp["belge"]) not in title:
            continue
        if exp.get("anahtar") and norm(exp["anahtar"]) not in body:
            continue
        return True
    return False


def first_relevant_rank(hits: list[SearchHit], expected: list[dict], k: int = 10) -> int | None:
    for rank, hit in enumerate(hits[:k], start=1):
        if is_relevant(hit, expected):
            return rank
    return None


def summarize_ranks(name: str, ranks: list[int | None], extra: dict | None = None) -> dict:
    n = len(ranks)
    return {
        "config": name,
        "hit@1": round(sum(1 for r in ranks if r == 1) / n, 4),
        "hit@5": round(sum(1 for r in ranks if r is not None and r <= 5) / n, 4),
        "mrr@10": round(sum(1 / r for r in ranks if r is not None) / n, 4),
        "n": n,
        **(extra or {}),
    }


def load_test_set() -> list[dict]:
    data = json.loads((EVAL_DIR / "test_set.json").read_text(encoding="utf-8"))
    return data["sorular"]


def check_test_set(questions: list[dict]) -> list[str]:
    """Her beklenen kaynağın 'anahtar' ifadesinin indeksteki gerçek belge metninde geçtiğini doğrular."""
    problems = []
    with session_scope() as db:
        rows = db.execute(select(Document.title, Chunk.text).join(Chunk, Chunk.document_id == Document.id)
                          .where(Document.status == DocStatus.AKTIF.value)).all()
    corpus = [(norm(title), norm(text)) for title, text in rows]
    for q in questions:
        for exp in q.get("beklenen_kaynaklar", []):
            belge, anahtar = norm(exp["belge"]), norm(exp.get("anahtar"))
            if not any(belge in t and (not anahtar or anahtar in body) for t, body in corpus):
                problems.append(f"{q['id']}: '{exp['belge']}' belgesinde '{exp.get('anahtar')}' bulunamadı")
    return problems


# ---------------------------------------------------------------------------- deney indeksleri
@dataclass
class ExperimentIndex:
    name: str
    searcher: HybridSearcher
    n_chunks: int


def load_corpus() -> list[dict]:
    """Aktif belgelerin çıkarılmış metinleri (data/raw/text/*.json) — tüm deneyler aynı metinleri kullanır."""
    settings = get_settings()
    text_dir = settings.raw_dir / "text"
    with session_scope() as db:
        docs = {d.id: d for d in db.scalars(select(Document).where(Document.status == DocStatus.AKTIF.value))}
        meta = {d.id: (d.title, d.source_type, d.tier, d.url, d.published_at, d.wp_modified) for d in docs.values()}
    corpus = []
    for path in sorted(text_dir.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        doc_id = data.get("document_id")
        if doc_id not in meta:
            continue
        title, source_type, tier, url, published, modified = meta[doc_id]
        corpus.append({
            "document_id": doc_id, "title": title, "source_type": source_type, "tier": tier, "url": url,
            "published_at": format_tr_date(published) if published else None,
            "updated_at": format_tr_date(modified) if modified else None,
            "pages": [(p, t) for p, t in data["pages"]],
        })
    return corpus


def build_experiment_index(name: str, corpus: list[dict], embedder, strategy: str, token_counter) -> ExperimentIndex:
    settings = get_settings()
    chunker = LegalChunker(token_counter=token_counter, chunk_size=settings.chunk_size_tokens,
                           chunk_overlap=settings.chunk_overlap_tokens,
                           article_max_tokens=settings.article_max_tokens, strategy=strategy)
    items: list[tuple[str, str, dict]] = []
    for doc in corpus:
        chunks = chunker.chunk(ChunkerInput(title=doc["title"], source_type=doc["source_type"], url=doc["url"],
                                            tier=doc["tier"], pages=doc["pages"], published_at=doc["published_at"],
                                            updated_at=doc["updated_at"]))
        for i, chunk in enumerate(chunks):
            items.append((f"{doc['document_id']}:{i}", chunk.text, {**chunk.meta, "document_id": doc["document_id"]}))
    store = VectorStore(settings.resolved_data_dir / "eval_chroma", collection_name_for(name, prefix="eval"))
    store.reset()
    started = time.time()
    batch = 64
    for start in range(0, len(items), batch):
        part = items[start:start + batch]
        store.upsert([i[0] for i in part], embedder.embed_documents([i[1] for i in part]),
                     [i[1] for i in part], [i[2] for i in part])
    bm25 = BM25Store()
    bm25.add(items)
    logger.info("deney indeksi kuruldu", extra={"index": name, "chunks": len(items),
                                                "seconds": round(time.time() - started, 1)})
    return ExperimentIndex(name, HybridSearcher(embedder, store, bm25, rrf_k=settings.rrf_k), len(items))


def make_search_fn(searcher: HybridSearcher, mode: str, reranker=None):
    """Bir arama yapılandırmasını (vektör/BM25/hibrit/hibrit+reranker) soru -> sonuç fonksiyonuna çevirir."""
    rewriter = QueryRewriter(None, enabled=False)  # deneylerde deterministik sözlük genişletmesi

    def search(question: str) -> list[SearchHit]:
        rw: RewriteResult = asyncio.run(rewriter.rewrite(question))
        if mode in ("vector", "bm25", "hybrid"):
            return searcher.search(rw.semantic_query, bm25_query=rw.search_query, vector_k=20, bm25_k=20, mode=mode)[:10]
        hits = searcher.search(rw.semantic_query, bm25_query=rw.search_query, vector_k=20, bm25_k=20, mode="hybrid")[:20]
        hits = reranker.rerank(rw.rerank_query, hits)
        return apply_source_priority(hits, rw.rerank_query)[:10]

    return search


def run_retrieval(name: str, search_fn, answerable: list[dict], per_question: list[dict], extra: dict | None = None) -> dict:
    ranks = []
    for q in answerable:
        hits = search_fn(q["soru"])
        rank = first_relevant_rank(hits, q["beklenen_kaynaklar"])
        ranks.append(rank)
        per_question.append({"config": name, "id": q["id"], "soru": q["soru"], "rank": rank or ""})
    summary = summarize_ranks(name, ranks, extra)
    logger.info("retrieval", extra=summary)
    return summary


# ---------------------------------------------------------------------------- RAGAS
def run_answers(container: ServiceContainer, questions: list[dict]) -> list[dict]:
    """Tam hat (LLM dahil) ile cevap üretir.

    Tüm sorular tek bir olay döngüsünde sorulur: LLM istemcilerinin async HTTP bağlantıları oluşturuldukları
    döngüye bağlıdır; her soru için ayrı `asyncio.run` ikinci sorudan itibaren "Event loop is closed" hatası verir.
    """
    pipeline = container.get_pipeline()

    async def answer_all() -> list[dict]:
        rows = []
        for q in questions:
            started = time.time()
            result = await pipeline.answer(q["soru"])
            answer = result["answer"]
            refused = any(m in answer.lower() for m in REFUSAL_MARKERS) or not result["sources"]
            rows.append({
                "id": q["id"], "soru": q["soru"], "cevaplanabilir": q["cevaplanabilir"], "cevap": answer,
                "reddetti": refused, "provider": result["done"].get("provider"),
                "sure_sn": round(time.time() - started, 2), "kaynak_sayisi": len(result["sources"]),
                "baglamlar": [s["text"] for s in result["sources"]], "beklenen_cevap": q.get("beklenen_cevap"),
            })
            logger.info("cevap üretildi", extra={"id": q["id"], "refused": refused, "seconds": rows[-1]["sure_sn"],
                                                 "provider": rows[-1]["provider"]})
        return rows

    return asyncio.run(answer_all())


def summarize_answers(summary: dict, answer_rows: list[dict], provider: str) -> None:
    """LLM cevaplarındaki reddetme oranlarını ve ortalama süreyi özete ekler."""
    answerable = [r for r in answer_rows if r["cevaplanabilir"]]
    unanswerable = [r for r in answer_rows if not r["cevaplanabilir"]]
    summary["refusal"]["llm_dogru_reddetme_orani"] = round(
        sum(1 for r in unanswerable if r["reddetti"]) / max(len(unanswerable), 1), 4)
    summary["refusal"]["llm_yanlis_reddetme_orani"] = round(
        sum(1 for r in answerable if r["reddetti"]) / max(len(answerable), 1), 4)
    summary["answers"] = {"n": len(answer_rows), "provider": provider, "cevaplanabilir": len(answerable),
                          "llm_ile": sum(1 for r in answerable if r["provider"] == provider),
                          "ortalama_sure_sn": round(statistics.mean(r["sure_sn"] for r in answerable), 2)}


def add_ragas(summary: dict, container: ServiceContainer, answer_rows: list[dict], workers: int) -> None:
    """RAGAS'ı çalıştırır; sonuçları özete, ragas.csv'ye ve ragas.png'ye yazar (hata diğer sonuçları engellemez)."""
    try:
        ragas_summary, per_sample = run_ragas(container, answer_rows, workers)
        summary["ragas"] = {**ragas_summary, "judge_llm": container.get_llm().label,
                            "n": sum(1 for r in answer_rows if r["cevaplanabilir"])}
        write_csv(RESULTS_DIR / "ragas.csv", per_sample)
        ragas_chart(RESULTS_DIR / "ragas.png", summary["ragas"])
    except Exception as exc:  # RAGAS hatası diğer sonuçları engellemesin
        logger.exception("RAGAS başarısız")
        summary["ragas"] = {"error": f"{type(exc).__name__}: {exc}"}


def run_ragas(container: ServiceContainer, answer_rows: list[dict], workers: int = 2) -> tuple[dict, list[dict]]:
    from eval import ragas_compat

    ragas_compat.install()
    from ragas import EvaluationDataset, RunConfig, SingleTurnSample, evaluate
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from ragas.llms import LangchainLLMWrapper
    from ragas.metrics import answer_relevancy, context_precision, context_recall, faithfulness

    llm = container.get_llm()
    # RAGAS kendi olay döngüsünü açar; cevap üretiminde kullanılan (başka döngüye bağlı) istemci yerine yeni örnek
    judge = llm.new_langchain()
    if llm.name == "ollama":
        # RAGAS istemleri (tüm bağlamlar + örnekler) 8K token'ı aşabiliyor; kırpılan istem baştaki talimatı kaybeder.
        # Uzun cevaplarda NLI çıktısı (ifade başına gerekçe) cevap üretimi sınırını aşar; yarım JSON ayrıştırılamaz.
        judge.num_ctx = max(judge.num_ctx or 0, RAGAS_JUDGE_NUM_CTX)
        judge.num_predict = max(judge.num_predict or 0, RAGAS_JUDGE_MAX_TOKENS)
        # Küçük yerel model JSON yapısını bozmasın: çıktı her istemin şemasına kısıtlanır.
        ragas_llm = ragas_compat.schema_constrained_llm(judge)
    else:
        ragas_llm = LangchainLLMWrapper(judge)
    relevancy = answer_relevancy
    if llm.name == "gemini":
        # Gemini tek istekte birden çok aday (n > 1) üretmiyor; answer_relevancy varsayılan olarak 3 soru üretir.
        from ragas.metrics import AnswerRelevancy

        relevancy = AnswerRelevancy(strictness=1)
    rows = [r for r in answer_rows if r["cevaplanabilir"]]
    samples = [
        SingleTurnSample(user_input=r["soru"], response=r["cevap"], retrieved_contexts=r["baglamlar"] or [""],
                         reference=r["beklenen_cevap"])
        for r in rows
    ]
    dataset = EvaluationDataset(samples=samples)
    result = evaluate(
        dataset,
        metrics=[faithfulness, relevancy, context_precision, context_recall],
        llm=ragas_llm,
        embeddings=LangchainEmbeddingsWrapper(as_langchain_embeddings(container.get_embedder())),
        run_config=RunConfig(timeout=300, max_workers=workers, max_retries=2),
        show_progress=True,
        raise_exceptions=False,
    )
    frame = result.to_pandas()
    metrics = ["faithfulness", "answer_relevancy", "context_precision", "context_recall"]
    summary = {}
    for m in metrics:
        values = [float(v) for v in frame[m].tolist() if v == v]  # NaN olmayanlar
        summary[m] = {"mean": round(statistics.mean(values), 4) if values else None, "n": len(values)}
    per_sample = [{"id": r["id"], "provider": r["provider"], **rec}
                  for r, rec in zip(rows, frame[["user_input"] + metrics].to_dict(orient="records"))]
    return summary, per_sample


# ---------------------------------------------------------------------------- çıktı
def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def bar_chart(path: Path, title: str, subtitle: str, rows: list[dict], label_key: str = "label") -> None:
    """Yatay gruplanmış çubuk grafik: yapılandırmalar × (Hit@1, Hit@5, MRR@10)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    metrics = [("hit@1", "Hit@1"), ("hit@5", "Hit@5"), ("mrr@10", "MRR@10")]
    labels = [r[label_key] for r in rows]
    n, m = len(rows), len(metrics)
    bar_h = 0.8 / m
    fig_h = 1.2 + n * 0.9
    fig, ax = plt.subplots(figsize=(8.6, fig_h), dpi=150)
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)
    for j, (key, name) in enumerate(metrics):
        ys = [i + (j - (m - 1) / 2) * bar_h for i in range(n)]
        values = [r[key] for r in rows]
        ax.barh(ys, values, height=bar_h, color=SERIES[j], edgecolor=SURFACE, linewidth=2, label=name, zorder=3)
        for y, v in zip(ys, values):
            ax.text(v + 0.012, y, f"{v:.2f}", va="center", ha="left", fontsize=8, color=INK_2, zorder=4)
    ax.set_yticks(range(n))
    ax.set_yticklabels(labels, fontsize=9, color=INK)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.08)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#c3c2b7")
    ax.tick_params(axis="x", colors=MUTED, labelsize=8)
    ax.tick_params(axis="y", length=0)
    # Başlık, alt başlık ve gösterge şeklin soluna hizalı
    top = 1 - 0.95 / fig_h
    fig.suptitle(title, x=0.015, y=1 - 0.12 / fig_h, ha="left", va="top", fontsize=12, fontweight="bold", color=INK)
    fig.text(0.015, 1 - 0.42 / fig_h, subtitle, ha="left", va="top", fontsize=9, color=INK_2)
    handles, legend_labels = ax.get_legend_handles_labels()
    fig.legend(handles, legend_labels, loc="upper left", bbox_to_anchor=(0.008, 1 - 0.62 / fig_h), ncol=3,
               frameon=False, fontsize=8.5, labelcolor=INK_2, handlelength=1.2)
    fig.tight_layout(rect=(0, 0, 1, top))
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def ragas_chart(path: Path, summary: dict) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    names = RAGAS_NAMES
    keys = [k for k in names if summary.get(k, {}).get("mean") is not None]
    values = [summary[k]["mean"] for k in keys]
    fig, ax = plt.subplots(figsize=(8.6, 3.2), dpi=150)
    fig.patch.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)
    ax.barh(range(len(keys)), values, height=0.55, color=SERIES[0], edgecolor=SURFACE, linewidth=2, zorder=3)
    for i, v in enumerate(values):
        ax.text(v + 0.012, i, f"{v:.2f}", va="center", fontsize=8.5, color=INK_2)
    ax.set_yticks(range(len(keys)))
    ax.set_yticklabels([names[k] for k in keys], fontsize=9, color=INK)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.08)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8, zorder=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#c3c2b7")
    ax.tick_params(axis="x", colors=MUTED, labelsize=8)
    ax.tick_params(axis="y", length=0)
    fig.suptitle("RAGAS metrikleri (ana sistem)", x=0.02, y=0.97, ha="left", fontsize=12, fontweight="bold", color=INK)
    if summary.get("judge_llm"):
        fig.text(0.02, 0.86, f"Yargıç LLM: {summary['judge_llm']} · {summary.get('n', '?')} cevaplanabilir soru",
                 ha="left", va="top", fontsize=9, color=INK_2)
    fig.tight_layout(rect=(0, 0, 1, 0.84))
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def md_table(rows: list[dict], columns: list[tuple[str, str]]) -> str:
    head = "| " + " | ".join(title for _, title in columns) + " |"
    sep = "|" + "|".join("---" for _ in columns) + "|"
    body = []
    for r in rows:
        cells = []
        for key, _ in columns:
            value = r.get(key, "")
            cells.append(f"{value:.3f}" if isinstance(value, float) else str(value))
        body.append("| " + " | ".join(cells) + " |")
    return "\n".join([head, sep, *body])


# ---------------------------------------------------------------------------- ana akış
def main() -> int:
    parser = argparse.ArgumentParser(description="AREL Asistan değerlendirmesi")
    parser.add_argument("--ragas", action="store_true", help="LLM ile cevap üret ve RAGAS metriklerini hesapla")
    parser.add_argument("--answers", action="store_true",
                        help="LLM ile cevap üret ve kaydet, RAGAS puanlamasını atla (sonra --ragas-only)")
    parser.add_argument("--ragas-limit", type=int, default=0, help="RAGAS için en fazla N cevaplanabilir soru")
    parser.add_argument("--ragas-only", action="store_true",
                        help="yalnızca RAGAS: kaydedilmiş cevapları (results/cevaplar.json) yeniden puanla")
    parser.add_argument("--ragas-workers", type=int, default=2,
                        help="RAGAS eşzamanlı LLM çağrısı (yerel Ollama için 1 önerilir)")
    parser.add_argument("--skip-experiments", action="store_true", help="karşılaştırmalı deneyleri atla")
    parser.add_argument("--charts-only", action="store_true", help="grafikleri ve raporu summary.json'dan yeniden üret")
    args = parser.parse_args()

    if args.charts_only:
        summary = json.loads((RESULTS_DIR / "summary.json").read_text(encoding="utf-8"))
        render_charts(summary)
        write_markdown(summary)
        print("Grafikler ve results.md yeniden üretildi.")
        return 0

    settings = get_settings()
    setup_logging("INFO", json_logs=False)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    if args.ragas_only:
        # İndekse ve veritabanına dokunmaz (yalnızca embedding modeli ve LLM): API çalışırken de kullanılabilir.
        summary = json.loads((RESULTS_DIR / "summary.json").read_text(encoding="utf-8"))
        answer_rows = json.loads((RESULTS_DIR / "cevaplar.json").read_text(encoding="utf-8"))
        add_ragas(summary, ServiceContainer(settings), answer_rows, args.ragas_workers)
        (RESULTS_DIR / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        write_markdown(summary)
        print((RESULTS_DIR / "results.md").read_text(encoding="utf-8"))
        return 0 if "error" not in summary.get("ragas", {}) else 1

    configure_engine(path=settings.sqlite_path)
    init_db()

    questions = load_test_set()
    answerable = [q for q in questions if q["cevaplanabilir"]]
    unanswerable = [q for q in questions if not q["cevaplanabilir"]]
    problems = check_test_set(questions)
    if problems:
        print("Test seti doğrulaması BAŞARISIZ (beklenen ifade belgelerde yok):\n  " + "\n  ".join(problems))
        return 2
    logger.info("test seti doğrulandı", extra={"cevaplanabilir": len(answerable), "cevapsiz": len(unanswerable)})

    container = ServiceContainer(settings)
    container.warmup()
    reranker = container.get_reranker()
    per_question: list[dict] = []
    summary: dict = {
        "generated_at": utcnow().isoformat() + "Z",
        "test_set": {"toplam": len(questions), "cevaplanabilir": len(answerable), "cevapsiz": len(unanswerable)},
        "settings": {"embedding_model": settings.embedding_model, "reranker_model": settings.reranker_model,
                     "llm": container.get_llm().label, "no_answer_threshold": settings.no_answer_threshold,
                     "chunk_size_tokens": settings.chunk_size_tokens, "article_max_tokens": settings.article_max_tokens},
    }

    # ---- 1) Ana sistem (üretim indeksi, hibrit + reranker, madde bazlı)
    pipeline = container.get_pipeline()
    main_ranks, gate = [], []
    for q in questions:
        # rewrite=False: LLM'siz, deterministik sözlük genişletmesi (deneylerle aynı ön işleme)
        result = asyncio.run(pipeline.retrieve(q["soru"], rewrite=False, top_k=10))
        answerable_gate = pipeline.is_answerable(result)
        gate.append({"id": q["id"], "cevaplanabilir": q["cevaplanabilir"], "kapi_cevaplanabilir": answerable_gate,
                     "top_score": round(result.top_score or 0.0, 4)})
        if q["cevaplanabilir"]:
            rank = first_relevant_rank(result.hits, q["beklenen_kaynaklar"], k=10)
            main_ranks.append(rank)
            per_question.append({"config": "ana_sistem", "id": q["id"], "soru": q["soru"], "rank": rank or ""})
    main = summarize_ranks("Ana sistem (madde bazlı + hibrit + reranker)", main_ranks)
    correct_refusals = sum(1 for g in gate if not g["cevaplanabilir"] and not g["kapi_cevaplanabilir"])
    false_refusals = sum(1 for g in gate if g["cevaplanabilir"] and not g["kapi_cevaplanabilir"])
    answerable_scores = [g["top_score"] for g in gate if g["cevaplanabilir"]]
    unanswerable_scores = [g["top_score"] for g in gate if not g["cevaplanabilir"]]
    summary["main"] = main
    summary["refusal"] = {
        "dogru_reddetme_orani": round(correct_refusals / max(len(unanswerable), 1), 4),
        "yanlis_reddetme_orani": round(false_refusals / max(len(answerable), 1), 4),
        "cevapsiz_soru": len(unanswerable),
        "min_cevaplanabilir_skor": min(answerable_scores) if answerable_scores else None,
        "max_cevapsiz_skor": max(unanswerable_scores) if unanswerable_scores else None,
        "esik": settings.no_answer_threshold,
    }
    write_csv(RESULTS_DIR / "reddetme_kapisi.csv", gate)

    # ---- 2) Karşılaştırmalı deneyler
    experiments: dict[str, list[dict]] = {}
    if not args.skip_experiments:
        corpus = load_corpus()
        e5 = container.get_embedder()
        legal = build_experiment_index("legal_e5", corpus, e5, "legal", e5.count_tokens)
        fixed = build_experiment_index("fixed_e5", corpus, e5, "fixed", e5.count_tokens)
        # (a) parçalama stratejisi — hibrit + reranker ile
        experiments["a_parcalama"] = [
            {**run_retrieval("fixed+hybrid_rerank", make_search_fn(fixed.searcher, "hybrid_rerank", reranker),
                             answerable, per_question, {"chunks": fixed.n_chunks}), "label": "Sabit boyutlu (800/120 token)"},
            {**run_retrieval("legal+hybrid_rerank", make_search_fn(legal.searcher, "hybrid_rerank", reranker),
                             answerable, per_question, {"chunks": legal.n_chunks}), "label": "Madde bazlı (mevzuata duyarlı)"},
        ]
        # (b) arama yöntemi — madde bazlı indeks üzerinde
        experiments["b_arama"] = [
            {**run_retrieval(f"legal+{mode}", make_search_fn(legal.searcher, mode, reranker), answerable, per_question),
             "label": label}
            for mode, label in (("vector", "Yalnızca vektör"), ("bm25", "Yalnızca BM25"),
                                ("hybrid", "Hibrit (vektör + BM25, RRF)"), ("hybrid_rerank", "Hibrit + reranker"))
        ]
        # (c) embedding modeli
        e5_vector = next(r for r in experiments["b_arama"] if r["config"] == "legal+vector")
        e5_full = next(r for r in experiments["b_arama"] if r["config"] == "legal+hybrid_rerank")
        bge = SentenceTransformerEmbedder(SECOND_EMBEDDING_MODEL, device=settings.embedding_device,
                                          batch_size=settings.embedding_batch_size, max_seq_length=1024)
        legal_bge = build_experiment_index("legal_bge_m3", corpus, bge, "legal", e5.count_tokens)
        experiments["c_embedding"] = [
            {**e5_vector, "label": "multilingual-e5-large · vektör"},
            {**run_retrieval("bge-m3+vector", make_search_fn(legal_bge.searcher, "vector"), answerable, per_question),
             "label": "bge-m3 · vektör"},
            {**e5_full, "label": "multilingual-e5-large · hibrit+reranker"},
            {**run_retrieval("bge-m3+hybrid_rerank", make_search_fn(legal_bge.searcher, "hybrid_rerank", reranker),
                             answerable, per_question), "label": "bge-m3 · hibrit+reranker"},
        ]
        del bge, legal_bge
        gc.collect()
        try:
            import torch

            torch.cuda.empty_cache()
        except Exception:  # pragma: no cover
            pass
        summary["experiments"] = experiments
        render_charts(summary)
        flat = [{"deney": key, **{k: v for k, v in row.items() if k != "label"}, "etiket": row["label"]}
                for key, rows in experiments.items() for row in rows]
        write_csv(RESULTS_DIR / "karsilastirma.csv", flat)
    write_csv(RESULTS_DIR / "soru_bazinda.csv", per_question)

    # ---- 3) LLM ile cevap üretimi + RAGAS
    if args.ragas or args.answers:
        selected = answerable[: args.ragas_limit] if args.ragas_limit else answerable
        answer_rows = run_answers(container, selected + unanswerable)
        write_csv(RESULTS_DIR / "cevaplar.csv", [{k: v for k, v in r.items() if k != "baglamlar"} for r in answer_rows])
        # Bağlamlarla birlikte saklanır: RAGAS yarıda kalırsa --ragas-only ile cevaplar yeniden üretilmeden tekrarlanır
        (RESULTS_DIR / "cevaplar.json").write_text(json.dumps(answer_rows, ensure_ascii=False, indent=1),
                                                   encoding="utf-8")
        summarize_answers(summary, answer_rows, container.get_llm().label)
        (RESULTS_DIR / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.ragas:
            add_ragas(summary, container, answer_rows, args.ragas_workers)

    # ---- 4) Markdown rapor + özet
    (RESULTS_DIR / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(summary)
    print((RESULTS_DIR / "results.md").read_text(encoding="utf-8"))
    return 0


def render_charts(summary: dict) -> None:
    n = summary["test_set"]["cevaplanabilir"]
    experiments = summary.get("experiments", {})
    if "a_parcalama" in experiments:
        bar_chart(RESULTS_DIR / "deney_a_parcalama.png", "Deney (a): Parçalama stratejisi",
                  f"Hibrit + reranker, e5-large · {n} cevaplanabilir soru", experiments["a_parcalama"])
    if "b_arama" in experiments:
        bar_chart(RESULTS_DIR / "deney_b_arama.png", "Deney (b): Arama yöntemi",
                  f"Madde bazlı parçalama, e5-large · {n} cevaplanabilir soru", experiments["b_arama"])
    if "c_embedding" in experiments:
        bar_chart(RESULTS_DIR / "deney_c_embedding.png", "Deney (c): Embedding modeli",
                  f"Madde bazlı parçalama · {n} cevaplanabilir soru", experiments["c_embedding"])
    ragas = summary.get("ragas")
    if ragas and "error" not in ragas:
        ragas_chart(RESULTS_DIR / "ragas.png", ragas)


def write_markdown(summary: dict) -> None:
    cols = [("label", "Yapılandırma"), ("hit@1", "Hit@1"), ("hit@5", "Hit@5"), ("mrr@10", "MRR@10")]
    lines = [
        "# Değerlendirme sonuçları",
        "",
        f"Oluşturulma: {summary['generated_at']} · Test seti: {summary['test_set']['cevaplanabilir']} cevaplanabilir + "
        f"{summary['test_set']['cevapsiz']} cevapsız soru · LLM: {summary['settings']['llm']}",
        "",
        "## Ana sistem",
        "",
        md_table([{**summary["main"], "label": summary["main"]["config"]}], cols),
        "",
        "## Cevapsız sorularda reddetme",
        "",
        md_table([{
            "a": f"%{100 * summary['refusal']['dogru_reddetme_orani']:.0f}",
            "b": f"%{100 * summary['refusal']['yanlis_reddetme_orani']:.0f}",
            "c": summary["refusal"]["esik"],
            "d": summary["refusal"]["max_cevapsiz_skor"],
            "e": summary["refusal"]["min_cevaplanabilir_skor"],
        }], [("a", "Doğru reddetme (eşik kapısı)"), ("b", "Gereksiz reddetme"), ("c", "Eşik"),
             ("d", "En yüksek cevapsız skoru"), ("e", "En düşük cevaplanabilir skoru")]),
    ]
    if "llm_dogru_reddetme_orani" in summary["refusal"]:
        lines += ["", f"LLM cevaplarında doğru reddetme: %{100 * summary['refusal']['llm_dogru_reddetme_orani']:.0f} · "
                      f"gereksiz reddetme: %{100 * summary['refusal']['llm_yanlis_reddetme_orani']:.0f}"]
    if "answers" in summary:
        answers = summary["answers"]
        fallback = answers["cevaplanabilir"] - answers["llm_ile"]
        note = f" ({fallback} cevap LLM hatası nedeniyle alıntı modunda)" if fallback else ""
        lines += ["", f"Cevaplanabilir sorularda LLM ({answers['provider']}) ile üretilen cevap: "
                      f"{answers['llm_ile']}/{answers['cevaplanabilir']}{note} · "
                      f"ortalama süre {answers['ortalama_sure_sn']} sn (arama + yeniden sıralama + üretim)"]
    titles = {"a_parcalama": "Deney (a): Sabit boyutlu vs madde bazlı parçalama (hibrit + reranker)",
              "b_arama": "Deney (b): Arama yöntemi (madde bazlı indeks)",
              "c_embedding": "Deney (c): Embedding modeli (madde bazlı indeks)"}
    for key, rows in summary.get("experiments", {}).items():
        extra_cols = cols + ([("chunks", "Chunk sayısı")] if key == "a_parcalama" else [])
        lines += ["", f"## {titles[key]}", "", md_table(rows, extra_cols)]
    ragas = summary.get("ragas")
    if ragas and "error" not in ragas:
        rows = [{"m": RAGAS_NAMES.get(k, k), "v": v["mean"], "n": f"{v['n']}/{ragas.get('n', '?')}"}
                for k, v in ragas.items() if isinstance(v, dict) and "mean" in v]
        lines += ["", f"## RAGAS (yargıç LLM: {ragas.get('judge_llm')})", "",
                  md_table(rows, [("m", "Metrik"), ("v", "Ortalama"), ("n", "Geçerli örnek")])]
    elif ragas:
        lines += ["", f"RAGAS çalıştırılamadı: {ragas['error']}"]
    lines += ["", "_Hit@k: beklenen kaynak ilk k sonuçta mı · MRR@10: ilk doğru sonucun sırasının tersinin ortalaması._"]
    (RESULTS_DIR / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
