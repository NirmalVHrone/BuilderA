"""Users & sessions, encrypted secrets, app settings and the outbound-network policy."""

import fnmatch
import hashlib
import ipaddress
import os
import secrets as pysecrets
import socket
from datetime import timedelta
from typing import Optional
from urllib.parse import urlparse

from cryptography.fernet import Fernet, InvalidToken
from sqlmodel import Session, func, select

from ..config import DATA_DIR
from ..db import engine
from ..models import AppSetting, AuthSession, Secret, User, now

SESSION_DAYS = 14
ROLES = ("admin", "editor", "viewer")

# ---------------------------------------------------------------- passwords & sessions


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
        return pysecrets.compare_digest(got.hex(), digest)
    except (ValueError, TypeError):
        return False


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def auth_enabled() -> bool:
    """Login is required as soon as at least one user exists."""
    with Session(engine) as s:
        return s.exec(select(func.count()).select_from(User)).one() > 0


def create_session(user: User) -> str:
    token = "abs_" + pysecrets.token_urlsafe(32)
    with Session(engine) as s:
        s.add(AuthSession(token_hash=_token_hash(token), user_id=user.id, expires_at=now() + timedelta(days=SESSION_DAYS)))
        u = s.get(User, user.id)
        u.last_login_at = now()
        s.add(u)
        s.commit()
    return token


def user_for_token(token: str) -> Optional[User]:
    if not token:
        return None
    with Session(engine, expire_on_commit=False) as s:
        sess = s.get(AuthSession, _token_hash(token))
        if not sess:
            return None
        expires = sess.expires_at if sess.expires_at.tzinfo else sess.expires_at.replace(tzinfo=now().tzinfo)
        if expires < now():
            s.delete(sess)
            s.commit()
            return None
        return s.get(User, sess.user_id)


def end_session(token: str) -> None:
    with Session(engine) as s:
        sess = s.get(AuthSession, _token_hash(token))
        if sess:
            s.delete(sess)
            s.commit()


# ---------------------------------------------------------------- secrets


def _fernet() -> Fernet:
    """Key from SECRETS_KEY, else a key file in DATA_DIR created on first use (keep it with your backups)."""
    key = os.getenv("SECRETS_KEY")
    if not key:
        path = DATA_DIR / "secrets.key"
        if not path.exists():
            path.write_bytes(Fernet.generate_key())
            path.chmod(0o600)
        key = path.read_bytes().decode().strip()
    return Fernet(key.encode() if isinstance(key, str) else key)


_from_store: set[str] = set()  # env vars currently provided by the secret store


def _expose(name: str, value: Optional[str]) -> None:
    from ..agents import llm

    if value is None:
        if name in _from_store:
            os.environ.pop(name, None)
            _from_store.discard(name)
    else:
        os.environ[name] = value
        _from_store.add(name)
    llm._check_cache.clear()  # provider keys may have changed


def load_secrets_into_env() -> None:
    """At startup: make stored secrets available as environment variables (they override .env)."""
    f = _fernet()
    with Session(engine) as s:
        for sec in s.exec(select(Secret)).all():
            try:
                _expose(sec.name, f.decrypt(sec.value_encrypted.encode()).decode())
            except InvalidToken:
                pass  # encrypted with another key


def set_secret(name: str, value: str) -> None:
    with Session(engine) as s:
        sec = s.get(Secret, name) or Secret(name=name, value_encrypted="")
        sec.value_encrypted = _fernet().encrypt(value.encode()).decode()
        sec.updated_at = now()
        s.add(sec)
        s.commit()
    _expose(name, value)


def delete_secret(name: str) -> None:
    with Session(engine) as s:
        sec = s.get(Secret, name)
        if sec:
            s.delete(sec)
            s.commit()
    _expose(name, None)


def list_secrets() -> list[dict]:
    with Session(engine) as s:
        stored = {x.name: x.updated_at for x in s.exec(select(Secret)).all()}
    names = sorted(set(stored) | {"ANTHROPIC_API_KEY", "OPENAI_API_KEY"})
    return [{"name": n, "stored": n in stored, "updated_at": stored.get(n), "from_env_file": n not in stored and bool(os.getenv(n))} for n in names]


# ---------------------------------------------------------------- settings & outbound policy


def get_setting(key: str, default: dict) -> dict:
    with Session(engine) as s:
        row = s.get(AppSetting, key)
        return {**default, **(row.value if row else {})}


def put_setting(key: str, value: dict) -> dict:
    with Session(engine) as s:
        row = s.get(AppSetting, key) or AppSetting(key=key)
        row.value = value
        s.add(row)
        s.commit()
    return value


NETWORK_DEFAULT = {"allowlist": [], "block_private": False}
ALWAYS_ALLOWED = ("api.anthropic.com", "api.openai.com")  # model providers (and their *_BASE_URL hosts)


def _allowed_hosts_extra() -> list[str]:
    extra = list(ALWAYS_ALLOWED)
    for var in ("ANTHROPIC_BASE_URL", "OPENAI_BASE_URL"):
        if os.getenv(var):
            extra.append(urlparse(os.environ[var]).hostname or "")
    return extra


def check_url(url: str, purpose: str = "request") -> None:
    """Raise PermissionError if the outbound policy forbids this URL."""
    policy = get_setting("network", NETWORK_DEFAULT)
    host = (urlparse(url).hostname or "").lower()
    if not host:
        raise PermissionError(f"Blocked {purpose}: invalid URL {url!r}")
    allow = [h.strip().lower() for h in policy.get("allowlist") or [] if h.strip()]
    listed = any(fnmatch.fnmatch(host, p) or host == p for p in allow + _allowed_hosts_extra())
    if allow and not listed:
        raise PermissionError(f"Blocked {purpose} to {host}: not in the outbound allow-list (Settings → Network).")
    if policy.get("block_private") and not listed:
        try:
            addrs = {ai[4][0] for ai in socket.getaddrinfo(host, None)}
        except socket.gaierror:
            return  # unresolvable: the request itself will fail
        for a in addrs:
            ip = ipaddress.ip_address(a.split("%")[0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                raise PermissionError(f"Blocked {purpose} to {host} ({a}): private network addresses are blocked (Settings → Network).")


def users_count() -> int:
    with Session(engine) as s:
        return s.exec(select(func.count()).select_from(User)).one()
