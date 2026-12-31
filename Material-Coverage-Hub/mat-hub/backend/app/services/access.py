"""Feature permissions, roles and per-user data scope (the model behind the Admin Console)."""
from __future__ import annotations

from ..db import get_db

# key -> (group, label). The Admin Console renders this catalogue as the permission matrix.
FEATURES: dict[str, tuple[str, str]] = {
    "mrp:view": ("Planning", "View MRP: BOM Explorer, Shortage Radar, Where-Used, Analytics"),
    "shipments:view": ("Logistics", "View shipment tracking"),
    "shipments:write": ("Logistics", "Create / edit / import shipments and record events"),
    "ingest:bom": ("Data feeds", "Upload Master BOM"),
    "ingest:plan": ("Data feeds", "Upload Sales Plan"),
    "ingest:inventory": ("Data feeds", "Upload On-Hand Inventory"),
    "ingest:po": ("Data feeds", "Upload Open Purchase Orders"),
    "export": ("Reporting", "Export to Excel / PDF"),
    "console:users": ("Admin Console", "Manage users, roles and data scope"),
    "console:settings": ("Admin Console", "Edit rules, thresholds and alert rules"),
    "console:audit": ("Admin Console", "View the audit log"),
}
ALL = set(FEATURES)

DEFAULT_ROLES: dict[str, dict] = {
    "admin": {"label": "Administrator", "permissions": sorted(ALL), "locked": True},
    "planner": {"label": "Planner", "permissions": ["mrp:view", "shipments:view", "ingest:bom", "ingest:plan",
                                                     "ingest:inventory", "ingest:po", "export"]},
    "logistics": {"label": "Logistics", "permissions": ["mrp:view", "shipments:view", "shipments:write", "export"]},
    "viewer": {"label": "Viewer", "permissions": ["mrp:view", "shipments:view", "export"]},
}


class AccessError(ValueError):
    pass


def get_roles() -> dict[str, dict]:
    roles = {k: {**v, "builtin": True, "locked": v.get("locked", False)} for k, v in DEFAULT_ROLES.items()}
    for d in get_db().roles.find({}):
        name = d["_id"]
        if name in roles:
            if not roles[name]["locked"]:
                roles[name]["permissions"] = d.get("permissions", roles[name]["permissions"])
                roles[name]["label"] = d.get("label", roles[name]["label"])
        else:
            roles[name] = {"label": d.get("label", name), "permissions": d.get("permissions", []),
                           "builtin": False, "locked": False}
    return roles


def role_names() -> list[str]:
    return list(get_roles().keys())


def _clean(perms) -> list[str]:
    bad = [p for p in perms if p not in ALL]
    if bad:
        raise AccessError(f"Unknown permission(s): {', '.join(bad)}")
    return sorted(set(perms))


def save_role(name: str, label: str, permissions: list[str]) -> None:
    name = name.strip().lower()
    if not name.replace("_", "").replace("-", "").isalnum() or len(name) > 32:
        raise AccessError("Role id must be letters, digits, '-' or '_' (max 32).")
    cur = get_roles().get(name)
    if cur and cur["locked"]:
        raise AccessError("The administrator role is locked and always has every permission.")
    get_db().roles.replace_one({"_id": name}, {"_id": name, "label": label or name,
                                               "permissions": _clean(permissions)}, upsert=True)


def delete_role(name: str) -> None:
    roles = get_roles()
    if name not in roles:
        raise AccessError("Unknown role.")
    if roles[name]["builtin"]:
        raise AccessError("Built-in roles cannot be deleted (you can edit their permissions).")
    if get_db().users.count_documents({"role": name}):
        raise AccessError("Reassign the users of this role first.")
    get_db().roles.delete_many({"_id": name})


def effective_permissions(user: dict) -> set[str]:
    role = get_roles().get(user.get("role"))
    if not role:
        return set()
    if role["locked"]:
        return set(ALL)
    perms = set(role["permissions"]) | set(user.get("grant") or [])
    perms -= set(user.get("deny") or [])
    return perms & ALL


def has(user: dict, perm: str) -> bool:
    return perm in effective_permissions(user)


def scope_of(user: dict) -> dict:
    sc = user.get("scope") or {}
    return {"sites": [str(s) for s in sc.get("sites", []) if str(s).strip()],
            "hpls": [str(h) for h in sc.get("hpls", []) if str(h).strip()]}


def clean_scope(sc: dict | None) -> dict:
    sc = sc or {}
    return {"sites": sorted({str(s).strip() for s in sc.get("sites", []) if str(s).strip()}),
            "hpls": sorted({str(h).strip() for h in sc.get("hpls", []) if str(h).strip()})}


def clean_overrides(grant, deny) -> tuple[list[str], list[str]]:
    g, d = _clean(grant or []), _clean(deny or [])
    both = set(g) & set(d)
    if both:
        raise AccessError(f"Permission cannot be both granted and denied: {', '.join(sorted(both))}")
    return g, d
