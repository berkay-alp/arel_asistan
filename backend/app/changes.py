"""Belge değişikliklerinin madde bazlı farkı ve öğrenciler için sade dilli özeti.

Bir belge güncellendiğinde (tarama veya değişiklik simülasyonu) eski ve yeni parçalar okunabilir bölümlere
çevrilir (`app.library.build_sections`) ve karşılaştırılır: eklenen ve kaldırılan maddeler, değişen maddelerde
önceki ve yeni cümleler. Fark önce kural tabanlı kısa bir metinle özetlenir ("Madde 25 değişti; Madde 54 eklendi").
Tarama bittikten sonra LLM bunu sade bir özete çevirir ("Madde 25: teorik derslerde devam şartı %70'ten %60'a
indi"); ücretsiz kotayı korumak için çalıştırma başına en fazla birkaç belge, başarısız olursa birkaç kez yeniden
denenir, sonunda kural tabanlı özet kalır.
"""

from __future__ import annotations

import asyncio
import difflib
import logging
import re
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ChangeLog, ChangeSummary, Chunk, Document
from app.db.session import session_scope
from app.library import LIBRARY_TYPES, Section, build_sections
from app.llm.base import ChatMessage, LLMProvider
from app.llm.prompts import short_title
from app.utils.dates import iso_z, utcnow

logger = logging.getLogger(__name__)

SUMMARY_TYPES = set(LIBRARY_TYPES)  # duyurular ve sayfalar özetlenmez
MAX_CHANGES_PER_SECTION = 3
SNIPPET_CHARS = 280
MAX_PROMPT_CHARS = 5000
MAX_ATTEMPTS = 3
SUMMARIES_PER_RUN = 5

_UNIT_SPLIT = re.compile(r"(?<=[.;:])\s+|\n+|\s+(?=\(\d+\)\s)")  # cümle, satır ve fıkra sınırları

CHANGE_SUMMARY_PROMPT = """Aşağıda İstanbul Arel Üniversitesi'nin "{title}" belgesinde yapılan değişiklikler var.
Öğrencilere yönelik, sade ve kısa bir Türkçe özet yaz:
- En fazla 3 satır; her satır "- " ile başlasın, tek cümle olsun ve ilgili maddeyle başlasın (ör. "- Madde 25: ...").
- Yalnızca aşağıdaki farklara dayan; tahmin yürütme, yorum ekleme.
- Bir sayı, oran, süre veya tarih değiştiyse eski ve yeni değeri yaz (ör. "%70'ten %60'a").
- Değişiklik test amaçlı bir eklemeyse bunu açıkça söyle.

Değişiklikler:
{changes}

Özet:"""


@dataclass(frozen=True)
class ChunkSnapshot:
    """Silinmeden önce okunan parça (yeni parçalarla karşılaştırmak için)."""

    id: str
    position: int
    text: str
    meta: dict


def snapshot(chunks: list[Chunk]) -> list[ChunkSnapshot]:
    return [ChunkSnapshot(c.id, c.position, c.text, dict(c.meta or {})) for c in chunks]


def _units(text: str) -> list[str]:
    return [" ".join(part.split()) for part in _UNIT_SPLIT.split(text) if part and part.strip()]


def _clip(text: str, limit: int = SNIPPET_CHARS) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _sentence_changes(old_text: str, new_text: str) -> list[dict]:
    """Değişen cümle/fıkra grupları: [{"before": ..., "after": ...}] (eklemede before, silmede after boş)."""
    old_units, new_units = _units(old_text), _units(new_text)
    matcher = difflib.SequenceMatcher(a=old_units, b=new_units, autojunk=False)
    out: list[dict] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        out.append({"before": _clip(" ".join(old_units[i1:i2])) or None,
                    "after": _clip(" ".join(new_units[j1:j2])) or None})
        if len(out) == MAX_CHANGES_PER_SECTION:
            break
    return out


def section_label(section: Section) -> str:
    if section.kind == "madde" and section.number:
        special = re.match(r"^(Geçici|Ek)\s+(.+)$", section.number, re.IGNORECASE)
        return f"{special.group(1)} Madde {special.group(2)}" if special else f"Madde {section.number}"
    return section.title


