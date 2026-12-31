"""Admin-editable rules & thresholds (single document, versioned)."""
from __future__ import annotations

import copy
import uuid
from datetime import datetime, timezone

from ..db import get_db

METRICS = {
    "shortage_count": "Components in shortage",
    "critical_shortage_count": "Components in CRITICAL shortage",
    "overdue_shipments": "Overdue active shipments",
    "high_risk_shipments": "High-risk active shipments",
    "shortage_linked_shipments": "Active shipments carrying shortage items",
    "stale_data_days": "Days since the oldest data feed was refreshed",
}

DEFAULTS: dict = {
    # 0 / 0 / 0 reproduces the original hub's netting exactly
    "mrp": {
        "safety_buffer_pct": 0.0,        # net requirement is inflated by this % before comparing with supply
        "shortage_tolerance_pct": 0.0,   # shortages ≤ this % of the netted requirement are treated as covered
        "shortage_min_qty": 0.0,         # shortages ≤ this absolute quantity are treated as covered
        "critical_shortage_pct": 50.0,   # shortage ≥ this % of the requirement => CRITICAL
    },
    "shipments": {
        "arriving_soon_days": 7,         # "Arriving ≤ N days" KPI
        "late_grace_days": 0,            # overdue only after ETA + N days
        "medium_risk_days": 7,           # shortage-carrying shipment turns medium risk when ETA within N days
    },
    "ingest": {
        "max_row_drop_pct": 0.0,         # 0 = off. Block an upload that has this % fewer rows than the current feed
        "max_upload_mb": 100,
        "stale_after_days": 7,           # data older than this is flagged stale
    },
    "alert_rules": [],
}

LIMITS = {
    "mrp": {"safety_buffer_pct": (0, 500), "shortage_tolerance_pct": (0, 100), "shortage_min_qty": (0, 1e9),
            "critical_shortage_pct": (1, 100)},
    "shipments": {"arriving_soon_days": (1, 90), "late_grace_days": (0, 60), "medium_risk_days": (1, 90)},
    "ingest": {"max_row_drop_pct": (0, 100), "max_upload_mb": (1, 500), "stale_after_days": (1, 365)},
}


class SettingsError(ValueError):
    pass


def _doc() -> dict:
    return get_db().settings.find_one({"_id": "app"}) or {}


def get() -> dict:
    """Defaults overlaid with stored values (always a complete structure)."""
    out = copy.deepcopy(DEFAULTS)
    d = _doc()
    for sec in ("mrp", "shipments", "ingest"):
        out[sec].update({k: v for k, v in (d.get(sec) or {}).items() if k in out[sec]})
    out["alert_rules"] = d.get("alert_rules", [])
    out["version"] = int(d.get("version", 0))
    return out


def version() -> int:
    return int(_doc().get("version", 0))


def _num(sec: str, key: str, v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise SettingsError(f"{sec}.{key} must be a number.")
    lo, hi = LIMITS[sec][key]
    if not (lo <= x <= hi):
        raise SettingsError(f"{sec}.{key} must be between {lo:g} and {hi:g}.")
    return int(x) if isinstance(DEFAULTS[sec][key], int) else x


def clean_rule(r: dict) -> dict:
    metric = r.get("metric")
    if metric not in METRICS:
        raise SettingsError(f"Unknown metric '{metric}'.")
    op = r.get("op", ">")
    if op not in (">", ">=", "<", "<="):
        raise SettingsError("op must be one of > >= < <=")
    sev = r.get("severity", "warning")
    if sev not in ("info", "warning", "critical"):
        raise SettingsError("severity must be info, warning or critical")
    try:
        val = float(r.get("value"))
    except (TypeError, ValueError):
        raise SettingsError("Rule value must be a number.")
    name = str(r.get("name") or METRICS[metric]).strip()[:80]
    return {"id": r.get("id") or uuid.uuid4().hex[:8], "name": name, "metric": metric, "op": op, "value": val,
            "severity": sev, "enabled": bool(r.get("enabled", True))}


def update(patch: dict, user: str) -> dict:
    cur = get()
    new = {sec: dict(cur[sec]) for sec in ("mrp", "shipments", "ingest")}
    for sec in new:
        for k, v in (patch.get(sec) or {}).items():
            if k not in new[sec]:
                raise SettingsError(f"Unknown setting {sec}.{k}")
            new[sec][k] = _num(sec, k, v)
    rules = [clean_rule(r) for r in patch["alert_rules"]] if "alert_rules" in patch else cur["alert_rules"]
    if len(rules) > 50:
        raise SettingsError("At most 50 alert rules.")
    get_db().settings.replace_one({"_id": "app"}, {
        "_id": "app", **new, "alert_rules": rules, "version": cur["version"] + 1,
        "updatedBy": user, "updatedAt": datetime.now(timezone.utc).isoformat()}, upsert=True)
    return get()


def evaluate_rules(settings: dict, metrics: dict) -> list[dict]:
    ops = {">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "<": lambda a, b: a < b, "<=": lambda a, b: a <= b}
    out = []
    for r in settings["alert_rules"]:
        v = metrics.get(r["metric"])
        if not r.get("enabled", True) or v is None:
            continue
        if ops[r["op"]](v, r["value"]):
            out.append({"id": r["id"], "name": r["name"], "severity": r["severity"], "metric": r["metric"],
                        "op": r["op"], "threshold": r["value"], "value": v})
    order = {"critical": 0, "warning": 1, "info": 2}
    return sorted(out, key=lambda a: order[a["severity"]])
