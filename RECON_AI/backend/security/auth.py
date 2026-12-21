"""JWT + API-key authentication, RBAC, and rate limiting."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Callable, Deque, Dict, Iterable, Optional

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from pydantic import BaseModel

from backend.database.db import get_db, verify_password
from config.settings import get_or_create_secret_key, load_config


class AuthUser(BaseModel):
    username: str
    role: str
    auth_method: str = "jwt"


ROLE_HIERARCHY = {"viewer": 1, "operator": 2, "admin": 3}


def create_access_token(username: str, role: str) -> str:
    cfg = load_config()
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=cfg.security.token_expiry_minutes)
    payload = {
        "sub": username,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(payload, get_or_create_secret_key(), algorithm=cfg.security.jwt_algorithm)


def authenticate_user(username: str, password: str) -> Optional[AuthUser]:
    user = get_db().get_user(username)
    if not user:
        return None
    if not verify_password(password, user["password_hash"]):
        return None
    return AuthUser(username=user["username"], role=user["role"], auth_method="password")


def decode_token(token: str) -> AuthUser:
    cfg = load_config()
    try:
        payload = jwt.decode(
            token,
            get_or_create_secret_key(),
            algorithms=[cfg.security.jwt_algorithm],
        )
        return AuthUser(username=payload["sub"], role=payload["role"], auth_method="jwt")
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired authentication token: {exc}",
        ) from exc


async def get_current_user(
    authorization: Optional[str] = Header(default=None),
    x_api_key: Optional[str] = Header(default=None),
) -> AuthUser:
    if x_api_key:
        user = get_db().get_user_by_api_key(x_api_key)
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")
        return AuthUser(username=user["username"], role=user["role"], auth_method="api_key")

    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        return decode_token(token)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required (Bearer token or X-API-Key)",
    )


def require_role(allowed_roles: Iterable[str]) -> Callable[..., AuthUser]:
    allowed = set(allowed_roles)

    async def _checker(user: AuthUser = Depends(get_current_user)) -> AuthUser:
        if user.role not in allowed and ROLE_HIERARCHY.get(user.role, 0) < max(
            ROLE_HIERARCHY.get(r, 99) for r in allowed
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' is not authorized for this action. Required: {sorted(allowed)}",
            )
        return user

    return _checker


class RateLimiter:
    """In-memory sliding-window per-IP rate limiter."""

    def __init__(self, max_per_minute: int = 240) -> None:
        self.max_per_minute = max_per_minute
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - 60.0
        with self._lock:
            q = self._hits[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self.max_per_minute:
                return False
            q.append(now)
            return True


_rate_limiter: Optional[RateLimiter] = None


def get_rate_limiter() -> RateLimiter:
    global _rate_limiter
    if _rate_limiter is None:
        cfg = load_config()
        _rate_limiter = RateLimiter(max_per_minute=cfg.server.rate_limit_per_minute)
    return _rate_limiter


async def enforce_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    limiter = get_rate_limiter()
    if not limiter.check(client_ip):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please slow down requests.",
        )
