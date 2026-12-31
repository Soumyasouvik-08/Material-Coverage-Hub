from __future__ import annotations

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .db import get_db
from .security import decode_token
from .services import access, users as users_svc

_bearer = HTTPBearer(auto_error=False)


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict:
    if not creds:
        raise HTTPException(401, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    try:
        payload = decode_token(creds.credentials, "access")
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Token expired", headers={"WWW-Authenticate": "Bearer"})
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid token", headers={"WWW-Authenticate": "Bearer"})
    user = users_svc.get_by_id(payload["sub"])
    if not user or not user.get("active", True):
        raise HTTPException(401, "User disabled or removed")
    return user


def require(perm: str):
    def dep(user: dict = Depends(current_user)) -> dict:
        if not access.has(user, perm):
            raise HTTPException(403, f"Your account lacks the '{perm}' permission.")
        return user
    return dep


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "")


def require_any(*perms: str):
    def dep(user: dict = Depends(current_user)) -> dict:
        if not any(access.has(user, p) for p in perms):
            raise HTTPException(403, "Your account lacks the required permission.")
        return user
    return dep
