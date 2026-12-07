"""FastAPI dependencies for authentication, CSRF, and rate limiting."""

from __future__ import annotations

import hmac
from typing import Any

from fastapi import Cookie, Depends, Header, HTTPException, Request, status

from core.config import get_settings
from core.security import SlidingWindowRateLimiter, verify_session_token

_rate_limiter = SlidingWindowRateLimiter(max_requests=get_settings().rate_limit_per_minute)

COOKIE_NAME = "nightshift_session"


def check_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    if not _rate_limiter.allow(client_ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Try again shortly.",
        )


def get_current_user(
    request: Request,
    session_cookie: str | None = Cookie(default=None, alias=COOKIE_NAME),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    x_csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
    _: None = Depends(check_rate_limit),
) -> dict[str, Any]:
    settings = get_settings()

    # 1. API Key authentication (for CLI/service calls)
    if x_api_key and settings.api_key:
        if hmac.compare_digest(x_api_key, settings.api_key):
            return {"sub": "api-client", "role": "admin", "auth_type": "api_key"}
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")

    # 2. HttpOnly Cookie Session authentication
    if not session_cookie:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    payload = verify_session_token(session_cookie, settings.session_secret)
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session")

    # Enforce CSRF token on state-changing requests
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        expected_csrf = str(payload.get("csrf", ""))
        if not x_csrf_token or not hmac.compare_digest(x_csrf_token, expected_csrf):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid CSRF token")

    return {
        "sub": payload["sub"],
        "role": payload["role"],
        "auth_type": "cookie",
        "csrf": payload.get("csrf"),
    }
