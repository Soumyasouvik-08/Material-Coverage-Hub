"""Persistence for the four QAD feeds + cached in-memory Dataset snapshot."""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

from ..db import get_db
from .dataset import Dataset, default_meta

BATCH = 5000


def _insert_batches(col, docs: list[dict]) -> None:
    for i in range(0, len(docs), BATCH):
        col.insert_many(docs[i:i + BATCH])


class DatasetStore:
    """Thread-safe loader; re-reads Mongo only when the stored version changed,
    so multiple API workers stay consistent."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._cached: Dataset | None = None
        self._shortage_cache: tuple | None = None

    # ---------------- reading ----------------
    def _db_version(self) -> int:
        m = get_db().dataset_meta.find_one({"_id": "meta"}, {"version": 1})
        return int(m.get("version", 0)) if m else 0

    def get(self) -> Dataset:
        with self._lock:
            ver = self._db_version()
            if self._cached is None or self._cached.version != ver:
                self._cached = self._load(ver)
            return self._cached

    def _load(self, ver: int) -> Dataset:
        db = get_db()
        mdoc = db.dataset_meta.find_one({"_id": "meta"}) or {}
        meta = default_meta()
        meta.update({k: v for k, v in (mdoc.get("meta") or {}).items()})
        plan = [d["l"] for d in db.plan_lines.find({}).sort("n", 1)]
        trees = {d["_id"]: d["edges"] for d in db.bom_trees.find({})}
        comp_meta = {d["_id"]: d["m"] for d in db.comp_meta.find({})}
        inventory = {d["_id"]: d["q"] for d in db.inventory.find({})}
        open_po = {d["_id"]: d["q"] for d in db.open_po.find({})}
        return Dataset(plan_lines=plan, bom_trees=trees, comp_meta=comp_meta, inventory=inventory,
                       open_po=open_po, meta=meta, version=ver)

    # ---------------- writing ----------------
    def _bump(self, meta_patch: dict[str, Any], kind: str, user: str) -> None:
        db = get_db()
        cur = db.dataset_meta.find_one({"_id": "meta"}) or {}
        meta = dict(cur.get("meta") or {})
        meta.update(meta_patch)
        uploads = dict(cur.get("uploads") or {})
        uploads[kind] = {"by": user, "at": datetime.now(timezone.utc).isoformat()}
        db.dataset_meta.replace_one({"_id": "meta"}, {
            "_id": "meta", "meta": meta, "uploads": uploads, "version": int(cur.get("version", 0)) + 1,
        }, upsert=True)

    def save_bom(self, parsed: dict, query_date: str, user: str) -> dict:
        with self._lock:
            db = get_db()
            db.bom_trees.delete_many({})
            _insert_batches(db.bom_trees, [{"_id": k, "edges": v} for k, v in parsed["trees"].items()])
            codes = list(parsed["comp_meta"].keys())
            for i in range(0, len(codes), BATCH):                      # upsert (merge) like COMP_META[comp] = ...
                chunk = codes[i:i + BATCH]
                db.comp_meta.delete_many({"_id": {"$in": chunk}})
                db.comp_meta.insert_many([{"_id": c, "m": parsed["comp_meta"][c]} for c in chunk])
            patch = dict(parsed["meta"])
            patch["bomQueryDate"] = query_date or datetime.now(timezone.utc).date().isoformat()
            self._bump(patch, "bom", user)
            return self.get().meta

    def save_plan(self, parsed: dict, query_date: str, user: str) -> dict:
        with self._lock:
            db = get_db()
            db.plan_lines.delete_many({})
            _insert_batches(db.plan_lines, [{"n": i, "l": l} for i, l in enumerate(parsed["lines"])])
            patch = dict(parsed["meta"])
            patch["planQueryDate"] = query_date or datetime.now(timezone.utc).date().isoformat()
            self._bump(patch, "plan", user)
            return self.get().meta

    def save_inventory(self, parsed: dict, query_date: str, user: str) -> dict:
        with self._lock:
            db = get_db()
            db.inventory.delete_many({})
            _insert_batches(db.inventory, [{"_id": k, "q": v} for k, v in parsed["inventory"].items()])
            patch = dict(parsed["meta"])
            patch["invQueryDate"] = query_date or datetime.now(timezone.utc).date().isoformat()
            self._bump(patch, "inventory", user)
            return self.get().meta

    def save_po(self, parsed: dict, query_date: str, user: str) -> dict:
        with self._lock:
            db = get_db()
            db.open_po.delete_many({})
            _insert_batches(db.open_po, [{"_id": k, "q": v} for k, v in parsed["open_po"].items()])
            patch = dict(parsed["meta"])
            patch["poQueryDate"] = query_date or datetime.now(timezone.utc).date().isoformat()
            self._bump(patch, "po", user)
            return self.get().meta

    def uploads(self) -> dict:
        m = get_db().dataset_meta.find_one({"_id": "meta"}) or {}
        return m.get("uploads") or {}

    # ---------------- shortage summary (links logistics + alerts to MRP) ----------------
    def shortage_summary(self) -> dict:
        """Full open plan (all sites / HPLs) under the current thresholds; cached per data+settings version."""
        from . import settings as settings_svc
        from .analysis import Params
        from .mrp_engine import build_fg_db, get_scoped_fgs, run_multilevel_mrp

        with self._lock:
            ds = self.get()
            cfg = settings_svc.get()
            key = (ds.version, cfg["version"])
            if self._shortage_cache and self._shortage_cache[0] == key:
                return self._shortage_cache[1]
            p = Params()
            fg_map = build_fg_db(ds, p.anchor_tuple(ds), p.date_basis, "ALL")
            res = run_multilevel_mrp(ds, get_scoped_fgs(fg_map, "ALL", "ALL"), False, "ALL", cfg["mrp"])
            out = {"items": {r["codeUp"] for r in res["rows"] if r["status"] == "SHORTAGE"},
                   "shortCount": res["shortCount"], "criticalCount": res["criticalCount"]}
            self._shortage_cache = (key, out)
            return out

    def shortage_items(self) -> set[str]:
        return self.shortage_summary()["items"]


store = DatasetStore()
