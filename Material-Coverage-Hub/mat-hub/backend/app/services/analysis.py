"""Builds the full analytical payload the React UI renders (what the original
single-file page computed in the browser on every filter change)."""
from __future__ import annotations

import re
from typing import Any

from .dataset import Dataset, add_months, build_buckets, format_my
from .mrp_engine import (EPS, build_fg_db, get_scoped_fgs, horizon_index, ordered_fgs, round_row,
                         run_multilevel_mrp)

_NUM = re.compile(r"(\d+)")


def _natural_key(s: str):
    return [int(t) if t.isdigit() else t.casefold() for t in _NUM.split(s)]


def _sorted_unassigned_last(values, numeric: bool):
    key = _natural_key if numeric else (lambda s: s.casefold())

    return sorted(values, key=lambda v: (v == "Unassigned", key(v) if v != "Unassigned" else []))


class Params:
    def __init__(self, d: dict[str, Any] | None = None, scope: dict | None = None, th: dict | None = None):
        d = d or {}
        scope = scope or {}
        self.allowed_sites = list(scope.get("sites") or [])
        self.allowed_hpls = list(scope.get("hpls") or [])
        self.th = th or {}
        self.anchor = d.get("anchor")                     # "YYYY-MM" | None
        self.date_basis = d.get("dateBasis") or "promised"
        self.site = d.get("site") or "ALL"
        self.net_fg_stock = bool(d.get("netFgStock", False))
        self.hpl = d.get("hpl") or "ALL"
        self.group = d.get("group") or "ALL"
        self.month_scope = d.get("monthScope") or "ALL"
        self.fg = d.get("fg") or ""
        self.fg_search = d.get("fgSearch") or ""
        if self.month_scope not in ("ALL", "b0", "b1", "b2", "b3", "b4", "b5"):
            self.month_scope = "ALL"
        if self.date_basis not in ("promised", "required"):
            self.date_basis = "promised"

    def anchor_tuple(self, ds: Dataset) -> tuple[int, int]:
        if self.anchor and re.match(r"^\d{4}-\d{2}$", self.anchor):
            y, m = int(self.anchor[:4]), int(self.anchor[5:7])
            if 1 <= m <= 12:
                return y, m
        return ds.anchor_default


def _scope_summary(ds: Dataset, target_fgs: list[dict], mrp: dict, h_idx: int) -> dict:
    ord_sum = inv_sum = open_sum = usd_sum = fg_stock = 0.0
    b_ord, b_inv, b_open, b_usd = [0.0] * 6, [0.0] * 6, [0.0] * 6, [0.0] * 6
    so_total = 0
    so_lines: list[list] = []
    for fg in target_fgs:
        fg_stock += ds.get_inv_po(fg["code"])["onHand"]
        for b in range(6):
            b_ord[b] += fg["bucketOrdered"][b]
            b_inv[b] += fg["bucketInvoiced"][b]
            b_open[b] += fg["bucketOpen"][b]
            b_usd[b] += fg["bucketUsd"][b]
            if b <= h_idx:
                ord_sum += fg["bucketOrdered"][b]
                inv_sum += fg["bucketInvoiced"][b]
                open_sum += fg["bucketOpen"][b]
                usd_sum += fg["bucketUsd"][b]
        for ln, b_idx in fg["lines"]:
            if b_idx <= h_idx:
                so_total += 1
                if len(so_lines) < 150:
                    so_lines.append([ln[0], ln[1], ln[3], ln[4], ln[6], ln[7], ln[8], ln[9], ln[10], ln[11], b_idx])
    r = lambda arr: [round(x, 4) for x in arr]  # noqa: E731
    return {
        "ordSum": round(ord_sum, 4), "invSum": round(inv_sum, 4), "openSum": round(open_sum, 4),
        "usdSum": round(usd_sum, 2), "fgStock": round(fg_stock, 4), "fgCount": len(target_fgs),
        "bOrd": r(b_ord), "bInv": r(b_inv), "bOpen": r(b_open), "bUsd": [round(x, 2) for x in b_usd],
        "soCount": so_total, "soLines": so_lines,
    }


