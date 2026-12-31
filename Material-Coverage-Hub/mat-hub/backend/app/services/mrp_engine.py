"""Multi-level netting MRP engine — exact port of the browser engine.

Intermediate stock (Stamping / Moulding / Plating / sub-assemblies) nets first,
so covered quantities never explode into Copper Strip / Resin demand.
"""
from __future__ import annotations

from typing import Any, Iterable

from .dataset import Dataset, map_date_to_bucket_idx
from .jsutil import js_key_order

EPS = 1e-6
INTER = ("Stamping", "Moulding", "Plating")


# ==================== plan aggregation ====================

def build_fg_db(ds: Dataset, anchor: tuple[int, int], date_basis: str, site: str,
                allowed_sites: list | None = None, allowed_hpls: list | None = None) -> dict[str, dict]:
    """rebuildFgDatabase(): one aggregate per finished good (insertion ordered)."""
    fg_map: dict[str, dict] = {}
    for l in ds.plan_lines:
        # [0:order,1:item,2:desc,3:hpl,4:group,5:site,6:cust,7:reqDate,8:promDate,9:ord,10:inv,11:effOpen,12:openUsd]
        if site != "ALL" and l[5] != site:
            continue
        if allowed_sites and l[5] not in allowed_sites:      # per-user data scope
            continue
        if allowed_hpls and l[3] not in allowed_hpls:
            continue
        item = l[1]
        b_idx = map_date_to_bucket_idx(l[7] if date_basis == "required" else l[8], anchor)
        fg = fg_map.get(item)
        if fg is None:
            fg = fg_map[item] = {
                "code": item, "desc": l[2], "hpl": l[3], "group": l[4], "sites": [],
                "hasBom": len(ds.get_bom_edges(item)) > 0,
                "orderedTotal": 0.0, "invoicedTotal": 0.0, "openTotal": 0.0, "openUsdTotal": 0.0,
                "bucketOrdered": [0.0] * 6, "bucketInvoiced": [0.0] * 6,
                "bucketOpen": [0.0] * 6, "bucketUsd": [0.0] * 6, "lines": [],
            }
        if l[5] not in fg["sites"]:
            fg["sites"].append(l[5])
        fg["orderedTotal"] += l[9]
        fg["invoicedTotal"] += l[10]
        fg["openTotal"] += l[11]
        fg["openUsdTotal"] += l[12]
        fg["bucketOrdered"][b_idx] += l[9]
        fg["bucketInvoiced"][b_idx] += l[10]
        fg["bucketOpen"][b_idx] += l[11]
        fg["bucketUsd"][b_idx] += l[12]
        fg["lines"].append((l, b_idx))
    return fg_map


def ordered_fgs(fg_map: dict[str, dict]) -> list[dict]:
    """Object.values() order of a JS object keyed by FG code."""
    return [fg_map[k] for k in js_key_order(fg_map.keys())]


def get_scoped_fgs(fg_map: dict[str, dict], hpl: str, group: str) -> list[dict]:
    out = [fg for fg in ordered_fgs(fg_map)
           if (hpl == "ALL" or fg["hpl"] == hpl) and (group == "ALL" or fg["group"] == group)]
    out.sort(key=lambda f: -f["openTotal"])  # stable, like Array.prototype.sort
    return out


def horizon_index(month_scope: str) -> int:
    return 5 if month_scope == "ALL" else int(month_scope[1:])


# ==================== multi-level netting ====================

NO_THRESHOLDS = {"safety_buffer_pct": 0.0, "shortage_tolerance_pct": 0.0, "shortage_min_qty": 0.0,
                 "critical_shortage_pct": 50.0}


