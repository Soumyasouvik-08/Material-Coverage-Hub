from __future__ import annotations

import urllib.parse
from datetime import datetime, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from ..config import get_settings
from ..db import get_db
from ..deps import client_ip, current_user
from ..schemas import BootstrapIn, ExchangeIn, LoginIn, RefreshIn
from ..security import create_token, decode_token, issue_pair, public_user
from ..services import sso, users as users_svc

router = APIRouter(prefix="/api", tags=["auth"])


def _saml_req(request: Request, post: dict | None = None) -> dict:
    url = request.url
    return {"https": "on" if url.scheme == "https" else "off", "http_host": request.headers.get("host", url.netloc),
            "script_name": url.path, "server_port": url.port or (443 if url.scheme == "https" else 80),
            "get_data": dict(request.query_params), "post_data": post or {}}


@router.get("/auth/config")
def auth_config():
    s = get_settings()
    return {"localLogin": s.allow_local_login, "oidc": s.oidc_enabled, "saml": s.saml_enabled,
            "needsBootstrap": users_svc.count_users() == 0}


@router.post("/auth/bootstrap")
def bootstrap(body: BootstrapIn):
    if users_svc.count_users() > 0:
        raise HTTPException(409, "The system is already initialised.")
    user = users_svc.create_user(body.email, body.name, "admin", body.password)
    users_svc.audit(user["_id"], "bootstrap_admin")
    return issue_pair(user)


@router.post("/auth/login")
def login(body: LoginIn, request: Request):
    if not get_settings().allow_local_login:
        raise HTTPException(403, "Local login is disabled; use SSO.")
    user = users_svc.authenticate(body.email, body.password, client_ip(request))
    users_svc.audit(user["_id"], "login", {"ip": client_ip(request)})
    return issue_pair(user)


@router.post("/auth/refresh")
def refresh(body: RefreshIn):
    try:
        payload = decode_token(body.refreshToken, "refresh")
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid refresh token")
    col = get_db().revoked_tokens
    if col.find_one({"_id": payload["jti"]}):
        raise HTTPException(401, "Refresh token revoked")
    user = users_svc.get_by_id(payload["sub"])
    if not user or not user.get("active", True):
        raise HTTPException(401, "User disabled or removed")
    col.insert_one({"_id": payload["jti"], "exp": datetime.fromtimestamp(payload["exp"], tz=timezone.utc)})  # rotate
    return issue_pair(user)


@router.post("/auth/logout")
def logout(body: RefreshIn):
    try:
        payload = decode_token(body.refreshToken, "refresh")
        get_db().revoked_tokens.insert_one({"_id": payload["jti"], "exp": datetime.fromtimestamp(payload["exp"], tz=timezone.utc)})
    except (jwt.PyJWTError, ValueError):
        pass
    return {"ok": True}


@router.get("/auth/me")
def me(user: dict = Depends(current_user)):
    return public_user(user)


# ---------------- SSO ----------------

@router.post("/auth/sso/exchange")
def sso_exchange(body: ExchangeIn):
    user = sso.redeem_exchange_code(body.code)
    users_svc.audit(user["_id"], "login", {"via": user.get("provider")})
    return issue_pair(user)


def _sso_done(user: dict) -> RedirectResponse:
    code = sso.new_exchange_code(user["_id"])
    return RedirectResponse(f"{get_settings().frontend_url}/?sso_code={urllib.parse.quote(code)}", status_code=303)


def _sso_fail(msg: str) -> RedirectResponse:
    return RedirectResponse(f"{get_settings().frontend_url}/?sso_error={urllib.parse.quote(msg)}", status_code=303)


@router.get("/auth/oidc/login")
def oidc_login():
    try:
        return RedirectResponse(sso.oidc_login_url(), status_code=302)
    except sso.SSOError as e:
        return _sso_fail(str(e))


@router.get("/auth/oidc/callback")
def oidc_callback(code: str = "", state: str = "", error: str = ""):
    if error or not code:
        return _sso_fail(error or "Sign-in was cancelled.")
    try:
        return _sso_done(sso.oidc_callback(code, state))
    except sso.SSOError as e:
        return _sso_fail(str(e))
    except Exception:  # noqa: BLE001
        return _sso_fail("Single sign-on failed. Contact your administrator.")


@router.get("/auth/saml/login")
def saml_login(request: Request):
    try:
        return RedirectResponse(sso.saml_login_url(_saml_req(request)), status_code=302)
    except sso.SSOError as e:
        return _sso_fail(str(e))


@router.post("/auth/saml/acs")
async def saml_acs(request: Request):
    form = dict(await request.form())
    try:
        return _sso_done(sso.saml_acs(_saml_req(request, {k: v for k, v in form.items() if isinstance(v, str)})))
    except sso.SSOError as e:
        return _sso_fail(str(e))


@router.get("/auth/saml/metadata")
def saml_metadata():
    try:
        return Response(sso.saml_metadata(), media_type="application/xml")
    except sso.SSOError as e:
        raise HTTPException(e.status, str(e))