def _entry(section: Section, **extra) -> dict:
    return {"key": section.key, "label": section_label(section), "title": section.title if section.kind == "madde" else "",
            **extra}


def _same(a: str, b: str) -> bool:
    return " ".join(a.split()) == " ".join(b.split())


def compute_diff(old_chunks, new_chunks) -> dict:
    """Eski ve yeni parçalardan madde bazlı fark: {"added": [...], "removed": [...], "modified": [...]}."""
    old_sections, new_sections = build_sections(list(old_chunks)), build_sections(list(new_chunks))
    added: list[dict] = []
    removed: list[dict] = []
    modified: list[dict] = []
    if any(s.kind == "madde" for s in old_sections + new_sections):
        old_map = {s.key: s for s in old_sections}
        new_map = {s.key: s for s in new_sections}
        for key, section in new_map.items():
            text = section.to_dict()["text"]
            if key not in old_map:
                added.append(_entry(section, text=_clip(text)))
            elif not _same(old_map[key].to_dict()["text"], text):
                changes = _sentence_changes(old_map[key].to_dict()["text"], text)
                if changes:
                    modified.append(_entry(section, changes=changes))
        removed = [_entry(s, text=_clip(s.to_dict()["text"])) for key, s in old_map.items() if key not in new_map]
    else:
        # Madde yapısı olmayan belgeler (takvim, el kitabı): metnin tamamı satır/cümle düzeyinde karşılaştırılır
        old_text = "\n".join(s.to_dict()["text"] for s in old_sections)
        new_text = "\n".join(s.to_dict()["text"] for s in new_sections)
        changes = _sentence_changes(old_text, new_text)
        if changes:
            modified.append({"key": None, "label": "Metin", "title": "", "changes": changes})
    return {"added": added, "removed": removed, "modified": modified}


def _labels(items: list[dict], limit: int = 4) -> str:
    names = [i["label"] for i in items]
    if len(names) > limit:
        names = names[:limit] + [f"{len(items) - limit} bölüm daha"]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " ve " + names[-1]


def fallback_summary(diff: dict) -> str:
    """LLM'siz kısa özet: hangi maddeler değişti, eklendi, kaldırıldı."""
    parts = []
    if diff.get("modified"):
        parts.append(f"{_labels(diff['modified'])} değişti")
    if diff.get("added"):
        parts.append(f"{_labels(diff['added'])} eklendi")
    if diff.get("removed"):
        parts.append(f"{_labels(diff['removed'])} kaldırıldı")
    if not parts:
        return "Metinde yalnızca biçimsel değişiklik yapıldı."
    text = "; ".join(parts) + "."
    return text[0].upper() + text[1:]


def has_changes(diff: dict) -> bool:
    return bool(diff.get("added") or diff.get("removed") or diff.get("modified"))


def record_change_summary(db: Session, change: ChangeLog, document: Document, old_chunks: list[ChunkSnapshot],
                          new_chunks: list[Chunk], *, simulated: bool = False) -> ChangeSummary | None:
    """Güncellenen belge için farkı ve kural tabanlı özeti kaydeder; LLM özeti sonra (bekliyor durumunda)."""
    if document.source_type not in SUMMARY_TYPES:
        return None
    diff = compute_diff(old_chunks, new_chunks)
    if not has_changes(diff):
        return None
    row = ChangeSummary(change_id=change.id, document_id=document.id, title=document.title,
                        source_type=document.source_type, diff=diff, summary=fallback_summary(diff),
                        status="bekliyor", simulated=simulated)
    db.add(row)
    return row


def _format_changes(diff: dict) -> str:
    lines: list[str] = []
    for item in diff.get("modified", []):
        title = f" ({item['title']})" if item.get("title") else ""
        lines.append(f"{item['label']}{title} — değişti")
        for change in item.get("changes", []):
            if change.get("before"):
                lines.append(f'  Önce: "{change["before"]}"')
            if change.get("after"):
                lines.append(f'  Sonra: "{change["after"]}"')
    for kind, word in (("added", "eklendi"), ("removed", "kaldırıldı")):
        for item in diff.get(kind, []):
            title = f" ({item['title']})" if item.get("title") else ""
            lines.append(f"{item['label']}{title} — {word}")
            lines.append(f'  Metin: "{item.get("text", "")}"')
    return "\n".join(lines)[:MAX_PROMPT_CHARS]


