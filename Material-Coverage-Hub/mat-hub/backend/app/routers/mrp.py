from __future__ import annotations

import re
from collections import OrderedDict
from threading import Lock

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import JSONResponse

from ..config import get_settings
from ..deps import current_user, require
from ..schemas import AnalysisParams, ExportIn, WhereUsedIn
from ..services import access, analysis, exporters, ingest, settings as settings_svc, users as users_svc
from ..services.excel_io import IngestError, read_rows
from ..services.mrp_engine import filter_explorer_rows, filter_radar_rows
from ..services.realtime import publish
from ..services.store import store

router = APIRouter(prefix="/api", tags=["mrp"])

_CACHE: "OrderedDict[tuple, dict]" = OrderedDict()
_LOCK = Lock()


def make_params(params: AnalysisParams, user: dict, cfg: dict | None = None) -> analysis.Params:
    cfg = cfg or settings_svc.get()
    return analysis.Params(params.model_dump(), access.scope_of(user), cfg["mrp"])


def cached_analysis(params: AnalysisParams, user: dict) -> dict:
    ds = store.get()
    cfg = settings_svc.get()
    sc = access.scope_of(user)
    key = (ds.version, cfg["version"], tuple(sc["sites"]), tuple(sc["hpls"]), *params.model_dump().values())
    with _LOCK:
        hit = _CACHE.get(key)
        if hit is not None:
            _CACHE.move_to_end(key)
            return hit
    result = analysis.analyze(ds, make_params(params, user, cfg))
    with _LOCK:
        _CACHE[key] = result
        while len(_CACHE) > 6:
            _CACHE.popitem(last=False)
    return result


def stale_days(uploads: dict) -> int | None:
    """Age in days of the OLDEST feed; None until all four feeds were uploaded at least once."""
    from datetime import datetime, timezone
    ats = [uploads.get(k, {}).get("at") for k in ("bom", "plan", "inventory", "po")]
    if not all(ats):
        return None
    oldest = min(datetime.fromisoformat(a) for a in ats)
    return max(0, (datetime.now(timezone.utc) - oldest).days)


@router.get("/data/meta")
def data_meta(_: dict = Depends(current_user)):
    ds = store.get()
    up = store.uploads()
    return {"meta": ds.meta, "version": ds.version, "empty": ds.is_empty, "uploads": up,
            "invPoItems": len(ds.inv_po), "staleDays": stale_days(up),
            "staleAfter": settings_svc.get()["ingest"]["stale_after_days"]}


@router.post("/mrp/analysis")
def mrp_analysis(body: AnalysisParams, user: dict = Depends(require("mrp:view"))):
    return JSONResponse(cached_analysis(body, user))


@router.post("/mrp/where-used")
def mrp_where_used(body: WhereUsedIn, user: dict = Depends(require("mrp:view"))):
    return analysis.where_used_payload(store.get(), make_params(body, user), body.component)


# ---------------- ingest ----------------
FEED_MAP = {"bom": ("bom", "save_bom"), "plan": ("plan", "save_plan"),
            "inventory": ("inventory", "save_inventory"), "po": ("po", "save_po")}


ROW_KEY = {"bom": "bomEdges", "plan": "planRows", "inventory": "invRows", "po": "poRows"}


@router.post("/ingest/{kind}")
def ingest_feed(kind: str, file: UploadFile = File(...), force: bool = False, user: dict = Depends(current_user)):
    if kind not in FEED_MAP:
        raise HTTPException(404, "Unknown feed. Use bom, plan, inventory or po.")
    if not access.has(user, f"ingest:{kind}"):
        raise HTTPException(403, f"Your account lacks the 'ingest:{kind}' permission.")
    cfg = settings_svc.get()["ingest"]
    max_mb = min(int(cfg["max_upload_mb"]), get_settings().max_upload_mb)
    limit = max_mb * 1024 * 1024
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, f"File exceeds {max_mb} MB.")
    try:
        rows, qdate = read_rows(content, file.filename or "")
        parsed = ingest.PARSERS[kind](rows)
    except (IngestError, ingest.EmptyFeed) as e:
        raise HTTPException(422, str(e))
    drop = float(cfg["max_row_drop_pct"])
    prev, new = int(store.get().meta.get(ROW_KEY[kind]) or 0), int(parsed["meta"][ROW_KEY[kind]])
    if drop > 0 and prev > 0 and new < prev * (1 - drop / 100.0) and not force:
        raise HTTPException(409, f"Row-count guard: this file has {new:,} rows vs {prev:,} currently loaded "
                                 f"(more than {drop:g}% fewer). Confirm to replace the data anyway.")
    if force:
        users_svc.audit(user["_id"], f"ingest_{kind}_forced", {"previous": prev, "new": new})
    meta = getattr(store, FEED_MAP[kind][1])(parsed, qdate, user["email"])
    users_svc.audit(user["_id"], f"ingest_{kind}", {"file": file.filename, "rows": len(rows)})
    publish({"type": "dataset.updated", "kind": kind, "by": user["email"]})
    ds = store.get()
    return {"ok": True, "kind": kind, "meta": meta, "version": ds.version, "rows": len(rows),
            "anchor": f"{ds.anchor_default[0]}-{ds.anchor_default[1]:02d}"}


