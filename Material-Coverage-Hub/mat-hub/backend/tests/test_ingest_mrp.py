import pytest

from app.services import ingest
from app.services.analysis import Params, analyze
from app.services.dataset import Dataset, detect_anchor_month, map_date_to_bucket_idx
from app.services.excel_io import IngestError, read_rows
from app.services.store import store
from tests.helpers import BOM_HEADERS, BOM_ROWS, PLAN_HEADERS, xlsx_bytes


def load_all():
    rows, q = read_rows(xlsx_bytes([BOM_HEADERS] + BOM_ROWS, info_query_date="2026-11-29"), "bom.xlsx")
    assert q == "2026-11-29"
    store.save_bom(ingest.parse_master_bom(rows), q, "t")
    plan = [PLAN_HEADERS,
            ["49560", "SO1", "FG1", "Finished good", "12.0", "GRP-A", "ACME", "2026-11-10", "2026-11-20", 100, 40, 2.0, "USD"],
            ["49560", "SO2", "FG1", "Finished good", "12", "GRP-A", "ACME", "2026-12-05", "2027-02-10", 50, 0, 2.0, "EUR"],
            ["49560", "SO3", "FG1", "Finished good", "12", "GRP-A", "ACME", "2026-11-01", "2026-11-01", 10, 30, 1, "USD"]]  # over-invoiced -> 0
    rows, q = read_rows(xlsx_bytes(plan, info_query_date="2026-11-29"), "plan.xlsx")
    store.save_plan(ingest.parse_plan(rows), q, "t")
    inv = [["Item Number", "Site", "Qty On Hand - Inv Detail"], ["STAMP1", "49560", 60], ["stamp1x", "49560", 1],
           ["STAMP1", "49540", 40], ["STRIP", "49560", 5]]
    rows, q = read_rows(xlsx_bytes(inv), "inv.xlsx")
    store.save_inventory(ingest.parse_inventory(rows), q, "t")
    po = [["Item Number", "Quantity Open"], ["STRIP", 1000], ["BUY1", 30], ["STAMP1", 500]]
    rows, q = read_rows(xlsx_bytes(po), "po.xlsx")
    store.save_po(ingest.parse_po(rows), q, "t")
    return store.get()


def test_bom_parsing_rules():
    rows, _ = read_rows(xlsx_bytes([BOM_HEADERS] + BOM_ROWS), "b.xlsx")
    p = ingest.parse_master_bom(rows)
    edges = p["trees"]["FG1"]
    comps = [e[2] for e in edges]
    assert comps == ["STAMP1", "STRIP", "BUY1"]                     # alternate branch, scrap credit, other site dropped
    assert p["meta"]["bomSkippedAlt"] == 2 and p["meta"]["bomSkippedNeg"] == 1
    strip = [e for e in edges if e[2] == "STRIP"][0]
    assert strip[5] == pytest.approx(0.5 / 0.8)                      # 20% scrap -> /0.8
    assert p["comp_meta"]["STRIP"][5] == "Copper / Metal Strip (RM)" and p["comp_meta"]["STRIP"][6] == 1
    assert p["comp_meta"]["STAMP1"][5] == "Stamping"                 # has strip child
    assert p["comp_meta"]["BUY1"][5] == "Purchased Component"


def test_plan_parsing_and_buckets():
    ds = load_all()
    lines = {l[0]: l for l in ds.plan_lines}
    assert lines["SO1"][11] == 60 and lines["SO3"][11] == 0         # max(0, ordered - invoiced)
    assert lines["SO1"][3] == "12"                                   # '12.0' normalised
    assert lines["SO2"][12] == pytest.approx(50 * 2 * 1.08)          # EUR -> USD eq.
    assert map_date_to_bucket_idx("2026-10-01", (2026, 11)) == 0     # past rolls into b0
    assert map_date_to_bucket_idx("2027-02-10", (2026, 11)) == 3
    assert map_date_to_bucket_idx("2028-01-01", (2026, 11)) == 5


def test_anchor_detection():
    from datetime import datetime, timezone
    now = datetime(2026, 12, 30, tzinfo=timezone.utc)
    lines = [["", "", "", "", "", "", "", "", "2026-11-10"]]
    assert detect_anchor_month(lines, "2026-11-29", now) == (2026, 11)      # no demand this month -> query month
    lines2 = lines + [["", "", "", "", "", "", "", "", "2026-12-10"]]
    assert detect_anchor_month(lines2, "2026-11-29", now) == (2026, 12)     # demand in current month -> roll