def run_multilevel_mrp(ds: Dataset, fg_list: Iterable[dict], net_fg_stock: bool, month_scope: str,
                       th: dict | None = None) -> dict:
    th = {**NO_THRESHOLDS, **(th or {})}
    h_idx = horizon_index(month_scope)

    fg_start_dem: dict[str, list[float]] = {}
    node_max_lvl: dict[str, int] = {}
    fg_lvl1: dict[str, list[dict]] = {}
    sub_edges: dict[str, dict[str, dict]] = {}
    comp_to_fgs: dict[str, set] = {}
    comp_parents: dict[str, list] = {}      # ordered unique (JS Set insertion order)

    fg_list = list(fg_list)
    for fg in fg_list:
        edges = ds.get_bom_edges(fg["code"])
        if not edges:
            continue
        dem = list(fg["bucketOpen"])
        if net_fg_stock:
            rem = max(0, ds.get_inv_po(fg["code"])["onHand"])
            nd = []
            for q in dem:
                used = min(q, rem)
                rem -= used
                nd.append(q - used)
            dem = nd
        fg_start_dem[fg["code"]] = dem

        seen_sub: set[str] = set()
        for lvl, parent, comp, ps_qty, scrap, factor in edges:
            p_up, c_up = parent.upper(), comp.upper()
            if p_up == c_up:
                continue
            if not node_max_lvl.get(c_up) or lvl > node_max_lvl[c_up]:
                node_max_lvl[c_up] = lvl
            comp_to_fgs.setdefault(c_up, set()).add(fg["code"])
            cp = comp_parents.setdefault(c_up, [])
            if parent not in cp:
                cp.append(parent)
            if lvl == 1:
                fg_lvl1.setdefault(fg["code"], []).append({"comp": comp, "compUp": c_up, "factor": factor})
            else:
                key = f"{p_up}|{c_up}"
                if key not in seen_sub:
                    seen_sub.add(key)
                    sub_edges.setdefault(p_up, {})
                    if c_up not in sub_edges[p_up]:
                        sub_edges[p_up][c_up] = {"comp": comp, "compUp": c_up, "factor": factor}

    # strict topological low-level codes
    for _ in range(8):
        changed = False
        for p_up, cmap in sub_edges.items():
            p_lvl = node_max_lvl.get(p_up) or 1
            for c_up in cmap:
                if (node_max_lvl.get(c_up) or 1) <= p_lvl:
                    node_max_lvl[c_up] = p_lvl + 1
                    changed = True
        if not changed:
            break

    gross_net: dict[str, list[float]] = {}
    gross_unnet: dict[str, list[float]] = {}
    net_build: dict[str, list[float]] = {}

    def ensure(u: str) -> None:
        if u not in gross_net:
            gross_net[u] = [0.0] * 6
            gross_unnet[u] = [0.0] * 6
            net_build[u] = [0.0] * 6

    for fg_code, edges in fg_lvl1.items():
        dem = fg_start_dem.get(fg_code) or [0.0] * 6
        for e in edges:
            ensure(e["compUp"])
            for b in range(6):
                q = dem[b] * e["factor"]
                gross_net[e["compUp"]][b] += q
                gross_unnet[e["compUp"]][b] += q

    ordered_keys = js_key_order(node_max_lvl.keys())
    all_nodes = sorted(ordered_keys, key=lambda k: node_max_lvl.get(k) or 1)

    for u in all_nodes:
        ensure(u)
        children = sub_edges.get(u)
        if children:
            rem_inv = max(0, ds.get_inv_po(u)["onHand"])
            for b in range(6):
                req = gross_net[u][b]
                covered = min(req, rem_inv)
                rem_inv -= covered
                net_build[u][b] = req - covered
            for c_up, edge in children.items():
                ensure(c_up)
                for b in range(6):
                    gross_net[c_up][b] += net_build[u][b] * edge["factor"]
                    gross_unnet[c_up][b] += gross_unnet[u][b] * edge["factor"]

    rows: list[dict] = []
    short_count = netted_saved = rm_count = critical_count = 0
    for u in all_nodes:
        meta = ds.get_meta(u)
        inv = ds.get_inv_po(u)
        on_hand = inv["onHand"]
        open_po = inv["rawOpenPO"] if meta["pm"] == "P" else 0
        total_supply = on_hand + open_po
        has_children = bool(sub_edges.get(u))
        b_net = gross_net.get(u) or [0.0] * 6
        b_unnet = gross_unnet.get(u) or [0.0] * 6
        cum_net = sum(b_net[: h_idx + 1])
        cum_unnet = sum(b_unnet[: h_idx + 1])
        saved = max(0.0, cum_unnet - cum_net)
        required = cum_net * (1 + th["safety_buffer_pct"] / 100.0)
        shortage = max(0.0, required - total_supply)
        if shortage <= max(th["shortage_min_qty"], th["shortage_tolerance_pct"] / 100.0 * cum_net):
            shortage = 0.0                                   # inside the configured tolerance

        status = "COVERED"
        if cum_unnet > EPS and cum_net <= EPS:
            status = "PARENT_NETTED"
        elif shortage > EPS:
            status = "SHORTAGE"
        elif cum_net > on_hand + EPS and cum_net <= total_supply + EPS:
            status = "PO_COVERED"

        severity = ""
        if status == "SHORTAGE":
            short_count += 1
            pct = 100.0 * shortage / required if required > 0 else 100.0
            severity = "CRITICAL" if pct >= th["critical_shortage_pct"] else "WARNING"
            if severity == "CRITICAL":
                critical_count += 1
        if saved > EPS:
            netted_saved += 1
        if meta["isRM"]:
            rm_count += 1

        rows.append({
            "code": meta["code"], "codeUp": u, "desc": meta["desc"], "um": meta["um"], "pm": meta["pm"],
            "sup": meta["sup"], "lt": meta["lt"], "proc": meta["proc"], "isRM": meta["isRM"],
            "hasChildren": has_children, "lvl": node_max_lvl.get(u) or 1,
            "fgCount": len(comp_to_fgs.get(u, ())), "parents": list(comp_parents.get(u, [])),
            "bucketNet": b_net, "bucketUnnet": b_unnet,
            "cumNetReq": cum_net, "cumUnnetReq": cum_unnet,
            "totalNetReqAll": sum(b_net), "totalUnnetReqAll": sum(b_unnet),
            "savedByParent": saved, "onHand": on_hand, "openPO": open_po,
            "totalSupply": total_supply, "shortage": shortage, "status": status, "severity": severity,
        })

    rows.sort(key=lambda r: (-r["shortage"], r["lvl"], -r["cumNetReq"]))
    return {"rows": rows, "shortCount": short_count, "criticalCount": critical_count,
            "nettedSavedLines": netted_saved, "rmCount": rm_count, "fgCount": len(fg_list)}


