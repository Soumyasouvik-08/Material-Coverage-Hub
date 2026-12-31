"""Password hashing (stdlib scrypt) and JWT access/refresh tokens (PyJWT)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import uuid
from datetime import datetime, timedelta, timezone

import jwt

from .config import get_settings

_N, _R, _P = 2 ** 14, 8, 1
MIN_PASSWORD_LEN = 10


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return "scrypt${}${}${}${}${}".format(_N, _R, _P, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, dk_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        dk = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt_b64), n=int(n), r=int(r), p=int(p),
                            dklen=len(base64.b64decode(dk_b64)))
        return hmac.compare_digest(dk, base64.b64decode(dk_b64))
    except Exception:  # noqa: BLE001
        return False


def _now() -> datetime:
    return datetime.now(timezone.utc)


def create_token(user: dict, kind: str) -> tuple[str, str, datetime]:
    s = get_settings()
    ttl = timedelta(minutes=s.access_ttl_min) if kind == "access" else timedelta(days=s.refresh_ttl_days)
    exp = _now() + ttl
    jti = uuid.uuid4().hex
    payload = {"sub": user["_id"], "email": user["email"], "role": user["role"], "name": user.get("name", ""),
               "type": kind, "jti": jti, "iat": int(_now().timestamp()), "exp": exp}
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm), jti, exp


def decode_token(token: str, kind: str) -> dict:
    s = get_settings()
    payload = jwt.decode(token, s.jwt_secret, algorithms=[s.jwt_algorithm], options={"require": ["exp", "sub"]})
    if payload.get("type") != kind:
        raise jwt.InvalidTokenError("wrong token type")
    return payload


def issue_pair(user: dict) -> dict:
    access, _, access_exp = create_token(user, "access")
    refresh, _, _ = create_token(user, "refresh")
    return {"accessToken": access, "refreshToken": refresh, "tokenType": "bearer",
            "expiresIn": get_settings().access_ttl_min * 60, "user": public_user(user)}


def public_user(u: dict) -> dict:
    from .services import access

    return {"id": u["_id"], "email": u["email"], "name": u.get("name", ""), "role": u["role"],
            "provider": u.get("provider", "local"), "permissions": sorted(access.effective_permissions(u)),
            "scope": access.scope_of(u)}
