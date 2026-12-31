from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Response, UploadFile, WebSocket, WebSocketDisconnect

from ..config import get_settings
from ..deps import current_user, require
from ..schemas import CarrierBatchIn, CarrierEventIn, EventIn, ShipmentIn
from ..security import decode_token
from ..services import access, exporters, settings as settings_svc, shipments as svc, users as users_svc
from ..services.excel_io import IngestError, read_rows
from ..services.realtime import hub
from ..services.store import store

router = APIRouter(prefix="/api", tags=["shipments"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _file(data: bytes, mt: str, name: str) -> Response:
    return Response(data, media_type=mt, headers={"Content-Disposition": f'attachment; filename="{name}"',
                                                  "Access-Control-Expose-Headers": "Content-Disposition"})


def _guard(fn, *a, **k):
    try:
        return fn(*a, **k)
    except svc.ShipmentError as e:
        raise HTTPException(422, str(e))


def _cfg() -> dict:
    return settings_svc.get()["shipments"]


@router.get("/shipments")
def list_shipments(q: str = "", status: str = "", mode: str = "", direction: str = "", risk: str = "",
                   _: dict = Depends(require("shipments:view"))):
    cfg = _cfg()
    rows = svc.list_enriched(store.shortage_items(), q, status, mode, direction, risk, cfg=cfg)
    all_rows = rows if not (q or status or mode or direction or risk) else svc.list_enriched(store.shortage_items(), cfg=cfg)
    return {"items": rows, "kpis": svc.kpis(all_rows, cfg)}


@router.get("/shipments/template.xlsx")
def shipments_template(_: dict = Depends(require("shipments:view"))):
    return _file(exporters.template_xlsx(svc.TEMPLATE_COLUMNS), XLSX, "Template_SHIPMENTS.xlsx")


@router.get("/shipments/export")
def shipments_export(format: str = Query("xlsx", pattern="^(xlsx|pdf)$"), q: str = "", status: str = "",
                     mode: str = "", direction: str = "", risk: str = "", _: dict = Depends(require("export"))):
    rows = svc.list_enriched(store.shortage_items(), q, status, mode, direction, risk, cfg=_cfg())
    if format == "pdf":
        return _file(exporters.shipments_pdf(rows), "application/pdf", "Shipments.pdf")
    return _file(exporters.shipments_xlsx(rows), XLSX, "Shipments.xlsx")


@router.post("/shipments/import")
def shipments_import(file: UploadFile = File(...), user: dict = Depends(require("shipments:write"))):
    content = file.file.read(min(settings_svc.get()["ingest"]["max_upload_mb"], get_settings().max_upload_mb) * 1024 * 1024 + 1)
    try:
        rows, _qd = read_rows(content, file.filename or "")
    except IngestError as e:
        raise HTTPException(422, str(e))
    res = svc.import_rows(rows, user["email"])
    users_svc.audit(user["_id"], "shipments_import", {"file": file.filename, **{k: res[k] for k in ("created", "updated", "errorCount")}})
    return res


@router.post("/shipments")
def upsert_shipment(body: ShipmentIn, user: dict = Depends(require("shipments:write"))):
    doc, created = _guard(svc.upsert, body.model_dump(), user["email"])
    return {"created": created, "shipment": svc.enrich(doc, store.shortage_items(), cfg=_cfg())}


@router.get("/shipments/{no}")
def get_shipment(no: str, _: dict = Depends(require("shipments:view"))):
    sh = svc.get(no)
    if not sh:
        raise HTTPException(404, "Shipment not found")
    return {"shipment": svc.enrich(sh, store.shortage_items(), cfg=_cfg()), "events": svc.events(no)}


@router.delete("/shipments/{no}")
def delete_shipment(no: str, user: dict = Depends(require("shipments:write"))):
    if not svc.delete(no):
        raise HTTPException(404, "Shipment not found")
    users_svc.audit(user["_id"], "shipment_delete", {"shipmentNo": no})
    return {"ok": True}


@router.post("/shipments/{no}/events")
def post_event(no: str, body: EventIn, user: dict = Depends(require("shipments:write"))):
    ev = _guard(svc.add_event, no, body.model_dump(), "user:" + user["email"])
    return {"event": ev, "shipment": svc.enrich(svc.get(no), store.shortage_items(), cfg=_cfg())}


# ---------------- carrier / TMS webhook (API key, no user session) ----------------

def _carrier(x_api_key: str | None) -> str:
    keys = get_settings().carrier_api_keys
    if x_api_key:
        for name, secret in keys.items():
            if hmac.compare_digest(str(secret), x_api_key):
                return name
    raise HTTPException(401, "Invalid or missing X-API-Key")


@router.post("/integrations/carrier-events")
def carrier_event(body: CarrierBatchIn | CarrierEventIn, x_api_key: str | None = Header(default=None)):
    carrier = _carrier(x_api_key)
    events = body.events if isinstance(body, CarrierBatchIn) else [body]
    accepted, rejected = 0, []
    for ev in events:
        d = ev.model_dump()
        try:
            svc.add_event(d.pop("shipmentNo"), d, source=f"carrier:{carrier}")
            accepted += 1
        except svc.ShipmentError as e:
            rejected.append({"shipmentNo": ev.shipmentNo, "error": str(e)})
    return {"accepted": accepted, "rejected": rejected}


# ---------------- live updates ----------------

@router.websocket("/ws")
async def ws_endpoint(ws: WebSocket, token: str = ""):
    try:
        payload = decode_token(token, "access")
        user = users_svc.get_by_id(payload["sub"])
        if not user or not user.get("active", True) or not (access.has(user, "mrp:view") or access.has(user, "shipments:view")):
            raise ValueError("denied")
    except Exception:  # noqa: BLE001
        await ws.close(code=4401)
        return
    await hub.connect(ws)
    try:
        while True:
            msg = await ws.receive_text()           # keep-alive pings from the client
            if msg == "ping":
                await ws.send_text('{"type":"pong"}')
    except WebSocketDisconnect:
        pass
    finally:
        hub.disconnect(ws)
