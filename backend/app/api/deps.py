"""Ortak API bağımlılıkları: servis kabı, yönetici doğrulaması, hız sınırı."""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import secrets
import time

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


def _session_secret(settings: Settings) -> bytes:
    # Şifre veya ADMIN_TOKEN değişince eski oturumlar otomatik geçersiz olur
    return f"{settings.admin_token}\x00{settings.admin_username}\x00{settings.admin_password}".encode()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def check_admin_credentials(settings: Settings, username: str, password: str) -> bool:
    if not settings.admin_password:  # .env'de ADMIN_PASSWORD tanımlı değilse şifreyle giriş kapalı
        return False
    user_ok = secrets.compare_digest(username.strip().encode(), settings.admin_username.encode())
    pass_ok = secrets.compare_digest(password.encode(), settings.admin_password.encode())
    return user_ok and pass_ok


def create_admin_session(settings: Settings) -> tuple[str, int]:
    """Kullanıcı adı/şifre doğrulandıktan sonra verilen, süreli ve HMAC ile imzalı oturum anahtarı."""
    expires = int(time.time() + settings.admin_session_hours * 3600)
    payload = _b64(json.dumps({"u": settings.admin_username, "exp": expires}).encode())
    sig = _b64(hmac.new(_session_secret(settings), payload.encode(), hashlib.sha256).digest())
    return f"{payload}.{sig}", expires


def verify_admin_session(settings: Settings, token: str) -> bool:
    payload, _, sig = token.partition(".")
    if not payload or not sig:
        return False
    expected = _b64(hmac.new(_session_secret(settings), payload.encode(), hashlib.sha256).digest())
    if not secrets.compare_digest(sig.encode(), expected.encode()):
        return False
    try:
        data = json.loads(_unb64(payload))
        return data.get("u") == settings.admin_username and float(data.get("exp", 0)) > time.time()
    except (ValueError, TypeError):
        return False


def require_admin(
    request: Request,
    authorization: str | None = Header(default=None),
    x_admin_token: str | None = Header(default=None),
) -> None:
    """Paneldeki oturum anahtarını (kullanıcı adı + şifre ile alınır) veya betikler için ADMIN_TOKEN'ı doğrular.

    Başlık: `Authorization: Bearer <anahtar>` veya `X-Admin-Token: <anahtar>`.
    """
    settings: Settings = request.app.state.settings
    token = x_admin_token
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    valid = bool(token) and (
        verify_admin_session(settings, token)
        or secrets.compare_digest(token.encode(), settings.admin_token.encode())
    )
    if not valid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Oturum geçersiz veya süresi doldu. Lütfen yeniden giriş yapın.",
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