def test_multilevel_netting_semantics():
    ds = load_all()
    res = analyze(ds, Params({"anchor": "2026-11"}))
    assert res["resolved"]["fg"] == "FG1"
    rows = {r["code"]: r for r in res["scoped"]["rows"]}
    # FG1 open: 60 (Nov) + 50 (b3) = 110
    stamp, strip, buy = rows["STAMP1"], rows["STRIP"], rows["BUY1"]
    assert stamp["cumNetReq"] == pytest.approx(220)                          # 110 * 2
    assert stamp["onHand"] == 100.0 and stamp["status"] == "SHORTAGE" and stamp["shortage"] == pytest.approx(120)
    assert stamp["openPO"] == 0                                               # PO never applies to L parts
    # intermediate stock nets first: 220 gross STAMP1, 100 on hand -> only 120 explode to STRIP
    f = 0.5 / 0.8
    assert strip["cumUnnetReq"] == pytest.approx(220 * f)
    assert strip["cumNetReq"] == pytest.approx(120 * f)
    assert strip["savedByParent"] == pytest.approx(100 * f)
    assert strip["openPO"] == 1000 and strip["status"] == "PO_COVERED"
    assert buy["openPO"] == 30 and buy["shortage"] == pytest.approx(110 - 30)
    assert buy["status"] == "SHORTAGE"
    assert res["scoped"]["shortCount"] >= 1


def test_netting_fully_covered_by_parent_stock():
    ds = load_all()
    ds.inventory["STAMP1"] = 10_000
    ds.rebuild_caches()
    rows = {r["code"]: r for r in analyze(ds, Params({"anchor": "2026-11"}))["scoped"]["rows"]}
    assert rows["STRIP"]["status"] == "PARENT_NETTED" and rows["STRIP"]["cumNetReq"] == 0


def test_fg_stock_toggle_and_horizon():
    ds = load_all()
    ds.inventory["FG1"] = 60
    ds.rebuild_caches()
    base = {r["code"]: r for r in analyze(ds, Params({"anchor": "2026-11"}))["scoped"]["rows"]}
    net = {r["code"]: r for r in analyze(ds, Params({"anchor": "2026-11", "netFgStock": True}))["scoped"]["rows"]}
    assert net["BUY1"]["cumNetReq"] == pytest.approx(base["BUY1"]["cumNetReq"] - 60)
    h0 = {r["code"]: r for r in analyze(ds, Params({"anchor": "2026-11", "monthScope": "b0"}))["scoped"]["rows"]}
    assert h0["BUY1"]["cumNetReq"] == pytest.approx(60)                       # only Nov demand inside horizon


def test_upload_semantics_preserve_other_feed():
    ds = load_all()
    assert ds.inv_po["STRIP"] == [5.0, 1000.0]
    rows, _ = read_rows(xlsx_bytes([["Item Number", "Qty On Hand - Inv Detail"], ["STRIP", 7]]), "i.xlsx")
    store.save_inventory(ingest.parse_inventory(rows), "", "t")
    ds = store.get()
    assert ds.inv_po["STRIP"] == [7.0, 1000.0] and "STAMP1" in ds.inv_po       # PO preserved, old stock replaced
    assert ds.inv_po["STAMP1"][0] == 0 and ds.inv_po["STAMP1"][1] == 500.0
    assert ds.version > 0


def test_inventory_aggregates_sites():
    ds = load_all()
    assert ds.inventory["STAMP1"] == 100.0                                    # 60 + 40 across both sites


def test_read_rows_errors_and_csv():
    with pytest.raises(IngestError):
        read_rows(b"x", "a.xls")
    with pytest.raises(IngestError):
        read_rows(b"x", "a.pdf")
    rows, q = read_rows(b"Item Number;Quantity Open\nA;5\nB;7\n", "po.csv")
    assert ingest.parse_po(rows)["open_po"] == {"A": 5.0, "B": 7.0}
    with pytest.raises(ingest.EmptyFeed):
        ingest.parse_plan([])


def test_empty_dataset_is_safe():
    res = analyze(Dataset(), Params())
    assert res["empty"] and res["scoped"]["rows"] == [] and res["activeFg"] is None
    assert len(res["buckets"]) == 6