def round_row(r: dict, nd: int = 8) -> dict:
    """Trim float noise before serialising to the browser."""
    out = dict(r)
    for k in ("cumNetReq", "cumUnnetReq", "totalNetReqAll", "totalUnnetReqAll", "savedByParent",
              "onHand", "openPO", "totalSupply", "shortage"):
        out[k] = round(out[k], nd)
    out["bucketNet"] = [round(x, nd) for x in r["bucketNet"]]
    out["bucketUnnet"] = [round(x, nd) for x in r["bucketUnnet"]]
    return out


# ==================== row filters (shared by API + exports) ====================

def filter_explorer_rows(rows: list[dict], bom_filter: str = "ALL", q: str = "") -> list[dict]:
    q = (q or "").strip().upper()
    out = []
    for r in rows:
        if bom_filter == "SHORT" and r["status"] != "SHORTAGE":
            continue
        if bom_filter == "RM" and not r["isRM"]:
            continue
        if bom_filter == "INTER" and r["proc"] not in INTER:
            continue
        if bom_filter == "NETTED" and r["savedByParent"] <= EPS:
            continue
        if bom_filter == "P" and r["pm"] != "P":
            continue
        if q:
            hay = f'{r["code"]} {r["desc"]} {r["proc"]} {r["sup"]} {" ".join(r["parents"])}'.upper()
            if q not in hay:
                continue
        out.append(r)
    return out


def filter_radar_rows(rows: list[dict], q: str = "", cat: str = "ALL", st: str = "SHORT") -> list[dict]:
    q = (q or "").strip().upper()
    out = []
    for r in rows:
        if cat == "RM" and not r["isRM"]:
            continue
        if cat == "INTER" and r["proc"] not in INTER:
            continue
        if cat == "P" and r["pm"] != "P":
            continue
        if cat == "L" and r["pm"] == "P":
            continue
        if st == "SHORT" and r["status"] != "SHORTAGE":
            continue
        if st == "SAVED" and r["savedByParent"] <= EPS:
            continue
        if st == "PO_COV" and r["status"] != "PO_COVERED":
            continue
        if q:
            hay = f'{r["code"]} {r["desc"]} {r["sup"]} {r["proc"]}'.upper()
            if q not in hay:
                continue
        out.append(r)
    return out


def where_used(ds: Dataset, scoped_fgs: list[dict], component: str) -> list[dict]:
    c_up = component.upper()
    matches = []
    for fg in scoped_fgs:
        for e in ds.get_bom_edges(fg["code"]):
            if e[2].upper() == c_up:
                p_meta = ds.get_meta(e[1])
                matches.append({
                    "fgCode": fg["code"], "hpl": fg["hpl"], "grp": fg["group"], "fgOpen": fg["openTotal"],
                    "lvl": e[0], "parent": e[1], "pProc": p_meta["proc"], "pIsRM": p_meta["isRM"],
                    "factor": e[5], "pQoh": ds.get_inv_po(e[1])["onHand"],
                })
    matches.sort(key=lambda m: -m["fgOpen"])
    return matches
