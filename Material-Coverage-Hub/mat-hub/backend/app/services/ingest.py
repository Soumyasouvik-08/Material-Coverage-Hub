"""Row → domain conversion for the four QAD feeds. Source-agnostic: the same
functions accept rows coming from an Excel/CSV export today or from a read-only
ODBC view / REST endpoint later (see integrations.py)."""
from __future__ import annotations

import math
from typing import Any

from .classify import classify_item
from .jsutil import (iso_date, js_key_order, js_or, js_str, num_or, parse_float, parse_int, pick,
                     strip_dot_zero)


class EmptyFeed(ValueError):
    pass


def _s(v: Any) -> str:
    return js_str(v).strip()


def parse_master_bom(rows: list[dict]) -> dict:
    if not rows:
        raise EmptyFeed("Uploaded BOM sheet is empty.")
    by_tp_site: dict[str, dict[str, list[dict]]] = {}
    for r in rows:
        tp = _s(js_or(r.get("Top Parent Bom Code"), r.get("Parent Item"), r.get("Parent"), ""))
        if not tp:
            continue
        site = strip_dot_zero(_s(js_or(r.get("Site"), "49560")))
        by_tp_site.setdefault(tp, {}).setdefault(site, []).append(r)

    new_trees: dict[str, list] = {}
    raw_meta: dict[str, dict] = {}
    p_has_ch: set[str] = set()
    p_ch_comms: dict[str, list[str]] = {}
    p_ch_descs: dict[str, list[str]] = {}
    kept = skipped_alt = skipped_neg = 0

    for tp in js_key_order(by_tp_site.keys()):
        sites = by_tp_site[tp]
        chosen = "49560" if sites.get("49560") else js_key_order(sites.keys())[0]
        grp = sites[chosen]
        edges: list = []
        skip_above: float | None = None
        for r in grp:
            lvl_raw = parse_int(js_or(r.get("Lvl(C)"), r.get("Level"), 1))
            lvl = 1 if (math.isnan(lvl_raw) or lvl_raw == 0) else int(lvl_raw)
            if skip_above is not None:
                if lvl > skip_above:
                    skipped_alt += 1
                    continue
                skip_above = None
            stype = _s(js_or(r.get("Structure Type"), "")).upper()
            pmc = _s(js_or(r.get("PM(C)"), r.get("P/M"), "P")).upper()
            if stype == "A" or pmc == "BOM":
                skip_above = lvl
                skipped_alt += 1
                continue
            ps_qty = parse_float(pick(r, "PS Quantity Per", "Qty Per", "Qty (EBOM)", default=0))
            if math.isnan(ps_qty) or ps_qty <= 0:
                skipped_neg += 1
                continue
            scrap = num_or(pick(r, "PS Scrap Percent", "Scrap %", default=0), 0)
            factor = ps_qty / (1 - scrap / 100) if scrap < 100 else ps_qty
            parent = _s(js_or(r.get("Parent Item"), r.get("Parent Bom Code"), tp))
            comp = _s(js_or(r.get("Component"), r.get("Child Item"), ""))
            if not comp:
                continue
            edges.append([lvl, parent, comp, round(ps_qty, 8), round(scrap, 3), round(factor, 8)])
            kept += 1
            p_has_ch.add(parent)
            comm = _s(js_or(r.get("Commodity"), ""))
            desc = _s(js_or(r.get("Component Desc"), r.get("Description"), comp))
            p_ch_comms.setdefault(parent, []).append(comm.upper())
            p_ch_descs.setdefault(parent, []).append(desc.upper())
            if comp not in raw_meta:
                lt = parse_int(js_or(r.get("PLT(C)"), 0))
                raw_meta[comp] = {
                    "desc": desc[:70],
                    "um": _s(js_or(r.get("COMP UOM"), r.get("UM"), "EA")).upper(),
                    "pm": pmc if pmc in ("P", "L", "M") else "P",
                    "sup": _s(js_or(r.get("Supplier"), ""))[:40],
                    "lt": 0 if (math.isnan(lt) or lt == 0) else int(lt),
                    "comm": comm[:45],
                }
        if edges:
            new_trees[tp] = edges

    comp_meta: dict[str, list] = {}
    for comp, m in raw_meta.items():
        proc, is_rm = classify_item(comp, m, p_has_ch, p_ch_comms, p_ch_descs)
        comp_meta[comp] = [m["desc"], m["um"], m["pm"], m["sup"] or proc, m["lt"], proc, is_rm, m["comm"]]

    return {"trees": new_trees, "comp_meta": comp_meta,
            "meta": {"bomTopParents": len(new_trees), "bomEdges": kept,
                     "bomSkippedAlt": skipped_alt, "bomSkippedNeg": skipped_neg}}


