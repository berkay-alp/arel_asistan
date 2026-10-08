"""Açılış ekranı verileri.

    GET /api/home?program=...   son duyurular, akademik takvimden yaklaşan tarihler ve yönetmeliklerdeki son
                                değişikliklerin sade dilli özetleri
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.changes import recent_summaries
from app.db.models import Chunk, DocStatus, Document
from app.db.session import get_db
from app.processing.calendar_events import parse_calendar_events, pick_calendar, upcoming_events
from app.utils.dates import format_tr_date, utcnow

router = APIRouter(tags=["ana ekran"])

ProgramParam = Literal["onlisans_lisans", "lisansustu", "hazirlik", "tip"]


def latest_announcements(db: Session, limit: int = 5) -> list[dict]:
    rows = db.scalars(select(Document).where(Document.source_type == "duyuru",
                                             Document.status == DocStatus.AKTIF.value)
                      .order_by(Document.published_at.desc().nulls_last(), Document.id.desc()).limit(limit)).all()
    return [{"id": d.id, "title": d.title, "url": d.url,
             "date": format_tr_date(d.published_at) if d.published_at else None} for d in rows]


def upcoming_dates(db: Session, program: str | None, limit: int = 5) -> dict:
    calendars = [(d.id, d.title, d.url) for d in db.scalars(
        select(Document).where(Document.source_type == "akademik_takvim", Document.status == DocStatus.AKTIF.value))]
    today = utcnow()
    for candidate_program in dict.fromkeys([program, None]):  # o programın takviminde yaklaşan tarih yoksa genel takvim
        chosen = pick_calendar(calendars, candidate_program)
        if chosen is None:
            continue
        texts = [c.text for c in db.scalars(select(Chunk).where(Chunk.document_id == chosen[0]).order_by(Chunk.position))]
        events = upcoming_events(parse_calendar_events(texts), today, limit)
        if events:
            return {"calendar": chosen[1], "url": chosen[2], "events": events}
    return {"calendar": None, "url": None, "events": []}


@router.get("/api/home")
def home(program: ProgramParam | None = Query(default=None), db: Session = Depends(get_db)):
    return {"announcements": latest_announcements(db), "upcoming": upcoming_dates(db, program),
            "changes": recent_summaries(db, days=60, limit=3)}
