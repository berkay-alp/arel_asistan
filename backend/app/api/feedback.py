"""POST /api/feedback — 👍/👎 ve isteğe bağlı yorum."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import FeedbackRequest
from app.db.models import ChatMessage, Feedback
from app.db.session import get_db

router = APIRouter(tags=["geri bildirim"])


@router.post("/api/feedback")
def submit_feedback(req: FeedbackRequest, db: Session = Depends(get_db)):
    question = answer = None
    session_id = req.oturum_id
    if req.message_id is not None:
        message = db.get(ChatMessage, req.message_id)
        if message is not None:
            answer = message.content
            session_id = session_id or message.session_id
            previous = db.scalar(select(ChatMessage).where(ChatMessage.session_id == message.session_id,
                                                           ChatMessage.id < message.id,
                                                           ChatMessage.role == "user")
                                 .order_by(ChatMessage.id.desc()).limit(1))
            question = previous.content if previous else None
    row = Feedback(message_id=req.message_id, session_id=session_id, rating=req.rating,
                   comment=(req.yorum or "").strip() or None, question=question, answer=answer)
    db.add(row)
    db.commit()
    return {"ok": True, "id": row.id}
