"""SSO helpers: OIDC (authorization-code + PKCE, JWKS-verified ID token) and SAML 2.0
(via python3-saml, optional dependency)."""
from __future__ import annotations

import base64
import hashlib
import secrets
import time
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Callable

import jwt

from ..config import get_settings
from ..db import get_db
from . import access, users as users_svc


class SSOError(Exception):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


# ---------------- role mapping / provisioning ----------------

def map_role(groups: list[str]) -> str:
    s = get_settings()
    roles = list(access.get_roles().keys())         # built-ins first: admin → planner → logistics → viewer → custom
    mapped = {s.sso_role_map[g] for g in groups if g in s.sso_role_map and s.sso_role_map[g] in roles}
    for role in roles:
        if role in mapped:
            return role
    return s.sso_default_role if s.sso_default_role in roles else "viewer"


def provision(email: str, name: str, groups: list[str], provider: str) -> dict:
    s = get_settings()
    email = (email or "").strip().lower()
    if "@" not in email:
        raise SSOError("The identity provider did not return an email address.")
    if s.sso_allowed_domains and email.split("@", 1)[1] not in s.sso_allowed_domains:
        raise SSOError("Your email domain is not allowed to sign in.", 403)
    role = map_role(groups)
    user = users_svc.get_by_email(email)
    if user:
        if not user.get("active", True):
            raise SSOError("This account is disabled.", 403)
        patch = {"lastLogin": datetime.now(timezone.utc), "name": name or user.get("name", "")}
        if s.sso_role_map:
            patch["role"] = role
            user["role"] = role
        get_db().users.update_one({"_id": user["_id"]}, {"$set": patch})
        return user
    return users_svc.create_user(email, name, role, None, provider=provider)


def new_exchange_code(user_id: str) -> str:
    code = secrets.token_urlsafe(32)
    get_db().sso_codes.insert_one({"_id": code, "uid": user_id, "createdAt": datetime.now(timezone.utc)})
    return code


def redeem_exchange_code(code: str) -> dict:
    col = get_db().sso_codes
    doc = col.find_one({"_id": code})
    if not doc:
        raise SSOError("Invalid or expired sign-in code.", 401)
    col.delete_many({"_id": code})                       # one-time use
    created = doc["createdAt"]
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    if (datetime.now(timezone.utc) - created).total_seconds() > 120:
        raise SSOError("Sign-in code expired.", 401)
    user = users_svc.get_by_id(doc["uid"])
    if not user:
        raise SSOError("User not found.", 401)
    return user


# ---------------- OIDC ----------------
_DISCOVERY: dict[str, tuple[float, dict]] = {}


def _http():
    import httpx
    return httpx.Client(timeout=10.0)


def discover() -> dict:
    s = get_settings()
    if not s.oidc_enabled:
        raise SSOError("OIDC is not configured.", 404)
    cached = _DISCOVERY.get(s.oidc_issuer)
    if cached and time.time() - cached[0] < 3600:
        return cached[1]
    with _http() as c:
        r = c.get(s.oidc_issuer.rstrip("/") + "/.well-known/openid-configuration")
        r.raise_for_status()
        doc = r.json()
    _DISCOVERY[s.oidc_issuer] = (time.time(), doc)
    return doc


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def oidc_login_url() -> str:
    s = get_settings()
    conf = discover()
    state, nonce, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    challenge = _b64(hashlib.sha256(verifier.encode()).digest())
    get_db().sso_state.insert_one({"_id": state, "nonce": nonce, "verifier": verifier,
                                   "createdAt": datetime.now(timezone.utc)})
    q = {"response_type": "code", "client_id": s.oidc_client_id, "redirect_uri": s.oidc_redirect_uri,
         "scope": s.oidc_scopes, "state": state, "nonce": nonce, "code_challenge": challenge,
         "code_challenge_method": "S256"}
    return conf["authorization_endpoint"] + "?" + urllib.parse.urlencode(q)


KeyResolver = Callable[[str], Any]


