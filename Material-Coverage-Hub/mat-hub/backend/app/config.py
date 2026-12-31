from __future__ import annotations

import json
import logging
import os
import secrets
from dataclasses import dataclass, field

log = logging.getLogger("mathub")


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def _bool(name: str, default: bool = False) -> bool:
    return _env(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _json(name: str, default):
    raw = _env(name)
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        log.warning("%s is not valid JSON; ignoring", name)
        return default


@dataclass
class Settings:
    env: str = field(default_factory=lambda: _env("APP_ENV", "development"))
    db_backend: str = field(default_factory=lambda: _env("DB_BACKEND", "mongo"))     # mongo | memory
    mongo_uri: str = field(default_factory=lambda: _env("MONGO_URI", "mongodb://localhost:27017"))
    mongo_db: str = field(default_factory=lambda: _env("MONGO_DB", "material_hub"))

    jwt_secret: str = field(default_factory=lambda: _env("JWT_SECRET"))
    jwt_algorithm: str = "HS256"
    access_ttl_min: int = field(default_factory=lambda: int(_env("ACCESS_TTL_MIN", "30")))
    refresh_ttl_days: int = field(default_factory=lambda: int(_env("REFRESH_TTL_DAYS", "7")))

    cors_origins: list = field(default_factory=lambda: [o.strip() for o in _env("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()])
    frontend_url: str = field(default_factory=lambda: _env("FRONTEND_URL", "http://localhost:5173"))

    bootstrap_admin_email: str = field(default_factory=lambda: _env("ADMIN_EMAIL"))
    bootstrap_admin_password: str = field(default_factory=lambda: _env("ADMIN_PASSWORD"))
    allow_local_login: bool = field(default_factory=lambda: _bool("ALLOW_LOCAL_LOGIN", True))

    # --- SSO (OIDC) ---
    oidc_issuer: str = field(default_factory=lambda: _env("OIDC_ISSUER"))
    oidc_client_id: str = field(default_factory=lambda: _env("OIDC_CLIENT_ID"))
    oidc_client_secret: str = field(default_factory=lambda: _env("OIDC_CLIENT_SECRET"))
    oidc_redirect_uri: str = field(default_factory=lambda: _env("OIDC_REDIRECT_URI", "http://localhost:8000/api/auth/oidc/callback"))
    oidc_scopes: str = field(default_factory=lambda: _env("OIDC_SCOPES", "openid profile email"))
    sso_groups_claim: str = field(default_factory=lambda: _env("SSO_GROUPS_CLAIM", "groups"))
    sso_role_map: dict = field(default_factory=lambda: _json("SSO_ROLE_MAP", {}))
    sso_default_role: str = field(default_factory=lambda: _env("SSO_DEFAULT_ROLE", "viewer"))
    sso_allowed_domains: list = field(default_factory=lambda: [d.strip().lower() for d in _env("SSO_ALLOWED_DOMAINS").split(",") if d.strip()])

    # --- SSO (SAML 2.0) ---
    saml_sp_entity_id: str = field(default_factory=lambda: _env("SAML_SP_ENTITY_ID"))
    saml_sp_acs_url: str = field(default_factory=lambda: _env("SAML_SP_ACS_URL", "http://localhost:8000/api/auth/saml/acs"))
    saml_idp_entity_id: str = field(default_factory=lambda: _env("SAML_IDP_ENTITY_ID"))
    saml_idp_sso_url: str = field(default_factory=lambda: _env("SAML_IDP_SSO_URL"))
    saml_idp_x509_cert: str = field(default_factory=lambda: _env("SAML_IDP_X509_CERT"))
    saml_attr_email: str = field(default_factory=lambda: _env("SAML_ATTR_EMAIL", "email"))
    saml_attr_name: str = field(default_factory=lambda: _env("SAML_ATTR_NAME", "displayName"))
    saml_attr_groups: str = field(default_factory=lambda: _env("SAML_ATTR_GROUPS", "groups"))

    # --- carrier / TMS webhook keys: JSON {"carrier-name": "secret"} ---
    carrier_api_keys: dict = field(default_factory=lambda: _json("CARRIER_API_KEYS", {}))

    max_upload_mb: int = field(default_factory=lambda: int(_env("MAX_UPLOAD_MB", "100")))

    def __post_init__(self) -> None:
        if not self.jwt_secret:
            if self.env == "production":
                raise RuntimeError("JWT_SECRET must be set in production")
            self.jwt_secret = secrets.token_urlsafe(48)
            log.warning("JWT_SECRET not set — using an ephemeral key (tokens die on restart).")

    @property
    def oidc_enabled(self) -> bool:
        return bool(self.oidc_issuer and self.oidc_client_id)

    @property
    def saml_enabled(self) -> bool:
        return bool(self.saml_sp_entity_id and self.saml_idp_sso_url and self.saml_idp_x509_cert)


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings() -> None:  # tests
    global _settings
    _settings = None
