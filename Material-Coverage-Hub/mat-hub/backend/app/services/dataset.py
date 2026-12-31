"""In-memory analytical snapshot of the loaded QAD data (BOM, plan, stock, PO).

Mirrors the globals of the original single-file hub:
PLAN_LINES, BOM_TREES, COMP_META, INV_PO, DATA_META + case-insensitive caches.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .jsutil import js_key_order

MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

EMPTY_META: dict[str, Any] = {
    "planRows": 0,
    "bomTopParents": 0,
    "bomEdges": 0,
    "bomSkippedAlt": 0,
    "bomSkippedNeg": 0,
    "invRows": 0,
    "poRows": 0,
    "planQueryDate": "",
    "bomQueryDate": "",
    "invQueryDate": "",
    "poQueryDate": "",
}


def default_meta() -> dict[str, Any]:
    return dict(EMPTY_META)


@dataclass
class Dataset:
    plan_lines: list = field(default_factory=list)
    bom_trees: dict = field(default_factory=dict)   # topParent -> [[lvl,parent,comp,psQty,scrap,factor],...]
    comp_meta: dict = field(default_factory=dict)   # comp -> [desc, um, pm, sup, lt, proc, isRM, comm]
    inventory: dict = field(default_factory=dict)   # item -> qty on hand
    open_po: dict = field(default_factory=dict)     # item -> qty open
    meta: dict = field(default_factory=default_meta)
    version: int = 0

    def __post_init__(self) -> None:
        self.rebuild_caches()

    # ---- caches (case-insensitive lookups, last writer wins like the original) ----
    def rebuild_caches(self) -> None:
        self.bom_up = {k.upper(): (k, v) for k, v in self.bom_trees.items()}
        self.meta_up = {k.upper(): (k, v) for k, v in self.comp_meta.items()}
        inv_po: dict[str, list[float]] = {}
        for k, q in self.inventory.items():
            inv_po[k] = [q, 0.0]
        for k, q in self.open_po.items():
            inv_po.setdefault(k, [0.0, 0.0])[1] = q
        self.inv_po = inv_po
        self.invpo_up = {k.upper(): v for k, v in inv_po.items()}
        self.sites = sorted({str(l[5]) for l in self.plan_lines if l[5]})
        self.anchor_default = detect_anchor_month(self.plan_lines, self.meta.get("planQueryDate", ""))

    # ---- accessors ----
    def get_meta(self, item: str) -> dict:
        hit = self.meta_up.get(str(item).upper())
        if hit:
            code, m = hit
            return {"code": code, "desc": m[0], "um": m[1], "pm": m[2], "sup": m[3], "lt": m[4],
                    "proc": m[5], "isRM": bool(m[6]), "comm": m[7] if len(m) > 7 and m[7] else ""}
        return {"code": item, "desc": item, "um": "EA", "pm": "P", "sup": "Unassigned", "lt": 0,
                "proc": "Purchased Component", "isRM": False, "comm": ""}

    def get_inv_po(self, item: str) -> dict:
        hit = self.invpo_up.get(str(item).upper())
        return {"onHand": (hit[0] or 0) if hit else 0, "rawOpenPO": (hit[1] or 0) if hit else 0}

    def get_bom_edges(self, fg_code: str) -> list:
        hit = self.bom_up.get(str(fg_code).upper())
        return hit[1] if hit else []

    @property
    def is_empty(self) -> bool:
        return not self.plan_lines and not self.bom_trees


# ==================== rolling month engine ====================

def add_months(yr: int, mo: int, offset: int) -> tuple[int, int]:
    total = yr * 12 + (mo - 1) + offset
    return total // 12, (total % 12) + 1


def format_my(yr: int, mo: int) -> str:
    return f"{MONTH_NAMES[mo - 1]}-{str(yr)[-2:]}"


def detect_anchor_month(lines: list, query_date: str, now: datetime | None = None) -> tuple[int, int]:
    """Port of detectAnchorMonth() (server clock replaces the browser clock)."""
    now = now or datetime.now(timezone.utc)
    yr, mo = now.year, now.month
    if query_date and len(query_date) >= 7 and query_date[:4].isdigit() and query_date[5:7].isdigit() \
            and query_date[4] == "-":
        qy, qm = int(query_date[:4]), int(query_date[5:7])
        if 2024 <= qy <= 2035:
            q_total, n_total = qy * 12 + qm, yr * 12 + mo
            if n_total > q_total:
                key = f"{yr}-{mo:02d}"
                has_now = any(l[8] and str(l[8]).startswith(key) for l in lines)
                if not has_now:
                    yr, mo = qy, qm
            else:
                yr, mo = qy, qm
    elif lines:
        counts: dict[str, int] = {}
        for l in lines:
            d = l[8] or l[7]
            if d and len(d) >= 7:
                counts[d[:7]] = counts.get(d[:7], 0) + 1
        ordered = sorted(counts.items(), key=lambda kv: kv[0])
        cur_key = f"{yr}-{mo:02d}"
        if cur_key not in counts and ordered:
            thresh = max(5, len(lines) * 0.05)
            pick = next((x for x in ordered if x[1] >= thresh), ordered[0])
            yr, mo = int(pick[0][:4]), int(pick[0][5:7])
    return yr, mo


def build_buckets(yr: int, mo: int) -> list[dict]:
    out = []
    for i in range(6):
        y, m = add_months(yr, mo, i)
        my = format_my(y, m)
        label = my
        if i == 0:
            label = f"Past + {my}"
        if i == 5:
            label = f"{my}+"
        out.append({"key": f"b{i}", "idx": i, "year": y, "month": m, "short": my, "label": label})
    return out


def map_date_to_bucket_idx(date_str: str, anchor: tuple[int, int]) -> int:
    if not date_str or len(date_str) < 7:
        return 0
    try:
        y, m = int(date_str[:4]), int(date_str[5:7])
    except ValueError:
        return 0
    diff = (y * 12 + (m - 1)) - (anchor[0] * 12 + (anchor[1] - 1))
    if diff <= 0:
        return 0
    if diff >= 5:
        return 5
    return diff


__all__ = ["Dataset", "default_meta", "detect_anchor_month", "build_buckets", "map_date_to_bucket_idx",
           "add_months", "format_my", "js_key_order"]
