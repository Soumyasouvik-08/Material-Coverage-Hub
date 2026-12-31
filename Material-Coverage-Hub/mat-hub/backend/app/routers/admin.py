"""Admin Console API: users, roles & feature permissions, rules / thresholds, alerts, audit log."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from ..db import get_db
from ..deps import current_user, require, require_any
from ..schemas import RoleIn, SettingsPatchIn, UserCreateIn, UserPatchIn
from ..security import public_user
from ..services.realtime import publish
from ..services import access, settings as settings_svc, shipments as ship_svc, users as users_svc
from ..services.store import store
from .mrp import stale_days

router = APIRouter(prefix="/api", tags=["admin"])
CONSOLE = ("console:users", "console:settings", "console:audit")


def _wrap(fn, *a, **k):
    try:
        return fn(*a, **k)
    except (access.AccessError, settings_svc.SettingsError) as e:
        raise HTTPException(422, str(e))


@router.get("/admin/meta")
def meta(_: dict = Depends(require_any(*CONSOLE))):
    return {
        "features": [{"key": k, "group": g, "label": l} for k, (g, l) in access.FEATURES.items()],
        "roles": [{"id": k, **v} for k, v in access.get_roles().items()],
        "metrics": [{"key": k, "label": v} for k, v in settings_svc.METRICS.items()],
        "limits": settings_svc.LIMITS,
        "sites": store.get().sites,
        "hpls": sorted({str(l[3]) for l in store.get().plan_lines}),
    }


# ---------------- users ----------------
def _other_active_admins(exclude_id: str) -> int:
    return sum(1 for u in get_db().users.find({"role": "admin", "active": True}) if u["_id"] != exclude_id)


@router.get("/admin/users")
def list_users(_: dict = Depends(require("console:users"))):
    return users_svc.list_users()


@router.post("/admin/users")
def create_user(body: UserCreateIn, admin: dict = Depends(require("console:users"))):
    u = users_svc.create_user(body.email, body.name, body.role, body.password, scope=body.scope.model_dump(),
                              grant=body.grant, deny=body.deny)
    users_svc.audit(admin["_id"], "user_create", {"email": u["email"], "role": u["role"]})
    return public_user(u)


@router.patch("/admin/users/{uid}")
def patch_user(uid: str, body: UserPatchIn, admin: dict = Depends(require("console:users"))):
    target = users_svc.get_by_id(uid)
    if not target:
        raise HTTPException(404, "User not found")
    demoting = (body.role is not None and body.role != "admin") or body.active is False
    if target["role"] == "admin" and demoting and _other_active_admins(uid) == 0:
        raise HTTPException(409, "At least one active administrator must remain.")
    users_svc.update_user(uid, body.role, body.active, body.name,
                          body.scope.model_dump() if body.scope else None, body.grant, body.deny, body.password)
    detail = body.model_dump(exclude_none=True)
    detail.pop("password", None)
    users_svc.audit(admin["_id"], "user_update", {"id": uid, "email": target["email"], **detail,
                                                   **({"passwordReset": True} if body.password else {})})
    return {"ok": True}


# ---------------- roles / feature permissions ----------------
@router.put("/admin/roles/{name}")
def put_role(name: str, body: RoleIn, admin: dict = Depends(require("console:users"))):
    _wrap(access.save_role, name, body.label, body.permissions)
    users_svc.audit(admin["_id"], "role_save", {"role": name, "permissions": body.permissions})
    return {"ok": True}


@router.delete("/admin/roles/{name}")
def del_role(name: str, admin: dict = Depends(require("console:users"))):
    _wrap(access.delete_role, name)
    users_svc.audit(admin["_id"], "role_delete", {"role": name})
    return {"ok": True}


# ---------------- rules & thresholds ----------------
@router.get("/admin/settings")
def get_settings_(_: dict = Depends(require("console:settings"))):
    return settings_svc.get()


@router.put("/admin/settings")
def put_settings(body: SettingsPatchIn, admin: dict = Depends(require("console:settings"))):
    new = _wrap(settings_svc.update, body.model_dump(exclude_none=True), admin["email"])
    users_svc.audit(admin["_id"], "settings_update", body.model_dump(exclude_none=True))
    publish({"type": "settings.updated", "by": admin["email"], "version": new["version"]})
    return new


@router.get("/admin/audit")
def audit(limit: int = 200, _: dict = Depends(require("console:audit"))):
    return users_svc.audit_log(min(max(limit, 1), 1000))


# ---------------- live alerts (evaluated from the alert rules) ----------------
@router.get("/alerts")
def alerts(user: dict = Depends(current_user)):
    cfg = settings_svc.get()
    can_mrp, can_ship = access.has(user, "mrp:view"), access.has(user, "shipments:view")
    metrics: dict = {}
    if can_mrp:
        s = store.shortage_summary()
        metrics["shortage_count"], metrics["critical_shortage_count"] = s["shortCount"], s["criticalCount"]
        metrics["stale_data_days"] = stale_days(store.uploads())
    if can_ship:
        rows = ship_svc.list_enriched(store.shortage_items(), cfg=cfg["shipments"])
        act = [r for r in rows if r["active"]]
        metrics["overdue_shipments"] = sum(1 for r in act if r["overdue"])
        metrics["high_risk_shipments"] = sum(1 for r in act if r["risk"] == "high")
        metrics["shortage_linked_shipments"] = sum(1 for r in act if r["shortageLinked"])
    return {"alerts": settings_svc.evaluate_rules(cfg, metrics), "metrics": metrics}
