"""POST /api/chat — Server-Sent Events ile akışlı cevap.

Olay sırası:
    session  {"oturum_id": ...}
    meta     {"standalone_query", "search_query", "top_score", "answerable", ...}
    token    {"text": "..."}            (cevap parça parça)
    sources  [ {belge adı, madde/sayfa, url, alıntı, tarih, ...}, ... ]
    suggestions ["takip sorusu", ...]  (varsa)
    done     {"message_id", "provider", "latency_ms", ...}
    error    {"detail": "..."}          (hata durumunda)

`"stream": false` gönderilirse cevap tek bir JSON nesnesi olarak döner.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sse_starlette.sse import EventSourceResponse

from app.api.deps import get_container, rate_limit_chat
from app.api.schemas import ChatRequest
from app.db.models import ChatMessage as ChatRow
from app.db.session import session_scope
from app.llm.base import ChatMessage
from app.services import ServiceContainer

logger = logging.getLogger(__name__)
router = APIRouter(tags=["sohbet"])


def load_history(session_id: str, limit: int) -> list[ChatMessage]:
    """Oturumun son `limit` mesajı (eskiden yeniye).

    Güvenlik filtresinin engellediği soru-cevap çiftleri geçmişe alınmaz: engellenen bir istem sonraki bir takip
    sorusuyla LLM'e taşınamaz.
    """
    with session_scope() as db:
        rows = list(reversed(db.scalars(select(ChatRow).where(ChatRow.session_id == session_id)
                                        .order_by(ChatRow.id.desc()).limit(limit + 4)).all()))
        blocked = {i for i, r in enumerate(rows) if r.role == "assistant" and r.llm_provider == "koruma"}
        blocked |= {i - 1 for i in blocked if i > 0 and rows[i - 1].role == "user"}
        kept = [ChatMessage(r.role, r.content) for i, r in enumerate(rows) if i not in blocked]
        return kept[-limit:]


def save_message(session_id: str, role: str, content: str, **fields) -> int:
    with session_scope() as db:
        row = ChatRow(session_id=session_id, role=role, content=content, **fields)
        db.add(row)
        db.flush()
        return row.id


def save_answer(session_id: str, answer: str, sources: list[dict], meta: dict, done: dict) -> int:
    return save_message(
        session_id, "assistant", answer, standalone_query=meta.get("standalone_query"),
        sources=[{k: v for k, v in s.items() if k != "scores"} for s in sources],
        llm_provider=done.get("provider"), latency_ms=done.get("latency_ms"), top_score=done.get("top_score"),
    )


def _sse(event: str, data) -> dict:
    return {"event": event, "data": json.dumps(data, ensure_ascii=False, default=str)}


@router.post("/api/chat", dependencies=[Depends(rate_limit_chat)])
async def chat(req: ChatRequest, container: ServiceContainer = Depends(get_container)):
    settings = container.settings
    session_id = req.oturum_id or uuid.uuid4().hex
    history = load_history(session_id, settings.history_messages)
    pipeline = await asyncio.to_thread(container.get_pipeline)
    await asyncio.to_thread(container.refresh_if_stale)
    save_message(session_id, "user", req.soru)

    if not req.stream:
        result = await pipeline.answer(req.soru, history, program=req.program)
        message_id = save_answer(session_id, result["answer"], result["sources"], result["meta"], result["done"])
        return {"oturum_id": session_id, "message_id": message_id, "cevap": result["answer"],
                "kaynaklar": result["sources"], "meta": result["meta"],
                "provider": result["done"].get("provider"), "latency_ms": result["done"].get("latency_ms"),
                "oneriler": result.get("suggestions", [])}

    async def event_generator():
        yield _sse("session", {"oturum_id": session_id})
        answer: list[str] = []
        sources: list[dict] = []
        meta: dict = {}
        done: dict = {}
        try:
            async for event in pipeline.answer_stream(req.soru, history, program=req.program):
                kind, data = event["event"], event["data"]
                if kind == "token":
                    answer.append(data["text"])
                elif kind == "replace":  # güvenlik: o ana kadar gönderilen cevap güvenli metinle değişir
                    answer = [data["text"]]
                elif kind == "sources":
                    sources = data
                elif kind == "meta":
                    meta = data
                elif kind == "done":
                    done = data
                    continue  # kayıttan sonra message_id ile birlikte gönderilir
                yield _sse(kind, data)
            message_id = save_answer(session_id, "".join(answer), sources, meta, done)
            yield _sse("done", {**{k: v for k, v in done.items() if k != "answer"},
                                "message_id": message_id, "oturum_id": session_id})
        except asyncio.CancelledError:  # istemci bağlantıyı kapattı
            raise
        except Exception as exc:
            logger.exception("sohbet akışı hatası")
            yield _sse("error", {"detail": f"Cevap üretilirken bir hata oluştu ({type(exc).__name__})."})

    return EventSourceResponse(event_generator(), ping=15, headers={"X-Accel-Buffering": "no"})