def build_summary_messages(title: str, diff: dict) -> list[ChatMessage]:
    prompt = CHANGE_SUMMARY_PROMPT.format(title=short_title(title), changes=_format_changes(diff))
    return [ChatMessage("user", prompt)]


def clean_summary(text: str) -> str:
    """LLM çıktısını en fazla üç "- " satırına indirger."""
    text = re.sub(r"^\s*özet\s*:\s*", "", text.strip(), flags=re.IGNORECASE)
    lines = [re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if len(line) > 3][:3]
    return "\n".join(f"- {line}" for line in lines)[:900]


async def summarize_pending(llm: LLMProvider, limit: int = SUMMARIES_PER_RUN, timeout: float = 90.0) -> int:
    """Bekleyen değişiklik özetlerini LLM ile sade dile çevirir; özetlenen sayısını döndürür."""
    with session_scope() as db:
        jobs = [(r.id, r.title, r.diff) for r in db.scalars(
            select(ChangeSummary).where(ChangeSummary.status == "bekliyor").order_by(ChangeSummary.id).limit(limit))]
    if not jobs:
        return 0
    usable = not llm.is_extractive and llm.available()[0]
    done = 0
    for summary_id, title, diff in jobs:
        text, error = "", None
        if usable:
            try:
                text = clean_summary(await asyncio.wait_for(llm.agenerate(build_summary_messages(title, diff)), timeout))
            except Exception as exc:  # kota, ağ, zaman aşımı: sonra yeniden denenir
                error = f"{type(exc).__name__}: {str(exc)[:200]}"
        with session_scope() as db:
            row = db.get(ChangeSummary, summary_id)
            if row is None:
                continue
            row.attempts += 1
            if text:
                # Yedek model zincirinde özeti gerçekten yazan model (Gemini kota dolunca yedeğe geçer)
                used = getattr(llm, "last_model", None) or llm.model
                row.summary, row.status, row.model = text, "hazir", f"{llm.name}:{used}"
                done += 1
            elif not usable or row.attempts >= MAX_ATTEMPTS:
                row.status = "otomatik"  # kural tabanlı özet kalır
        if error:
            logger.warning("değişiklik özeti üretilemedi", extra={"summary_id": summary_id, "error": error})
    return done


def summary_dict(row: ChangeSummary) -> dict:
    sections =[{"key": i.get("key"), "label": i["label"], "title": i.get("title", ""), "kind": kind}
                for kind in ("modified", "added", "removed") for i in (row.diff or {}).get(kind, [])]
    return {
        "id": row.id, "change_id": row.change_id, "document_id": row.document_id, "title": row.title,
        "short_title": short_title(row.title), "source_type": row.source_type, "summary": row.summary,
        "status": row.status, "model": row.model, "simulated": row.simulated,
        "created_at": iso_z(row.created_at), "sections": sections[:8],
    }


def recent_summaries(db: Session, days: int = 60, limit: int = 5, document_id: int | None = None) -> list[dict]:
    stmt =select(ChangeSummary).where(ChangeSummary.created_at >= utcnow() - timedelta(days=days))
    if document_id is not None:
        stmt = stmt.where(ChangeSummary.document_id == document_id)
    return [summary_dict(r) for r in db.scalars(stmt.order_by(ChangeSummary.id.desc()).limit(limit))]


def changed_sections(db: Session, document_id: int, days: int = 30) -> dict[str, dict]:
    """Son değişikliklerde değişen/eklenen maddeler (kütüphanede "Değişti" rozeti ve önceki hâli için).

    Bir madde birden çok kez değiştiyse en yeni değişiklik gösterilir.
    """
    rows = db.scalars(select(ChangeSummary).where(ChangeSummary.document_id == document_id,
                                                  ChangeSummary.created_at >= utcnow() - timedelta(days=days))
                      .order_by(ChangeSummary.id.desc()))
    out: dict[str, dict] = {}
    for row in rows:
        for kind in ("modified", "added"):
            for item in (row.diff or {}).get(kind, []):
                key = item.get("key")
                if key and key not in out:
                    out[key] = {"kind": kind, "date": iso_z(row.created_at), "simulated": row.simulated,
                                "changes": item.get("changes", []), "text": item.get("text")}
    return out
