"""API keys for the public API, widget and MCP server: creation, verification, origin checks, rate limits."""

import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from typing import Optional

from fastapi import HTTPException, Request
from sqlmodel import Session, select

from ..db import engine
from ..models import ApiKey, now

KEY_PREFIX = "ab_"
_hits: dict[str, deque] = defaultdict(deque)


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def create_key(session: Session, name: str, agent_id: str = "", allowed_origins: Optional[list[str]] = None, rate_limit_per_min: int = 60) -> tuple[ApiKey, str]:
    """Returns (row, plaintext key). The plaintext is shown once and never stored."""
    key = KEY_PREFIX + secrets.token_urlsafe(32)
    row = ApiKey(name=name.strip() or "API key", agent_id=agent_id, prefix=key[:10], key_hash=_hash(key),
                 allowed_origins=[o.rstrip("/") for o in (allowed_origins or []) if o.strip()], rate_limit_per_min=max(1, rate_limit_per_min))
    session.add(row)
    session.commit()
    session.refresh(row)
    return row, key


def bearer(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.headers.get("x-api-key", "") or request.query_params.get("key", "")


def verify(key: str, agent_id: Optional[str], origin: Optional[str]) -> ApiKey:
    """Check a key for an agent (None = any agent) and browser origin. Raises 401/403/429."""
    if not key:
        raise HTTPException(401, "Missing API key. Send 'Authorization: Bearer <key>'.")
    digest = _hash(key)
    with Session(engine) as s:
        row = next((k for k in s.exec(select(ApiKey).where(ApiKey.revoked == False)).all() if hmac.compare_digest(k.key_hash, digest)), None)  # noqa: E712
        if not row:
            raise HTTPException(401, "Invalid or revoked API key")
        if row.agent_id and agent_id and row.agent_id != agent_id:
            raise HTTPException(403, "This key is not allowed to use this agent")
        if row.allowed_origins and origin and origin.rstrip("/") not in row.allowed_origins:
            raise HTTPException(403, f"Origin {origin} is not allowed for this key")
        window = _hits[row.id]
        t = time.monotonic()
        while window and t - window[0] > 60:
            window.popleft()
        if len(window) >= row.rate_limit_per_min:
            raise HTTPException(429, f"Rate limit of {row.rate_limit_per_min} requests per minute exceeded")
        window.append(t)
        row.last_used_at = now()
        s.add(row)
        s.commit()
        s.refresh(row)
        return row
