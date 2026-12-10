"""Auth (login/logout/status), users, secrets and settings."""

import re
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlmodel import Session, select

from ..db import get_session
from ..models import AuthSession, User
from ..services import security
from .common import get_or_404

router = APIRouter(prefix="/api", tags=["admin"])
_NAME = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")


def _user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "role": u.role, "created_at": u.created_at, "last_login_at": u.last_login_at}


def current_user(request: Request) -> Optional[User]:
    return getattr(request.state, "user", None)


# ---------------------------------------------------------------- auth


class LoginIn(BaseModel):
    email: str
    password: str


@router.get("/auth/status")
def auth_status(request: Request):
    u = current_user(request)
    return {"auth_enabled": security.auth_enabled(), "user": _user_out(u) if u else None}


@router.post("/auth/login")
def login(body: LoginIn, session: Session = Depends(get_session)):
    u = session.exec(select(User).where(User.email == body.email.strip().lower())).first()
    if not u or not security.check_password(body.password, u.password_hash):
        raise HTTPException(401, "Wrong email or password")
    return {"token": security.create_session(u), "user": _user_out(u)}


@router.post("/auth/logout")
def logout(request: Request):
    token = request.headers.get("authorization", "")[7:]
    security.end_session(token)
    return {"ok": True}


# ---------------------------------------------------------------- users (admin; the first user can be created by anyone)


class UserIn(BaseModel):
    email: str
    name: str = ""
    role: Literal["admin", "editor", "viewer"] = "editor"
    password: str


class UserPatch(BaseModel):
    name: Optional[str] = None
    role: Optional[Literal["admin", "editor", "viewer"]] = None
    password: Optional[str] = None


@router.get("/users")
def list_users(session: Session = Depends(get_session)):
    return [_user_out(u) for u in session.exec(select(User).order_by(User.created_at)).all()]


@router.post("/users")
def create_user(body: UserIn, request: Request, session: Session = Depends(get_session)):
    first = security.users_count() == 0
    email = body.email.strip().lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise HTTPException(400, "Enter a valid email")
    if len(body.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    if session.exec(select(User).where(User.email == email)).first():
        raise HTTPException(400, "A user with this email already exists")
    u = User(email=email, name=body.name.strip(), role="admin" if first else body.role, password_hash=security.hash_password(body.password))
    session.add(u)
    session.commit()
    session.refresh(u)
    out = _user_out(u)
    if first:  # setting up login: sign the new admin in straight away
        out["token"] = security.create_session(u)
    return out


@router.patch("/users/{user_id}")
def update_user(user_id: str, body: UserPatch, request: Request, session: Session = Depends(get_session)):
    u = get_or_404(session, User, user_id)
    if body.role and body.role != "admin" and u.role == "admin":
        admins = session.exec(select(User).where(User.role == "admin")).all()
        if len(admins) == 1:
            raise HTTPException(400, "Keep at least one admin")
    if body.name is not None:
        u.name = body.name
    if body.role:
        u.role = body.role
    if body.password:
        if len(body.password) < 8:
            raise HTTPException(400, "Password must be at least 8 characters")
        u.password_hash = security.hash_password(body.password)
        for sess in session.exec(select(AuthSession).where(AuthSession.user_id == u.id)).all():
            session.delete(sess)  # sign out everywhere
    session.add(u)
    session.commit()
    return _user_out(u)


@router.delete("/users/{user_id}")
def delete_user(user_id: str, request: Request, session: Session = Depends(get_session)):
    u = get_or_404(session, User, user_id)
    me = current_user(request)
    if me and me.id == u.id:
        raise HTTPException(400, "You can't delete yourself")
    if u.role == "admin" and len(session.exec(select(User).where(User.role == "admin")).all()) == 1:
        raise HTTPException(400, "Keep at least one admin")
    for sess in session.exec(select(AuthSession).where(AuthSession.user_id == u.id)).all():
        session.delete(sess)
    session.delete(u)
    session.commit()
    return {"ok": True}


# ---------------------------------------------------------------- secrets (admin)


class SecretIn(BaseModel):
    name: str
    value: str


@router.get("/secrets")
def list_secrets():
    return security.list_secrets()


@router.put("/secrets")
def put_secret(body: SecretIn):
    name = body.name.strip().upper()
    if not _NAME.match(name):
        raise HTTPException(400, "Use UPPER_SNAKE_CASE names, e.g. TAVILY_API_KEY")
    if not body.value:
        raise HTTPException(400, "Value is empty")
    security.set_secret(name, body.value)
    return {"ok": True, "name": name}


@router.delete("/secrets/{name}")
def delete_secret(name: str):
    security.delete_secret(name)
    return {"ok": True}


# ---------------------------------------------------------------- settings (admin)


class SlackIn(BaseModel):
    default_agent_id: str = ""
    channel_agents: dict[str, str] = {}  # Slack channel id -> agent id


@router.get("/settings/slack")
def get_slack():
    from ..services import slack

    return {**security.get_setting("slack", slack.SETTINGS_DEFAULT), "configured": slack.configured()}


@router.put("/settings/slack")
def put_slack(body: SlackIn):
    return security.put_setting("slack", {"default_agent_id": body.default_agent_id,
                                          "channel_agents": {k.strip(): v for k, v in body.channel_agents.items() if k.strip() and v}})


class NetworkIn(BaseModel):
    allowlist: list[str] = []
    block_private: bool = False


@router.get("/settings/network")
def get_network():
    return {**security.get_setting("network", security.NETWORK_DEFAULT), "always_allowed": security._allowed_hosts_extra()}


@router.put("/settings/network")
def put_network(body: NetworkIn):
    hosts = [h.strip().lower().removeprefix("https://").removeprefix("http://").split("/")[0] for h in body.allowlist if h.strip()]
    return security.put_setting("network", {"allowlist": hosts, "block_private": body.block_private})