def parse_plan(rows: list[dict]) -> dict:
    if not rows:
        raise EmptyFeed("Uploaded Plan sheet is empty.")
    lines: list[list] = []
    for r in rows:
        item = _s(js_or(r.get("Item Number"), r.get("Part Number"), ""))
        if not item:
            continue
        qty_ord = num_or(pick(r, "Qty Ordered", "Order Qty", default=0))
        qty_inv = num_or(pick(r, "Quantity Invoiced", "Qty Invoiced", default=0))
        eff_open = max(0.0, qty_ord - qty_inv)
        price = num_or(pick(r, "Price", default=0))
        curr = _s(js_or(r.get("Currency"), "USD")).upper()
        exch = num_or(pick(r, "Actual Exchange Rate", default=84), 84)
        open_usd = price * eff_open
        if curr == "EUR":
            open_usd *= 1.08
        elif curr == "INR":
            open_usd = open_usd / (exch if exch > 10 else 84)

        hpl = strip_dot_zero(_s(js_or(r.get("HPL"), ""))) or "Unassigned"
        grp = _s(js_or(r.get("Item Group"), "")) or "Unassigned"
        site = strip_dot_zero(_s(js_or(r.get("Site"), "49560")))
        desc = _s(js_or(r.get("Item Description"), item))[:60]
        cust = _s(js_or(r.get("Cust Sort Name"), r.get("Customer"), ""))[:36]
        order = _s(js_or(r.get("Order"), ""))
        req = iso_date(r.get("Required Date"))
        prom = js_or(iso_date(r.get("Promised Due Date")), iso_date(r.get("Due Date")), req)
        lines.append([order, item, desc, hpl, grp, site, cust, req, prom,
                      round(qty_ord, 4), round(qty_inv, 4), round(eff_open, 4), round(open_usd, 2)])
    return {"lines": lines, "meta": {"planRows": len(lines)}}


def parse_inventory(rows: list[dict]) -> dict:
    inv: dict[str, float] = {}
    for r in rows:
        item = _s(js_or(r.get("Item Number"), ""))
        if not item:
            continue
        qoh = num_or(pick(r, "Qty On Hand - Inv Detail", "Qty On Hand", "On Hand", default=0))
        inv[item] = inv.get(item, 0) + qoh
    return {"inventory": {k: round(v, 4) for k, v in inv.items()}, "meta": {"invRows": len(rows)}}


def parse_po(rows: list[dict]) -> dict:
    po: dict[str, float] = {}
    for r in rows:
        item = _s(js_or(r.get("Item Number"), ""))
        if not item:
            continue
        q = num_or(pick(r, "Quantity Open", "Qty Open", default=0))
        po[item] = po.get(item, 0) + q
    return {"open_po": {k: round(v, 4) for k, v in po.items()}, "meta": {"poRows": len(rows)}}


PARSERS = {"bom": parse_master_bom, "plan": parse_plan, "inventory": parse_inventory, "po": parse_po}

TEMPLATES = {
    "bom": ["Site", "Top Parent Bom Code", "Lvl(C)", "Parent Item", "Component", "Component Desc", "COMP UOM",
            "PM(C)", "PS Quantity Per", "PS Scrap Percent", "PLT(C)", "Commodity", "Supplier", "Structure Type"],
    "plan": ["Site", "Order", "Item Number", "Item Description", "HPL", "Item Group", "Cust Sort Name",
             "Required Date", "Promised Due Date", "Qty Ordered", "Quantity Invoiced", "Qty Open", "Price", "Currency"],
    "inv": ["Item Number", "Site", "Qty On Hand - Inv Detail", "Inventory Status", "Location"],
    "po": ["Site", "Order", "Item Number", "Supplier Sort Name", "Quantity Ordered", "Quantity Received",
           "Quantity Open", "Due Date"],
}
