import io
from datetime import date, timedelta

import pytest
from openpyxl import load_workbook

from app.services import exporters, ingest, shipments as sh
from app.services.excel_io import read_rows
from app.services.store import store
from tests.helpers import BOM_HEADERS, BOM_ROWS, PLAN_HEADERS, xlsx_bytes
from tests.test_ingest_mrp import load_all


def today(delta=0):
    return (date.today() + timedelta(days=delta)).isoformat()


def mk(no="sh-1", **over):
    d = {"shipmentNo": no, "reference": "PO-9", "direction": "inbound", "mode": "sea", "carrier": "Maersk",
         "origin": {"name": "Shanghai", "country": "CN", "lat": 31.23, "lng": 121.47},
         "destination": {"name": "Pune", "country": "IN", "lat": 18.52, "lng": 73.85},
         "etd": today(-10), "eta": today(5), "needBy": today(10), "status": "in_transit",
         "lines": [{"item": "BUY1", "qty": 50, "uom": "ea"}]}
    d.update(over)
    return d


def test_upsert_validation_and_idempotency():
    doc, created = sh.upsert(mk(), "u")
    assert created and doc["shipmentNo"] == "SH-1" and doc["lines"][0]["uom"] == "EA"
    _, created2 = sh.upsert(mk(reference="PO-10"), "u")
    assert not created2 and sh.get("sh-1")["reference"] == "PO-10"
    for bad in ({"mode": "teleport"}, {"status": "lost-at-sea?"}, {"direction": "sideways"},
                {"origin": {"lat": 95, "lng": 0}}, {"eta": "not-a-date"}, {"shipmentNo": " "}):
        with pytest.raises(sh.ShipmentError):
            sh.upsert(mk(**bad), "u")


def test_events_update_state_and_ignore_out_of_order():
    sh.upsert(mk(), "u")
    sh.add_event("SH-1", {"ts": "2026-12-01T10:00:00+00:00", "status": "at_port", "lat": 1.3, "lng": 103.8, "location": "Singapore"})
    cur = sh.get("SH-1")
    assert cur["status"] == "at_port" and cur["lastPosition"]["location"] == "Singapore"
    sh.add_event("SH-1", {"ts": "2026-11-20T10:00:00+00:00", "status": "in_transit", "lat": 5, "lng": 5})   # older
    assert sh.get("SH-1")["status"] == "at_port"
    assert len(sh.events("SH-1")) == 2
    sh.add_event("SH-1", {"ts": "2026-12-10T08:00:00+00:00", "status": "delivered"})
    cur = sh.get("SH-1")
    assert cur["status"] == "delivered" and cur["ata"] == "2026-12-10"
    with pytest.raises(sh.ShipmentError):
        sh.add_event("SH-1", {"lat": 10})                                    # lat without lng
    with pytest.raises(sh.ShipmentError):
        sh.add_event("NOPE", {"status": "delivered"})


def test_risk_enrichment_and_shortage_link():
    load_all()                                         # BUY1 is in shortage for the loaded plan
    assert "BUY1" in store.shortage_items()
    sh.upsert(mk("A", eta=today(3)), "u")                                           # shortage item arriving soon -> medium
    sh.upsert(mk("B", eta=today(-2)), "u")                                          # overdue -> high
    sh.upsert(mk("C", eta=today(12), needBy=today(8), lines=[{"item": "OTHER", "qty": 1}]), "u")   # later than need-by -> high
    sh.upsert(mk("D", status="delivered", eta=today(-1)), "u")
    rows = {r["shipmentNo"]: r for r in sh.list_enriched(store.shortage_items())}
    assert rows["A"]["risk"] == "medium" and rows["A"]["shortageLinked"]
    assert rows["B"]["risk"] == "high" and rows["B"]["overdue"]
    assert rows["C"]["risk"] == "high" and rows["C"]["lateVsNeedBy"] and not rows["C"]["shortageLinked"]
    assert rows["D"]["risk"] == "low" and not rows["D"]["active"]
    k = sh.kpis(list(rows.values()))
    assert k["total"] == 4 and k["active"] == 3 and k["delivered"] == 1 and k["shortageLinked"] == 2
    assert [r["shipmentNo"] for r in sh.list_enriched(set(), risk="high")] == ["B", "C"]
    assert [r["shipmentNo"] for r in sh.list_enriched(set(), q="buy1")] != []


def test_spreadsheet_import_groups_lines():
    data = xlsx_bytes([sh.TEMPLATE_COLUMNS,
                       ["S-100", "PO1", "inbound", "air", "DHL", "T1", "Shenzhen", "CN", 22.5, 114.1, "Pune", "IN", 18.5, 73.8, today(-1), today(4), today(9), "In Transit", "BUY1", 10, "EA"],
                       ["S-100", "PO1", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "BUY2", 5, "EA"],
                       ["", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "ORPHAN", 1, "EA"],
                       ["S-101", "PO2", "inbound", "boat", "X", "", "A", "", "", "", "B", "", "", "", "", today(4), "", "planned", "I", 1, "EA"]])
    rows, _ = read_rows(data, "ship.xlsx")
    res = sh.import_rows(rows, "u")
    assert res["created"] == 1 and res["errorCount"] == 2                      # orphan row + invalid mode
    s = sh.get("S-100")
    assert [l["item"] for l in s["lines"]] == ["BUY1", "BUY2"] and s["status"] == "in_transit" and s["mode"] == "air"


def test_exports_are_valid_files():
    load_all()
    sh.upsert(mk(), "u")
    from app.services.analysis import Params, analyze
    res = analyze(store.get(), Params({"anchor": "2026-11"}))
    xb = exporters.mrp_rows_xlsx(res["scoped"]["rows"], res["buckets"], "MRP")
    ws = load_workbook(io.BytesIO(xb)).active
    assert ws.max_row == len(res["scoped"]["rows"]) + 1 and ws["B1"].value == "Component"
    assert ws.cell(1, 16).value.startswith("Net Req (Past + Nov-26)")
    assert exporters.mrp_rows_pdf("T", "S", res["scoped"]["rows"]).startswith(b"%PDF")
    rows = sh.list_enriched(store.shortage_items())
    assert load_workbook(io.BytesIO(exporters.shipments_xlsx(rows))).active["A2"].value == "SH-1"
    assert exporters.shipments_pdf(rows).startswith(b"%PDF")
    assert load_workbook(io.BytesIO(exporters.template_xlsx(ingest.TEMPLATES["po"]))).sheetnames == ["Data", "Info"]
