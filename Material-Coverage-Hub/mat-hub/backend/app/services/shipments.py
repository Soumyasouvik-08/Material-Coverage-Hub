"""Shipment tracking domain: persistence, event ingestion, derived risk/ETA metrics,
and spreadsheet import. No seed data — shipments come from API, webhook or import."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

from ..db import get_db
from .jsutil import iso_date, js_or, js_str, parse_float
from .realtime import publish

STATUSES = ("planned", "in_transit", "at_port", "customs", "out_for_delivery", "delivered", "delayed",
            "exception", "cancelled")
MODES = ("sea", "air", "road", "rail", "courier")
DIRECTIONS = ("inbound", "outbound")
CLOSED = ("delivered", "cancelled")

_STATUS_ALIASES = {
    "in transit": "in_transit", "intransit": "in_transit", "transit": "in_transit", "shipped": "in_transit",
    "departed": "in_transit", "at port": "at_port", "port": "at_port", "arrived": "at_port",
    "customs hold": "customs", "customs clearance": "customs", "out for delivery": "out_for_delivery",
    "ofd": "out_for_delivery", "deliver": "delivered", "complete": "delivered", "completed": "delivered",
    "late": "delayed", "delay": "delayed", "problem": "exception", "damaged": "exception", "lost": "exception",
    "cancel": "cancelled", "canceled": "cancelled", "plan": "planned", "booked": "planned", "open": "planned",
}


class ShipmentError(ValueError):
    pass


def norm_status(v: Any, default: str | None = None) -> str | None:
    s = js_str(v).strip().lower()
    if not s:
        return default
    s2 = s.replace("-", "_")
    if s2 in STATUSES:
        return s2
    s3 = s.replace("_", " ")
    if s3 in _STATUS_ALIASES:
        return _STATUS_ALIASES[s3]
    raise ShipmentError(f"Unknown status '{v}'. Use one of: {', '.join(STATUSES)}")


def _coord(v: Any, lo: float, hi: float, what: str) -> float | None:
    if v is None or v == "":
        return None
    x = parse_float(v)
    if x != x or not (lo <= x <= hi):
        raise ShipmentError(f"Invalid {what}: {v}")
    return round(x, 5)


def _place(d: dict | None) -> dict:
    d = d or {}
    return {"name": js_str(d.get("name")).strip(), "code": js_str(d.get("code")).strip(),
            "country": js_str(d.get("country")).strip(),
            "lat": _coord(d.get("lat"), -90, 90, "latitude"), "lng": _coord(d.get("lng"), -180, 180, "longitude")}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _date_or_none(v: Any) -> str | None:
    if v in (None, ""):
        return None
    s = js_str(v).strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}T", s):          # keep full timestamps
        return s
    d = iso_date(v)
    if not d:
        raise ShipmentError(f"Invalid date: {v}")
    return d


def normalize(data: dict) -> dict:
    no = js_str(data.get("shipmentNo")).strip().upper()
    if not no:
        raise ShipmentError("shipmentNo is required.")
    mode = js_str(data.get("mode") or "road").strip().lower()
    if mode not in MODES:
        raise ShipmentError(f"mode must be one of {', '.join(MODES)}")
    direction = js_str(data.get("direction") or "inbound").strip().lower()
    if direction not in DIRECTIONS:
        raise ShipmentError("direction must be inbound or outbound")
    lines = []
    for ln in data.get("lines") or []:
        item = js_str(ln.get("item")).strip()
        if not item:
            continue
        qty = parse_float(ln.get("qty"))
        lines.append({"item": item, "qty": 0 if qty != qty else qty, "uom": js_str(ln.get("uom") or "EA").strip().upper()})
    return {
        "shipmentNo": no, "reference": js_str(data.get("reference")).strip(), "direction": direction, "mode": mode,
        "carrier": js_str(data.get("carrier")).strip(), "trackingNo": js_str(data.get("trackingNo")).strip(),
        "origin": _place(data.get("origin")), "destination": _place(data.get("destination")),
        "etd": _date_or_none(data.get("etd")), "eta": _date_or_none(data.get("eta")),
        "needBy": _date_or_none(data.get("needBy")),
        "status": norm_status(data.get("status"), "planned"), "lines": lines,
    }


# ---------------- CRUD ----------------

def upsert(data: dict, user: str, source: str = "api") -> tuple[dict, bool]:
    doc = normalize(data)
    col = get_db().shipments
    cur = col.find_one({"_id": doc["shipmentNo"]})
    now = _now().isoformat()
    created = cur is None
    if cur:
        # keep telemetry that the payload does not carry
        for k in ("lastPosition", "ata", "createdAt", "createdBy"):
            if cur.get(k) is not None:
                doc[k] = cur[k]
        for k in ("etd", "eta", "needBy"):
            if doc[k] is None and cur.get(k):
                doc[k] = cur[k]
        if not doc["lines"] and cur.get("lines"):
            doc["lines"] = cur["lines"]
        doc["_id"] = cur["_id"]
        doc["updatedAt"] = now
        col.replace_one({"_id": cur["_id"]}, doc)
    else:
        doc.update({"_id": doc["shipmentNo"], "createdAt": now, "updatedAt": now, "createdBy": user,
                    "source": source, "lastPosition": None, "ata": None})
        col.insert_one(doc)
    publish({"type": "shipment.upsert", "shipmentNo": doc["shipmentNo"], "created": created})
    return doc, created


def get(no: str) -> dict | None:
    return get_db().shipments.find_one({"_id": js_str(no).strip().upper()})


def delete(no: str) -> bool:
    no = js_str(no).strip().upper()
    col = get_db().shipments
    if not col.find_one({"_id": no}):
        return False
    col.delete_many({"_id": no})
    get_db().shipment_events.delete_many({"shipmentNo": no})
    publish({"type": "shipment.deleted", "shipmentNo": no})
    return True


def events(no: str, limit: int = 200) -> list[dict]:
    no = js_str(no).strip().upper()
    out = []
    for e in get_db().shipment_events.find({"shipmentNo": no}).sort("ts", -1).limit(limit):
        out.append({"id": e["_id"], **{k: v for k, v in e.items() if k != "_id"}})
    return out


def add_event(no: str, ev: dict, source: str = "api") -> dict:
    no = js_str(no).strip().upper()
    col = get_db().shipments
    sh = col.find_one({"_id": no})
    if not sh:
        raise ShipmentError(f"Shipment {no} not found.")
    ts = js_str(ev.get("ts")).strip() or _now().isoformat()
    try:
        datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ShipmentError(f"Invalid ts: {ts}") from exc
    status = norm_status(ev.get("status"), None)
    lat = _coord(ev.get("lat"), -90, 90, "latitude")
    lng = _coord(ev.get("lng"), -180, 180, "longitude")
    if (lat is None) != (lng is None):
        raise ShipmentError("lat and lng must be provided together.")
    doc = {"shipmentNo": no, "ts": ts, "status": status, "location": js_str(ev.get("location")).strip(),
           "lat": lat, "lng": lng, "note": js_str(ev.get("note")).strip()[:500], "source": source}
    import uuid
    doc["_id"] = uuid.uuid4().hex
    get_db().shipment_events.insert_one(doc)

    patch: dict[str, Any] = {"updatedAt": _now().isoformat()}
    newest = True
    last = sh.get("lastPosition")
    if last and last.get("ts") and last["ts"] > ts:
        newest = False                      # out-of-order event: stored, but does not move the shipment
    if newest:
        if status:
            patch["status"] = status
            if status == "delivered":
                patch["ata"] = ts[:10]
        if lat is not None:
            patch["lastPosition"] = {"lat": lat, "lng": lng, "ts": ts, "location": doc["location"]}
        elif doc["location"] and last:
            patch["lastPosition"] = {**last, "ts": ts, "location": doc["location"]}
    if ev.get("eta"):
        patch["eta"] = _date_or_none(ev["eta"])
    col.update_one({"_id": no}, {"$set": patch})
    publish({"type": "shipment.event", "shipmentNo": no, "status": patch.get("status", sh.get("status"))})
    return {"id": doc["_id"], **{k: v for k, v in doc.items() if k != "_id"}}


# ---------------- derived metrics ----------------

def _d(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date() if "T" in s else date.fromisoformat(s[:10])
    except ValueError:
        return None


DEFAULT_CFG = {"arriving_soon_days": 7, "late_grace_days": 0, "medium_risk_days": 7}


def enrich(sh: dict, shortage: set[str], today: date | None = None, cfg: dict | None = None) -> dict:
    cfg = {**DEFAULT_CFG, **(cfg or {})}
    today = today or _now().date()
    eta, need, etd = _d(sh.get("eta")), _d(sh.get("needBy")), _d(sh.get("etd"))
    status = sh.get("status", "planned")
    active = status not in CLOSED
    days_to_eta = (eta - today).days if eta else None
    overdue = bool(active and eta and eta + timedelta(days=cfg['late_grace_days']) < today)
    late_vs_need = bool(active and eta and need and eta > need)
    short_items = sorted({l["item"] for l in sh.get("lines", []) if l["item"].upper() in shortage})
    risk = "low"
    if active and (status == "exception" or overdue or late_vs_need):
        risk = "high"
    elif active and (status in ("delayed", "customs") or (short_items and days_to_eta is not None and days_to_eta <= cfg['medium_risk_days'])):
        risk = "medium"
    if status == "in_transit" and etd and eta and eta > etd:
        progress = max(0.02, min(0.98, (today - etd).days / max(1, (eta - etd).days)))
    else:
        progress = {"planned": 0.0, "at_port": 0.55, "customs": 0.7, "out_for_delivery": 0.92,
                    "delivered": 1.0, "delayed": 0.4, "exception": 0.4, "cancelled": 0.0}.get(status, 0.3)
    out = {k: v for k, v in sh.items() if k != "_id"}
    out.update({"id": sh["_id"], "active": active, "daysToEta": days_to_eta, "overdue": overdue,
                "lateVsNeedBy": late_vs_need, "risk": risk, "progress": round(progress, 3),
                "shortageItems": short_items, "shortageLinked": bool(short_items)})
    return out


def list_enriched(shortage: set[str], q: str = "", status: str = "", mode: str = "", direction: str = "",
                  risk: str = "", limit: int = 2000, cfg: dict | None = None) -> list[dict]:
    flt: dict[str, Any] = {}
    if status:
        flt["status"] = status
    if mode:
        flt["mode"] = mode
    if direction:
        flt["direction"] = direction
    rows = [enrich(d, shortage, cfg=cfg) for d in get_db().shipments.find(flt).sort("eta", 1).limit(limit)]
    if risk:
        rows = [r for r in rows if r["risk"] == risk]
    q = q.strip().lower()
    if q:
        def hay(r):
            parts = [r["shipmentNo"], r["reference"], r["carrier"], r["trackingNo"], r["origin"]["name"],
                     r["destination"]["name"], *[l["item"] for l in r["lines"]]]
            return " ".join(parts).lower()
        rows = [r for r in rows if q in hay(r)]
    return rows


def kpis(rows: list[dict], cfg: dict | None = None) -> dict:
    soon = {**DEFAULT_CFG, **(cfg or {})}["arriving_soon_days"]
    active = [r for r in rows if r["active"]]
    delivered = [r for r in rows if r["status"] == "delivered"]
    on_time = [r for r in delivered if r.get("ata") and r.get("eta") and r["ata"] <= r["eta"]]
    by_status: dict[str, int] = {}
    by_mode: dict[str, int] = {}
    by_week: dict[str, int] = {}
    for r in rows:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
        by_mode[r["mode"]] = by_mode.get(r["mode"], 0) + 1
    for r in active:
        e = _d(r.get("eta"))
        if e:
            wk = (e - timedelta(days=e.weekday())).isoformat()
            by_week[wk] = by_week.get(wk, 0) + 1
    return {
        "total": len(rows), "active": len(active),
        "inTransit": sum(1 for r in active if r["status"] == "in_transit"),
        "delayed": sum(1 for r in active if r["status"] in ("delayed", "exception") or r["overdue"]),
        "arriving7d": sum(1 for r in active if r["daysToEta"] is not None and 0 <= r["daysToEta"] <= soon),
        "shortageLinked": sum(1 for r in active if r["shortageLinked"]),
        "delivered": len(delivered),
        "onTimeRate": round(100 * len(on_time) / len(delivered), 1) if delivered else None,
        "byStatus": by_status, "byMode": by_mode, "etaByWeek": dict(sorted(by_week.items())),
    }


# ---------------- spreadsheet import ----------------

_COLS = {
    "shipmentNo": ("shipment no", "shipment number", "shipment", "shipment id", "asn", "bol"),
    "reference": ("reference", "po", "po number", "order", "order no"),
    "direction": ("direction",), "mode": ("mode", "transport mode"), "carrier": ("carrier", "forwarder"),
    "trackingNo": ("tracking no", "tracking number", "tracking", "container"),
    "o_name": ("origin", "origin name", "from"), "o_country": ("origin country",),
    "o_lat": ("origin lat", "origin latitude"), "o_lng": ("origin lng", "origin lon", "origin longitude"),
    "d_name": ("destination", "destination name", "to"), "d_country": ("destination country",),
    "d_lat": ("destination lat", "destination latitude"),
    "d_lng": ("destination lng", "destination lon", "destination longitude"),
    "etd": ("etd", "ship date", "departure"), "eta": ("eta", "arrival", "due date"),
    "needBy": ("need by", "need-by", "required date"), "status": ("status",),
    "item": ("item number", "item", "part number"), "qty": ("qty", "quantity"), "uom": ("uom", "um"),
}

TEMPLATE_COLUMNS = ["Shipment No", "Reference", "Direction", "Mode", "Carrier", "Tracking No", "Origin",
                    "Origin Country", "Origin Lat", "Origin Lng", "Destination", "Destination Country",
                    "Destination Lat", "Destination Lng", "ETD", "ETA", "Need By", "Status", "Item Number",
                    "Qty", "UOM"]


def import_rows(rows: list[dict], user: str) -> dict:
    lowered = [{str(k).strip().lower(): v for k, v in r.items()} for r in rows]

    def g(r: dict, key: str):
        for alias in _COLS[key]:
            if alias in r and r[alias] not in (None, ""):
                return r[alias]
        return None

    grouped: dict[str, dict] = {}
    errors: list[dict] = []
    for i, r in enumerate(lowered, start=2):
        no = js_str(g(r, "shipmentNo")).strip().upper()
        if not no:
            if any(v not in (None, "") for v in r.values()):
                errors.append({"row": i, "error": "Missing Shipment No"})
            continue
        sh = grouped.setdefault(no, {
            "shipmentNo": no, "reference": g(r, "reference"), "direction": g(r, "direction"), "mode": g(r, "mode"),
            "carrier": g(r, "carrier"), "trackingNo": g(r, "trackingNo"),
            "origin": {"name": g(r, "o_name"), "country": g(r, "o_country"), "lat": g(r, "o_lat"), "lng": g(r, "o_lng")},
            "destination": {"name": g(r, "d_name"), "country": g(r, "d_country"), "lat": g(r, "d_lat"), "lng": g(r, "d_lng")},
            "etd": g(r, "etd"), "eta": g(r, "eta"), "needBy": g(r, "needBy"), "status": g(r, "status"),
            "lines": [], "_row": i,
        })
        item = g(r, "item")
        if item:
            sh["lines"].append({"item": item, "qty": g(r, "qty") or 0, "uom": g(r, "uom") or "EA"})

    created = updated = 0
    for no, sh in grouped.items():
        row = sh.pop("_row")
        try:
            _, was_new = upsert(sh, user, source="import")
            created += was_new
            updated += (not was_new)
        except ShipmentError as exc:
            errors.append({"row": row, "shipmentNo": no, "error": str(exc)})
    return {"created": created, "updated": updated, "errors": errors[:200], "errorCount": len(errors)}
