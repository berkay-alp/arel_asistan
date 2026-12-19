"""Yönetici girişi.

    POST /api/auth/login   {"kullanici_adi": "...", "sifre": "..."} -> süreli oturum anahtarı
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status

from app.api.deps import check_admin_credentials, client_ip, create_admin_session
from app.api.schemas import LoginRequest
from app.utils.ratelimit import SlidingWindowRateLimiter

router = APIRouter(prefix="/api/auth", tags=["yönetim"])


@router.post("/login")
def login(req: LoginRequest, request: Request):
    # Kaba kuvvet denemelerine karşı IP başına dakikada en fazla 10 giriş denemesi
    limiter: SlidingWindowRateLimiter = request.app.state.login_limiter
    allowed, retry_after = limiter.check(client_ip(request))
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Çok fazla giriş denemesi. Lütfen {int(retry_after) + 1} saniye sonra tekrar deneyin.",
            headers={"Retry-After": str(int(retry_after) + 1)},
        )
    settings = request.app.state.settings
    if not check_admin_credentials(settings, req.kullanici_adi, req.sifre):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Kullanıcı adı veya şifre hatalı")
    token, expires = create_admin_session(settings)
    return {"token": token, "expires_at": expires, "kullanici_adi": settings.admin_username}
