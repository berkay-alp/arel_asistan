"""Sohbet paylaşma: bir sohbetin salt okunur kopyası bağlantı ve QR kodu ile paylaşılır.

    POST /api/share         {"oturum_id": "..."} → {"id", "path", "url", "qr_svg", "expires_at"}
    GET  /api/share/{id}    paylaşılan sohbet (başlık, mesajlar, kaynaklar)

Paylaşım, tarayıcının gönderdiği metinden değil sunucudaki gerçek sohbet kayıtlarından oluşturulur: böylece kimse
asistana söylenmemiş bir cevabı "AREL Asistan böyle dedi" diye paylaşamaz. Oturum kimliği yalnızca sohbetin sahibinde
bulunur (tahmin edilemez); paylaşım kaydında kimliğin kendisi değil özeti tutulur. Bağlantılar 90 gün geçerlidir.
Aynı sohbet yeni mesaj eklenmeden yeniden paylaşılırsa aynı bağlantı döner.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_container, rate_limit_chat
from app.db.models import ChatMessage, SharedChat
from app.db.session import get_db
from app.lan import local_ipv4_addresses, qr_svg
from app.services import ServiceContainer
from app.utils.dates import iso_z, utcnow

router = APIRouter(tags=["paylaşım"])

SHARE_DAYS = 90
MAX_MESSAGES = 60
SOURCE_FIELDS = ("index", "chunk_id", "document_id", "title", "short_title", "source_type", "source_type_label",
                 "article_no", "article_title", "section", "page", "url", "date", "citation", "quote", "text", "score")


class ShareRequest(BaseModel):
    oturum_id: str = Field(..., min_length=8, max_length=64)


def _session_hash(session_id: str) -> str:
    return hashlib.sha256(session_id.encode("utf-8")).hexdigest()


def _source(source: dict) -> dict:
    out = {k: source.get(k) for k in SOURCE_FIELDS}
    if isinstance(out.get("text"), str):
        out["text"] = out["text"][:2500]
    return out


def snapshot(rows: list[ChatMessage]) -> list[dict]:
    return [{"role": r.role, "content": r.content, "provider": r.llm_provider if r.role == "assistant" else None,
             "sources": [_source(s) for s in (r.sources or []) if isinstance(s, dict)] if r.role == "assistant" else []}
            for r in rows[-MAX_MESSAGES:]]


def public_base(request: Request, container: ServiceContainer) -> tuple[str, bool]:
    """Bağlantının kökü: telefondan erişim açıksa yerel ağ adresi (telefon QR'ı okutabilsin), değilse istek adresi."""
    settings = container.settings
    addresses = local_ipv4_addresses() if settings.lan_access else []
    if addresses:
        return f"http://{addresses[0]}:{settings.public_port}", True
    return str(request.base_url).rstrip("/"), False


@router.post("/api/share", dependencies=[Depends(rate_limit_chat)])
def create_share(req: ShareRequest, request: Request, db: Session = Depends(get_db),
                 container: ServiceContainer = Depends(get_container)):
    rows = db.scalars(select(ChatMessage).where(ChatMessage.session_id == req.oturum_id)
                      .order_by(ChatMessage.id)).all()
    if not any(r.role == "assistant" for r in rows):
        raise HTTPException(status_code=404, detail="Paylaşılacak sohbet bulunamadı")
    session_hash = _session_hash(req.oturum_id)
    now = utcnow()
    existing = db.scalar(select(SharedChat).where(SharedChat.session_hash == session_hash,
                                                  SharedChat.expires_at > now)
                         .order_by(SharedChat.created_at.desc()).limit(1))
    if existing is not None and existing.message_count == len(rows):
        share = existing  # sohbet değişmediyse aynı bağlantı
    else:
        first_question = next((r.content for r in rows if r.role == "user"), "Sohbet")
        share = SharedChat(id=secrets.token_urlsafe(9), session_hash=session_hash,
                           title=first_question[:120], messages=snapshot(rows), message_count=len(rows),
                           created_at=now, expires_at=now + timedelta(days=SHARE_DAYS))
        db.add(share)
        db.commit()
    base, on_lan = public_base(request, container)
    path = f"/paylasim/{share.id}"
    return {"id": share.id, "path": path, "url": base + path, "qr_svg": qr_svg(base + path), "lan": on_lan,
            "expires_at": iso_z(share.expires_at)}


@router.get("/api/share/{share_id}")
def get_share(share_id: str, db: Session = Depends(get_db)):
    share = db.get(SharedChat, share_id)
    if share is None or share.expires_at <= utcnow():
        raise HTTPException(status_code=404, detail="Bu paylaşım bulunamadı veya süresi doldu")
    share.views += 1
    db.commit()
    return {"id": share.id, "title": share.title, "messages": share.messages, "views": share.views,
            "created_at": iso_z(share.created_at), "expires_at": iso_z(share.expires_at)}