@router.get("/ingest/templates/{kind}.xlsx")
def template(kind: str, _: dict = Depends(current_user)):
    if kind not in ingest.TEMPLATES:
        raise HTTPException(404, "Unknown template")
    return Response(exporters.template_xlsx(ingest.TEMPLATES[kind]),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="Template_{kind.upper()}.xlsx"'})


# ---------------- exports ----------------
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s)


@router.post("/export/mrp")
def export_mrp(body: ExportIn, user: dict = Depends(require("export"))):
    if not access.has(user, "mrp:view"):
        raise HTTPException(403, "Your account lacks the 'mrp:view' permission.")
    params = AnalysisParams(**{k: v for k, v in body.model_dump().items() if k in AnalysisParams.model_fields})
    res = cached_analysis(params, user)
    buckets = res["buckets"]
    short = buckets[0]["short"]
    hpl, grp = res["resolved"]["hpl"], res["resolved"]["group"]
    fgcode = res["resolved"]["fg"]
    scope_desc = f"{'All HPLs' if hpl == 'ALL' else 'HPL ' + hpl} • {'All Groups' if grp == 'ALL' else grp} • " \
                 f"Horizon {'Full Plan' if body.monthScope == 'ALL' else 'to ' + buckets[int(body.monthScope[1:])]['label']}"

    if body.report == "whereused":
        if not body.component:
            raise HTTPException(422, "component is required")
        wu = analysis.where_used_payload(store.get(), make_params(params, user), body.component)
        name = f"WhereUsed_{_safe(body.component)}"
        if body.format == "pdf":
            data, mt, ext = exporters.where_used_pdf(body.component, wu["matches"]), "application/pdf", "pdf"
        else:
            data, mt, ext = exporters.where_used_xlsx(body.component, wu["matches"]), XLSX, "xlsx"
        return _file(data, mt, f"{name}.{ext}")

    if body.report == "explorer":
        mrp = res["scoped"] if body.mode == "scope" else res["single"]
        rows = filter_explorer_rows(mrp["rows"], body.bomFilter, body.bomSearch)
        tag = f"{hpl}_{grp}" if body.mode == "scope" else fgcode
        name, sheet, title = f"BOM_Netted_{_safe(tag)}_{short}", "MultiLevel_BOM", "Multi-Level BOM & Netting"
    elif body.report == "radar":
        rows = filter_radar_rows(res["scoped"]["rows"], body.radarSearch, body.radarCat, body.radarStatus)
        name, sheet, title = f"Shortage_Radar_{_safe(hpl)}_{_safe(grp)}_{short}", "Shortage_Radar", "Scoped Shortage Radar"
    else:
        rows = res["scoped"]["rows"]
        name, sheet, title = f"Master_MRP_{_safe(hpl)}_{_safe(grp)}_{short}", "Scoped_MRP", "Master MRP"

    users_svc.audit(user["_id"], "export", {"report": body.report, "format": body.format, "rows": len(rows)})
    if body.format == "pdf":
        return _file(exporters.mrp_rows_pdf(title, f"{scope_desc} — {len(rows)} components", rows),
                     "application/pdf", f"{name}.pdf")
    return _file(exporters.mrp_rows_xlsx(rows, buckets, sheet), XLSX, f"{name}.xlsx")


def _file(data: bytes, media_type: str, filename: str) -> Response:
    return Response(data, media_type=media_type,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"',
                             "Access-Control-Expose-Headers": "Content-Disposition"})
