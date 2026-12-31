from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone

from ..db import get_db
from ..security import MIN_PASSWORD_LEN, hash_password, verify_password
from . import access


class AuthError(Exception):
    def __init__(self, msg: str, status: int = 401):
        super().__init__(msg)
        self.status = status


_FAILS: dict[str, list[float]] = {}
MAX_FAILS, WINDOW = 5, 900


def _check_lock(key: str) -> None:
    now = time.time()
    _FAILS[key] = [t for t in _FAILS.get(key, []) if now - t < WINDOW]
    if len(_FAILS[key]) >= MAX_FAILS:
        raise AuthError("Too many failed attempts. Try again later.", 429)


def count_users() -> int:
    return get_db().users.count_documents({})


def get_by_email(email: str) -> dict | None:
    return get_db().users.find_one({"email": email.strip().lower()})


def get_by_id(uid: str) -> dict | None:
    return get_db().users.find_one({"_id": uid})


def create_user(email: str, name: str, role: str, password: str | None = None, provider: str = "local",
                scope: dict | None = None, grant=None, deny=None) -> dict:
    email = email.strip().lower()
    if "@" not in email:
        raise AuthError("Invalid email address.", 422)
    if role not in access.role_names():
        raise AuthError(f"Role must be one of {', '.join(access.role_names())}.", 422)
    if provider == "local":
        if not password or len(password) < MIN_PASSWORD_LEN:
            raise AuthError(f"Password must be at least {MIN_PASSWORD_LEN} characters.", 422)
    if get_by_email(email):
        raise AuthError("A user with this email already exists.", 409)
    try:
        g, d = access.clean_overrides(grant, deny)
    except access.AccessError as e:
        raise AuthError(str(e), 422)
    doc = {"_id": uuid.uuid4().hex, "email": email, "scope": access.clean_scope(scope), "grant": g, "deny": d, "name": name or email.split("@")[0], "role": role,
           "provider": provider, "active": True, "createdAt": datetime.now(timezone.utc),
           "pwd": hash_password(password) if password else None}
    get_db().users.insert_one(doc)
    return doc


def authenticate(email: str, password: str, ip: str = "") -> dict:
    key = f"{email.strip().lower()}|{ip}"
    _check_lock(key)
    u = get_by_email(email)
    if not u or not u.get("active", True) or not u.get("pwd") or not verify_password(password, u["pwd"]):
        _FAILS.setdefault(key, []).append(time.time())
        raise AuthError("Invalid email or password.")
    _FAILS.pop(key, None)
    touch_login(u["_id"])
    return u


def touch_login(uid: str) -> None:
    get_db().users.update_one({"_id": uid}, {"$set": {"lastLogin": datetime.now(timezone.utc)}})


def list_users() -> list[dict]:
    out = []
    for u in get_db().users.find({}).sort("email", 1):
        out.append({"id": u["_id"], "email": u["email"], "name": u.get("name", ""), "role": u["role"],
                    "provider": u.get("provider", "local"), "active": u.get("active", True),
                    "scope": access.scope_of(u), "grant": u.get("grant") or [], "deny": u.get("deny") or [],
                    "lastLogin": u["lastLogin"].isoformat() if u.get("lastLogin") else None})
    return out


def update_user(uid: str, role=None, active=None, name=None, scope=None, grant=None, deny=None,
                password: str | None = None) -> None:
    cur = get_by_id(uid)
    if not cur:
        raise AuthError("User not found.", 404)
    patch: dict = {}
    if role is not None:
        if role not in access.role_names():
            raise AuthError("Invalid role.", 422)
        patch["role"] = role
    if active is not None:
        patch["active"] = active
    if name is not None:
        patch["name"] = name.strip()
    if scope is not None:
        patch["scope"] = access.clean_scope(scope)
    if grant is not None or deny is not None:
        try:
            patch["grant"], patch["deny"] = access.clean_overrides(
                grant if grant is not None else cur.get("grant"), deny if deny is not None else cur.get("deny"))
        except access.AccessError as e:
            raise AuthError(str(e), 422)
    if password is not None:
        if len(password) < MIN_PASSWORD_LEN:
            raise AuthError(f"Password must be at least {MIN_PASSWORD_LEN} characters.", 422)
        patch["pwd"] = hash_password(password)
    if patch:
        get_db().users.update_one({"_id": uid}, {"$set": patch})


def audit_log(limit: int = 200) -> list[dict]:
    emails = {u["_id"]: u.get("email") for u in get_db().users.find({})}
    return [{"ts": e["ts"].isoformat() if hasattr(e["ts"], "isoformat") else str(e["ts"]),
             "user": emails.get(e.get("user"), e.get("user")),
             "action": e.get("action"), "detail": e.get("detail") or {}}
            for e in get_db().audit_log.find({}).sort("ts", -1).limit(limit)]


def audit(user: str, action: str, detail: dict | None = None) -> None:
    get_db().audit_log.insert_one({"ts": datetime.now(timezone.utc), "user": user, "action": action,
                                   "detail": detail or {}})
