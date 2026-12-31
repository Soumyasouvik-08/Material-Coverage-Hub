import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.config import get_settings
from app.security import decode_token, hash_password, issue_pair, verify_password
from app.services import access, sso, users


def test_password_hash_roundtrip():
    h = hash_password("correct horse battery")
    assert verify_password("correct horse battery", h)
    assert not verify_password("wrong", h) and not verify_password("x", "garbage")
    assert h != hash_password("correct horse battery")          # unique salt


def test_user_lifecycle_and_lockout():
    u = users.create_user("Plan@Corp.com", "Plan Ner", "planner", "a-long-password")
    assert u["email"] == "plan@corp.com"
    with pytest.raises(users.AuthError):
        users.create_user("plan@corp.com", "dup", "viewer", "a-long-password")
    with pytest.raises(users.AuthError):
        users.create_user("x@corp.com", "short", "viewer", "short")
    with pytest.raises(users.AuthError):
        users.create_user("x@corp.com", "bad role", "root", "a-long-password")
    assert users.authenticate("plan@corp.com", "a-long-password")["_id"] == u["_id"]
    for _ in range(5):
        with pytest.raises(users.AuthError):
            users.authenticate("plan@corp.com", "nope", "1.2.3.4")
    with pytest.raises(users.AuthError) as e:
        users.authenticate("plan@corp.com", "a-long-password", "1.2.3.4")
    assert e.value.status == 429


def test_tokens_and_permissions():
    u = users.create_user("a@corp.com", "A", "viewer", "a-long-password")
    pair = issue_pair(u)
    assert decode_token(pair["accessToken"], "access")["role"] == "viewer"
    with pytest.raises(jwt.InvalidTokenError):
        decode_token(pair["refreshToken"], "access")                 # token-type confusion rejected
    expired = jwt.encode({"sub": "x", "type": "access", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
                         get_settings().jwt_secret, algorithm="HS256")
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_token(expired, "access")
    mk = lambda role, **k: {"role": role, **k}  # noqa: E731
    assert access.has(mk("planner"), "ingest:bom") and not access.has(mk("viewer"), "ingest:bom")
    assert access.has(mk("logistics"), "shipments:write") and not access.has(mk("planner"), "shipments:write")
    assert access.has(mk("admin"), "console:users") and not access.has(mk("logistics"), "console:users")


# ---------------- OIDC id-token verification ----------------
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _id_token(**over):
    s = get_settings()
    claims = {"iss": "https://idp.example", "aud": s.oidc_client_id, "sub": "u1", "iat": int(time.time()),
              "exp": int(time.time()) + 300, "nonce": "N1", "email": "sso@corp.com", "name": "Sso User",
              "groups": ["MatHub-Planners"]}
    claims.update(over)
    return jwt.encode(claims, KEY, algorithm="RS256")


@pytest.fixture
def oidc(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "oidc_issuer", "https://idp.example")
    monkeypatch.setattr(s, "oidc_client_id", "client-1")
    monkeypatch.setattr(s, "sso_role_map", {"MatHub-Admins": "admin", "MatHub-Planners": "planner"})
    return s


def test_oidc_id_token_validation(oidc):
    resolver = lambda tok: KEY.public_key()  # noqa: E731
    claims = sso.verify_id_token(_id_token(), "N1", resolver, issuer="https://idp.example")
    assert claims["email"] == "sso@corp.com"
    with pytest.raises(sso.SSOError):
        sso.verify_id_token(_id_token(), "OTHER", resolver, issuer="https://idp.example")      # nonce
    with pytest.raises(sso.SSOError):
        sso.verify_id_token(_id_token(aud="someone-else"), "N1", resolver, issuer="https://idp.example")
    with pytest.raises(sso.SSOError):
        sso.verify_id_token(_id_token(iss="https://evil"), "N1", resolver, issuer="https://idp.example")
    with pytest.raises(sso.SSOError):
        sso.verify_id_token(_id_token(exp=int(time.time()) - 3600), "N1", resolver, issuer="https://idp.example")
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(sso.SSOError):
        sso.verify_id_token(_id_token(), "N1", lambda t: other.public_key(), issuer="https://idp.example")


def test_sso_provisioning_and_role_mapping(oidc):
    email, name, groups = sso.claims_to_identity({"email": "New@Corp.com", "name": "N", "groups": ["MatHub-Admins", "MatHub-Planners"]})
    u = sso.provision(email, name, groups, "oidc")
    assert u["email"] == "new@corp.com" and u["role"] == "admin" and u["provider"] == "oidc" and u["pwd"] is None
    # role is re-synced from IdP groups on the next login
    again = sso.provision("new@corp.com", "N", ["MatHub-Planners"], "oidc")
    assert again["role"] == "planner" and users.count_users() == 1
    assert sso.map_role([]) == "viewer"
    with pytest.raises(sso.SSOError):
        sso.claims_to_identity({"email": "x@corp.com", "email_verified": False})


def test_sso_domain_allow_list_and_exchange_code(oidc, monkeypatch):
    monkeypatch.setattr(oidc, "sso_allowed_domains", ["corp.com"])
    with pytest.raises(sso.SSOError):
        sso.provision("who@other.com", "W", [], "oidc")
    u = sso.provision("ok@corp.com", "Ok", [], "oidc")
    code = sso.new_exchange_code(u["_id"])
    assert sso.redeem_exchange_code(code)["_id"] == u["_id"]
    with pytest.raises(sso.SSOError):
        sso.redeem_exchange_code(code)                                # single use
