"""Öğrenci araçları (not ortalaması ve devamsızlık hesaplayıcıları) için kurallar.

    GET /api/tools/rules?program=...   harf notu katsayıları, devam şartı, yarıyıl süresi, onur ve mezuniyet
                                       eşikleri; programın yönetmeliğinden okunur, her kural kaynak maddesiyle
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import LEGAL_SOURCE_TYPES, Chunk, DocStatus, Document
from app.db.session import get_db
from app.indexing.types import SearchHit
from app.llm.prompts import short_title
from app.processing.academic_rules import (
    DEFAULT_ATTENDANCE,
    DEFAULT_GRADES,
    DEFAULT_PROGRAM,
    DEFAULT_WEEKS,
    RuleChunk,
    extract_rules,
    find_regulation,
)
from app.retrieval.pipeline import source_payload

router = APIRouter(tags=["araçlar"])

ProgramParam = Literal["onlisans_lisans", "lisansustu", "hazirlik", "tip"]


def _source(chunk: RuleChunk | None) -> dict | None:
    """Kuralın okunduğu madde; arayüz bunu kaynak panelinde açar."""
    if chunk is None:
        return None
    payload = source_payload(SearchHit(chunk_id=chunk.chunk_id, text=chunk.text, meta=chunk.meta, score=1.0), 1)
    payload.pop("scores", None)
    return payload


def build_rules(db: Session, program: str | None) -> dict:
    program = program or DEFAULT_PROGRAM
    titles = db.execute(select(Document.id, Document.title).where(
        Document.status == DocStatus.AKTIF.value, Document.source_type.in_(LEGAL_SOURCE_TYPES))).all()
    doc_id = find_regulation(titles, program)
    doc = db.get(Document, doc_id) if doc_id else None
    chunks = [RuleChunk(c.id, c.text, c.meta or {}) for c in db.scalars(
        select(Chunk).where(Chunk.document_id == doc_id).order_by(Chunk.position))] if doc_id else []
    found = extract_rules(chunks)

    rows = found["grades"]["rows"]
    if rows:
        grades = {"rows": rows, "na_as_ff": found["grades"]["na_as_ff"], "extracted": True,
                  "source": _source(found["grades"]["chunk"])}
    elif program == "hazirlik":
        grades = None  # hazırlıkta harf notu ortalaması yok (modül sistemi)
    else:
        grades = {"rows": [{"letter": letter, "coefficient": coef, "min": low, "max": high}
                           for letter, coef, low, high in DEFAULT_GRADES],
                  "na_as_ff": True, "extracted": False, "source": None}

    attendance = found["attendance"]
    theory, practice = attendance["theory_min_pct"], attendance["practice_min_pct"]
    weeks = found["semester_weeks"]["weeks"]
    honors = found["honors"]
    return {
        "program": program,
        "regulation": {"document_id": doc.id, "title": doc.title, "short_title": short_title(doc.title),
                       "url": doc.url} if doc else None,
        "grades": grades,
        "attendance": {
            "theory_min_pct": theory or DEFAULT_ATTENDANCE[0],
            "practice_min_pct": practice or DEFAULT_ATTENDANCE[1],
            "extracted": bool(theory or practice),
            "source": _source(attendance["chunk"]),
        },
        "semester_weeks": {"weeks": weeks or DEFAULT_WEEKS, "extracted": bool(weeks),
                           "source": _source(found["semester_weeks"]["chunk"])},
        "honors": {"honor": honors.get("honor"), "high_honor": honors.get("high_honor"),
                   "source": _source(honors["chunk"])} if honors.get("chunk") else None,
        "graduation": {"min_gpa": found["graduation"]["min_gpa"], "source": _source(found["graduation"]["chunk"])}
        if found["graduation"]["chunk"] else None,
        "average": {"source": _source(found["average"]["chunk"])} if found["average"]["chunk"] else None,
    }


@router.get("/api/tools/rules")
def rules(program: ProgramParam | None = Query(default=None), db: Session = Depends(get_db)):
    return build_rules(db, program)
