"""Ortak API bağımlılıkları: servis kabı, yönetici doğrulaması, hız sınırı."""

from __future__ import annotations

import ipaddress
import secrets

from fastapi import Depends, Header, HTTPException, Request, status

from app.config import Settings
from app.services import ServiceContainer
from app.utils.ratelimit import SlidingWindowRateLimiter


def get_container(request: Request) -> ServiceContainer:
    return request.app.state.container


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def client_ip(request: Request) -> str:
    """İstemci IP'si. Yalnızca doğrudan bağlanan taraf yerel bir vekil sunucuysa
    (ör. docker-compose'daki nginx) X-Forwarded-For'un son değerine güvenilir."""
    peer = request.client.host if request.client else "unknown"
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        try:
            if ipaddress.ip_address(peer).is_private or ipaddress.ip_address(peer).is_loopback:
                return forwarded.split(",")[-1].strip() or peer
        except ValueError:
            pass
    return peer


def require_admin(
    request: Request,
    authorization: str | None = Header(default=None),
    x_admin_token: str | None = Header(default=None),
) -> None:
    """`Authorization: Bearer <ADMIN_TOKEN>` veya `X-Admin-Token` başlığını doğrular."""
    expected = request.app.state.settings.admin_token
    token = x_admin_token
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token or not secrets.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Geçersiz yönetici anahtarı",
                            headers={"WWW-Authenticate": "Bearer"})


def rate_limit_chat(request: Request) -> None:
    """IP başına dakikada en fazla RATE_LIMIT_PER_MINUTE soru."""
    limiter: SlidingWindowRateLimiter = request.app.state.chat_limiter
    allowed, retry_after = limiter.check(client_ip(request))
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Çok fazla soru gönderdiniz. Lütfen {int(retry_after) + 1} saniye sonra tekrar deneyin.",
            headers={"Retry-After": str(int(retry_after) + 1)},
        )


AdminDep = Depends(require_admin)