def verify_id_token(id_token: str, nonce: str, key_resolver: KeyResolver | None = None,
                    issuer: str | None = None) -> dict:
    s = get_settings()
    conf_issuer = issuer or discover().get("issuer", s.oidc_issuer)
    if key_resolver is None:
        jwks = jwt.PyJWKClient(discover()["jwks_uri"])
        key_resolver = lambda tok: jwks.get_signing_key_from_jwt(tok).key  # noqa: E731
    try:
        claims = jwt.decode(id_token, key_resolver(id_token), algorithms=["RS256", "RS384", "RS512", "ES256", "PS256"],
                            audience=s.oidc_client_id, issuer=conf_issuer,
                            options={"require": ["exp", "iat", "iss", "aud", "sub"]}, leeway=60)
    except jwt.PyJWTError as exc:
        raise SSOError(f"Invalid ID token: {exc}", 401) from exc
    if claims.get("nonce") != nonce:
        raise SSOError("ID token nonce mismatch.", 401)
    return claims


def claims_to_identity(claims: dict) -> tuple[str, str, list[str]]:
    s = get_settings()
    if claims.get("email_verified") is False:
        raise SSOError("The identity provider reports this email as unverified.", 403)
    email = claims.get("email") or claims.get("preferred_username") or claims.get("upn") or ""
    name = claims.get("name") or " ".join(x for x in (claims.get("given_name"), claims.get("family_name")) if x)
    groups = claims.get(s.sso_groups_claim) or claims.get("roles") or []
    if isinstance(groups, str):
        groups = [groups]
    return email, name, [str(g) for g in groups]


def oidc_callback(code: str, state: str) -> dict:
    s = get_settings()
    col = get_db().sso_state
    st = col.find_one({"_id": state})
    if not st:
        raise SSOError("Unknown or expired sign-in state.", 400)
    col.delete_many({"_id": state})
    conf = discover()
    with _http() as c:
        r = c.post(conf["token_endpoint"], data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": s.oidc_redirect_uri,
            "client_id": s.oidc_client_id, "client_secret": s.oidc_client_secret, "code_verifier": st["verifier"]})
    if r.status_code != 200:
        raise SSOError("Token exchange with the identity provider failed.", 502)
    id_token = r.json().get("id_token")
    if not id_token:
        raise SSOError("Identity provider returned no ID token.", 502)
    claims = verify_id_token(id_token, st["nonce"])
    email, name, groups = claims_to_identity(claims)
    return provision(email, name, groups, "oidc")


# ---------------- SAML ----------------

def saml_settings() -> dict:
    s = get_settings()
    return {
        "strict": True, "debug": False,
        "sp": {"entityId": s.saml_sp_entity_id,
               "assertionConsumerService": {"url": s.saml_sp_acs_url,
                                            "binding": "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"},
               "NameIDFormat": "urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress"},
        "idp": {"entityId": s.saml_idp_entity_id,
                "singleSignOnService": {"url": s.saml_idp_sso_url,
                                        "binding": "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"},
                "x509cert": s.saml_idp_x509_cert},
        "security": {"wantAssertionsSigned": True, "wantMessagesSigned": False, "authnRequestsSigned": False},
    }


def _saml_auth(req: dict):
    try:
        from onelogin.saml2.auth import OneLogin_Saml2_Auth  # type: ignore
    except ImportError as exc:
        raise SSOError("SAML support requires the 'python3-saml' package (and xmlsec).", 501) from exc
    return OneLogin_Saml2_Auth(req, saml_settings())


def saml_login_url(req: dict) -> str:
    return _saml_auth(req).login()


def saml_acs(req: dict) -> dict:
    s = get_settings()
    auth = _saml_auth(req)
    auth.process_response()
    errors = auth.get_errors()
    if errors or not auth.is_authenticated():
        raise SSOError(f"SAML assertion rejected: {', '.join(errors) or auth.get_last_error_reason() or 'unauthenticated'}", 401)
    attrs = auth.get_attributes()
    first = lambda k: (attrs.get(k) or [""])[0]  # noqa: E731
    email = first(s.saml_attr_email) or auth.get_nameid()
    return provision(email, first(s.saml_attr_name), list(attrs.get(s.saml_attr_groups) or []), "saml")


def saml_metadata() -> str:
    try:
        from onelogin.saml2.settings import OneLogin_Saml2_Settings  # type: ignore
    except ImportError as exc:
        raise SSOError("SAML support requires the 'python3-saml' package.", 501) from exc
    st = OneLogin_Saml2_Settings(saml_settings(), sp_validation_only=True)
    md = st.get_sp_metadata()
    errs = st.validate_metadata(md)
    if errs:
        raise SSOError("Invalid SP metadata: " + ", ".join(errs), 500)
    return md.decode() if isinstance(md, bytes) else md