def analyze(ds: Dataset, p: Params) -> dict:
    anchor = p.anchor_tuple(ds)
    buckets = build_buckets(*anchor)
    h_idx = horizon_index(p.month_scope)
    fg_map = build_fg_db(ds, anchor, p.date_basis, p.site, p.allowed_sites, p.allowed_hpls)
    all_fgs = ordered_fgs(fg_map)

    # ---- HPL / group resolution (populateHplAndGroupFilters) ----
    hpls = _sorted_unassigned_last({f["hpl"] for f in all_fgs}, numeric=True)
    hpl = p.hpl if p.hpl in hpls else "ALL"
    groups = _sorted_unassigned_last({f["group"] for f in all_fgs if hpl == "ALL" or f["hpl"] == hpl}, numeric=False)
    group = p.group if p.group in groups else "ALL"

    scoped = get_scoped_fgs(fg_map, hpl, group)

    # ---- FG dropdown + active FG (populateFgDropdown) ----
    q = p.fg_search.strip().upper()
    fg_opts = [f for f in scoped if not q or q in f["code"].upper() or q in f["desc"].upper()]
    active_code = ""
    if fg_opts:
        if any(f["code"] == p.fg for f in fg_opts):
            active_code = p.fg
        else:
            best = next((f for f in fg_opts if f["hasBom"]), fg_opts[0])
            active_code = best["code"]
    active_fg = fg_map.get(active_code) if active_code else None

    scoped_mrp = run_multilevel_mrp(ds, scoped, p.net_fg_stock, p.month_scope, p.th)
    single_mrp = (run_multilevel_mrp(ds, [active_fg], p.net_fg_stock, p.month_scope, p.th)
                  if active_fg else {"rows": [], "shortCount": 0, "criticalCount": 0, "nettedSavedLines": 0,
                                     "rmCount": 0, "fgCount": 0})

    # ---- analytics (Tab 5) ----
    b_open = [0.0] * 6
    hpl_val: dict[str, float] = {}
    for fg in scoped:
        for b in range(6):
            b_open[b] += fg["bucketOpen"][b]
        hpl_val[fg["hpl"]] = hpl_val.get(fg["hpl"], 0) + fg["openUsdTotal"]
    top_hpl = sorted(hpl_val.items(), key=lambda kv: -kv[1])[:10]
    top_rm = sorted([r for r in scoped_mrp["rows"] if r["isRM"] and r["savedByParent"] > EPS],
                    key=lambda r: -r["savedByParent"])[:10]
    health = {"COVERED": 0, "PARENT_NETTED": 0, "PO_COVERED": 0, "SHORTAGE": 0}
    for r in scoped_mrp["rows"]:
        health[r["status"]] = health.get(r["status"], 0) + 1

    anchor_opts = []
    for off in range(-2, 7):
        y, m = add_months(anchor[0], anchor[1], off)
        anchor_opts.append({"value": f"{y}-{m:02d}", "label": f"{format_my(y, m)} (+Past)"})

    meta = dict(ds.meta)
    return {
        "empty": ds.is_empty,
        "version": ds.version,
        "anchor": f"{anchor[0]}-{anchor[1]:02d}",
        "anchorOptions": anchor_opts,
        "buckets": buckets,
        "horizonIdx": h_idx,
        "resolved": {"hpl": hpl, "group": group, "fg": active_code},
        "hpls": hpls,
        "groups": groups,
        "fgOptions": [{"code": f["code"], "desc": f["desc"], "open": round(f["openTotal"], 4), "hasBom": f["hasBom"]}
                      for f in fg_opts],
        "sites": [x for x in ds.sites if not p.allowed_sites or x in p.allowed_sites],
        "scopedFgCount": len(scoped),
        "scopedBomFgCount": sum(1 for f in scoped if f["hasBom"]),
        "totals": {"fgs": len(all_fgs), "bomMatched": sum(1 for f in all_fgs if f["hasBom"]),
                   "invPoItems": len(ds.inv_po)},
        "meta": meta,
        "activeFg": ({"code": active_fg["code"], "desc": active_fg["desc"], "hpl": active_fg["hpl"],
                      "group": active_fg["group"], "sites": active_fg["sites"], "hasBom": active_fg["hasBom"],
                      "bomEdges": len(ds.get_bom_edges(active_fg["code"]))} if active_fg else None),
        "explorer": {
            "single": _scope_summary(ds, [active_fg], single_mrp, h_idx) if active_fg else None,
            "scope": _scope_summary(ds, scoped, scoped_mrp, h_idx),
        },
        "scoped": {**{k: v for k, v in scoped_mrp.items() if k != "rows"},
                   "rows": [round_row(r) for r in scoped_mrp["rows"]]},
        "single": {**{k: v for k, v in single_mrp.items() if k != "rows"},
                   "rows": [round_row(r) for r in single_mrp["rows"]]},
        "analytics": {
            "bOpen": [round(x) for x in b_open],
            "topHpl": [{"hpl": k, "value": round(v)} for k, v in top_hpl],
            "topRm": [{"code": r["code"], "unnet": round(r["cumUnnetReq"], 2), "net": round(r["cumNetReq"], 2)}
                      for r in top_rm],
            "health": health,
        },
    }


def where_used_payload(ds: Dataset, p: Params, component: str) -> dict:
    from .mrp_engine import where_used

    anchor = p.anchor_tuple(ds)
    fg_map = build_fg_db(ds, anchor, p.date_basis, p.site, p.allowed_sites, p.allowed_hpls)
    all_fgs = ordered_fgs(fg_map)
    hpls = _sorted_unassigned_last({f["hpl"] for f in all_fgs}, numeric=True)
    hpl = p.hpl if p.hpl in hpls else "ALL"
    groups = _sorted_unassigned_last({f["group"] for f in all_fgs if hpl == "ALL" or f["hpl"] == hpl}, numeric=False)
    group = p.group if p.group in groups else "ALL"
    scoped = get_scoped_fgs(fg_map, hpl, group)
    meta = ds.get_meta(component)
    inv = ds.get_inv_po(component)
    mrp = run_multilevel_mrp(ds, scoped, p.net_fg_stock, p.month_scope, p.th)
    row = next((r for r in mrp["rows"] if r["codeUp"] == component.upper()), None)
    return {
        "component": {"code": meta["code"], "desc": meta["desc"], "um": meta["um"], "pm": meta["pm"],
                      "proc": meta["proc"], "isRM": meta["isRM"], "onHand": inv["onHand"],
                      "openPO": inv["rawOpenPO"]},
        "row": round_row(row) if row else None,
        "matches": where_used(ds, scoped, component),
    }
