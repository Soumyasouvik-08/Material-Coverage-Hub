import pytest

from app.services import access, settings as cfg, shipments as sh, users
from app.services.analysis import Params, analyze
from app.services.store import store
from tests.test_ingest_mrp import load_all


def test_default_roles_and_overrides():
    u = lambda role, **k: {"role": role, **k}  # noqa: E731
    assert access.effective_permissions(u("admin", deny=["export"])) == set(access.FEATURES)    # admin is locked
    assert "ingest:po" in access.effective_permissions(u("planner"))
    p = access.effective_permissions(u("viewer", grant=["ingest:po"], deny=["export"]))
    assert "ingest:po" in p and "export" not in p and "mrp:view" in p
    assert access.effective_permissions(u("ghost")) == set()
    with pytest.raises(access.AccessError):
        access.clean_overrides(["export"], ["export"])
    with pytest.raises(access.AccessError):
        access.clean_overrides(["nope"], [])


def test_custom_roles_crud_and_user_assignment():
    access.save_role("buyer", "Buyer", ["mrp:view", "ingest:po"])
    assert "buyer" in access.role_names()
    users.create_user("b@corp.com", "B", "buyer", "a-long-password")
    with pytest.raises(access.AccessError):
        access.delete_role("buyer")                                   # still assigned
    with pytest.raises(access.AccessError):
        access.save_role("admin", "x", [])                            # locked
    with pytest.raises(access.AccessError):
        access.delete_role("planner")                                 # built-in
    with pytest.raises(access.AccessError):
        access.save_role("r2", "x", ["bogus"])
    access.save_role("planner", "Planner", ["mrp:view"])               # built-in perms are editable
    assert access.effective_permissions({"role": "planner"}) == {"mrp:view"}
    with pytest.raises(users.AuthError):
        users.create_user("z@corp.com", "Z", "nonexistent", "a-long-password")


def test_user_update_scope_reset_and_validation():
    u = users.create_user("s@corp.com", "S", "viewer", "a-long-password", scope={"sites": [" 49560 ", ""], "hpls": ["12"]})
    assert access.scope_of(u) == {"sites": ["49560"], "hpls": ["12"]}
    users.update_user(u["_id"], role="planner", scope={"sites": [], "hpls": []}, grant=["export"], password="brand-new-password")
    again = users.authenticate("s@corp.com", "brand-new-password")
    assert again["role"] == "planner" and access.scope_of(again) == {"sites": [], "hpls": []}
    with pytest.raises(users.AuthError):
        users.update_user(u["_id"], password="short")
    listing = [x for x in users.list_users() if x["email"] == "s@corp.com"][0]
    assert listing["grant"] == ["export"] and "pwd" not in listing


def test_data_scope_restricts_analysis():
    ds = load_all()                                                    # FG1 has lines at site 49560 only in fixtures
    full = analyze(ds, Params({"anchor": "2026-11"}))
    other = analyze(ds, Params({"anchor": "2026-11"}, scope={"sites": ["49540"]}))
    assert full["scopedFgCount"] == 1 and other["scopedFgCount"] == 0 and other["scoped"]["rows"] == []
    hp = analyze(ds, Params({"anchor": "2026-11"}, scope={"hpls": ["99"]}))
    assert hp["scopedFgCount"] == 0
    ok = analyze(ds, Params({"anchor": "2026-11"}, scope={"sites": ["49560"], "hpls": ["12"]}))
    assert ok["scopedFgCount"] == 1 and ok["sites"] == ["49560"]


def test_thresholds_change_shortages_but_defaults_do_not():
    ds = load_all()
    base = {r["code"]: r for r in analyze(ds, Params({"anchor": "2026-11"}))["scoped"]["rows"]}
    assert base["BUY1"]["shortage"] == pytest.approx(80) and base["BUY1"]["severity"] == "CRITICAL"   # 80/110 = 73%
    th = lambda **k: analyze(ds, Params({"anchor": "2026-11"}, th=k))["scoped"]["rows"]            # noqa: E731
    by = lambda rows: {r["code"]: r for r in rows}                                                  # noqa: E731
    assert by(th(shortage_min_qty=100))["BUY1"]["shortage"] == 0 and by(th(shortage_min_qty=100))["BUY1"]["status"] != "SHORTAGE"
    assert by(th(shortage_tolerance_pct=80))["BUY1"]["status"] != "SHORTAGE"
    assert by(th(safety_buffer_pct=10))["BUY1"]["shortage"] == pytest.approx(110 * 1.1 - 30)
    assert by(th(critical_shortage_pct=90))["BUY1"]["severity"] == "WARNING"
    assert analyze(ds, Params({"anchor": "2026-11"}))["scoped"]["criticalCount"] >= 1


def test_settings_validation_versioning_and_rules():
    assert cfg.get()["version"] == 0 and cfg.get()["mrp"]["safety_buffer_pct"] == 0
    new = cfg.update({"mrp": {"safety_buffer_pct": 5}, "shipments": {"arriving_soon_days": 3},
                      "alert_rules": [{"metric": "shortage_count", "op": ">", "value": 2, "severity": "critical"}]}, "admin")
    assert new["version"] == 1 and new["mrp"]["safety_buffer_pct"] == 5 and new["shipments"]["arriving_soon_days"] == 3
    assert isinstance(new["shipments"]["arriving_soon_days"], int)
    for bad in ({"mrp": {"safety_buffer_pct": -1}}, {"mrp": {"nope": 1}}, {"ingest": {"max_row_drop_pct": 101}},
                {"mrp": {"shortage_min_qty": "abc"}}, {"alert_rules": [{"metric": "x", "value": 1}]},
                {"alert_rules": [{"metric": "shortage_count", "op": "!", "value": 1}]}):
        with pytest.raises(cfg.SettingsError):
            cfg.update(bad, "admin")
    assert cfg.get()["version"] == 1                                   # failed updates change nothing
    alerts = cfg.evaluate_rules(new, {"shortage_count": 5, "critical_shortage_count": 0})
    assert [a["metric"] for a in alerts] == ["shortage_count"] and alerts[0]["value"] == 5
    assert cfg.evaluate_rules(new, {"shortage_count": 1}) == [] and cfg.evaluate_rules(new, {}) == []


def test_shortage_summary_follows_thresholds_and_shipment_cfg():
    load_all()
    assert "BUY1" in store.shortage_summary()["items"]
    cfg.update({"mrp": {"shortage_min_qty": 1000}}, "a")
    assert "BUY1" not in store.shortage_summary()["items"]            # cache invalidated by settings version
    from datetime import date, timedelta
    d = lambda n: (date.today() + timedelta(days=n)).isoformat()      # noqa: E731
    sh.upsert({"shipmentNo": "L1", "mode": "sea", "eta": d(-2), "status": "in_transit"}, "u")
    strict = sh.list_enriched(set(), cfg={"late_grace_days": 0})[0]
    grace = sh.list_enriched(set(), cfg={"late_grace_days": 5})[0]
    assert strict["overdue"] and not grace["overdue"]
    assert sh.kpis([strict], {"arriving_soon_days": 1})["arriving7d"] == 0
