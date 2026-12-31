"""Database access: MongoDB (production) with a small in-memory stand-in that
implements only the pymongo calls this app uses (tests / offline dev)."""
from __future__ import annotations

import os
import copy
import re
import threading
import uuid
from typing import Any, Iterable

from .config import get_settings


# ----------------------------- in-memory fallback -----------------------------

def _match(doc: dict, flt: dict) -> bool:
    for k, cond in flt.items():
        if k == "$or":
            if not any(_match(doc, c) for c in cond):
                return False
            continue
        val = doc
        for part in k.split("."):
            val = val.get(part) if isinstance(val, dict) else None
        if isinstance(cond, dict) and any(str(x).startswith("$") for x in cond):
            for op, arg in cond.items():
                if op == "$in" and val not in arg:
                    return False
                if op == "$nin" and val in arg:
                    return False
                if op == "$ne" and val == arg:
                    return False
                if op == "$gte" and not (val is not None and val >= arg):
                    return False
                if op == "$gt" and not (val is not None and val > arg):
                    return False
                if op == "$lte" and not (val is not None and val <= arg):
                    return False
                if op == "$lt" and not (val is not None and val < arg):
                    return False
                if op == "$exists" and (val is not None) != bool(arg):
                    return False
                if op == "$regex" and not re.search(arg, str(val or ""), re.I if cond.get("$options") == "i" else 0):
                    return False
        elif val != cond:
            return False
    return True


class _Cursor:
    def __init__(self, docs: list[dict]):
        self._docs = docs

    def sort(self, key, direction=1):
        keys = key if isinstance(key, list) else [(key, direction)]
        for k, d in reversed(keys):
            self._docs.sort(key=lambda x, k=k: (x.get(k) is None, x.get(k)), reverse=(d == -1))
        return self

    def limit(self, n: int):
        if n:
            self._docs = self._docs[:n]
        return self

    def skip(self, n: int):
        self._docs = self._docs[n:]
        return self

    def __iter__(self):
        return iter(copy.deepcopy(self._docs))


class MemoryCollection:
    def __init__(self) -> None:
        self._docs: dict[Any, dict] = {}
        self._lock = threading.RLock()

    def create_index(self, *a, **k):
        return None

    def insert_one(self, doc: dict):
        with self._lock:
            doc = copy.deepcopy(doc)
            doc.setdefault("_id", uuid.uuid4().hex)
            if doc["_id"] in self._docs:
                raise ValueError("duplicate _id")
            self._docs[doc["_id"]] = doc
        return type("R", (), {"inserted_id": doc["_id"]})

    def insert_many(self, docs: Iterable[dict]):
        for d in docs:
            self.insert_one(d)

    def find(self, flt: dict | None = None, projection: dict | None = None):
        with self._lock:
            out = [d for d in self._docs.values() if _match(d, flt or {})]
        if projection:
            inc = [k for k, v in projection.items() if v and k != "_id"]
            exc = [k for k, v in projection.items() if not v]
            shaped = []
            for d in out:
                if inc:
                    shaped.append({k: d[k] for k in inc + ["_id"] if k in d and (k != "_id" or projection.get("_id", 1))})
                else:
                    shaped.append({k: v for k, v in d.items() if k not in exc})
            out = shaped
        return _Cursor(out)

    def find_one(self, flt: dict | None = None, projection: dict | None = None):
        for d in self.find(flt, projection):
            return d
        return None

    def count_documents(self, flt: dict | None = None) -> int:
        with self._lock:
            return sum(1 for d in self._docs.values() if _match(d, flt or {}))

    def update_one(self, flt: dict, update: dict, upsert: bool = False):
        with self._lock:
            target = next((d for d in self._docs.values() if _match(d, flt)), None)
            if target is None:
                if not upsert:
                    return type("R", (), {"matched_count": 0, "modified_count": 0})
                target = {k: v for k, v in flt.items() if not k.startswith("$") and not isinstance(v, dict)}
                target.update(copy.deepcopy(update.get("$setOnInsert", {})))
                target.setdefault("_id", uuid.uuid4().hex)
                self._docs[target["_id"]] = target
            for k, v in update.get("$set", {}).items():
                _set_path(target, k, copy.deepcopy(v))
            for k, v in update.get("$inc", {}).items():
                target[k] = target.get(k, 0) + v
            for k, v in update.get("$push", {}).items():
                target.setdefault(k, []).append(copy.deepcopy(v))
            for k in update.get("$unset", {}):
                target.pop(k, None)
        return type("R", (), {"matched_count": 1, "modified_count": 1})

    def replace_one(self, flt: dict, doc: dict, upsert: bool = False):
        with self._lock:
            target = next((d for d in self._docs.values() if _match(d, flt)), None)
            if target is None and not upsert:
                return
            new = copy.deepcopy(doc)
            new["_id"] = target["_id"] if target else flt.get("_id", uuid.uuid4().hex)
            self._docs[new["_id"]] = new

    def delete_many(self, flt: dict | None = None):
        with self._lock:
            ids = [i for i, d in self._docs.items() if _match(d, flt or {})]
            for i in ids:
                del self._docs[i]
        return type("R", (), {"deleted_count": len(ids)})

    delete_one = delete_many

    def aggregate(self, *_a, **_k):  # pragma: no cover
        raise NotImplementedError


def _set_path(doc: dict, path: str, value: Any) -> None:
    parts = path.split(".")
    for p in parts[:-1]:
        doc = doc.setdefault(p, {})
    doc[parts[-1]] = value


class MemoryDB:
    def __init__(self) -> None:
        self._cols: dict[str, MemoryCollection] = {}

    def __getitem__(self, name: str) -> MemoryCollection:
        return self._cols.setdefault(name, MemoryCollection())

    def __getattr__(self, name: str) -> MemoryCollection:
        if name.startswith("_"):
            raise AttributeError(name)
        return self[name]


# ----------------------------- accessor -----------------------------

_db = None
_lock = threading.Lock()


def get_db():
    global _db
    if _db is None:
        with _lock:
            if _db is None:
                s = get_settings()
                if s.db_backend == "memory":
                    _db = MemoryDB()
                else:
                    from pymongo import MongoClient

                    # pool sized for a 4 vCPU host running one API worker (default 30 connections)
                    client = MongoClient(s.mongo_uri, serverSelectionTimeoutMS=8000, tz_aware=True,
                                         maxPoolSize=int(os.environ.get("MONGO_MAX_POOL", "30")),
                                         maxIdleTimeMS=60000, appname="material-hub")
                    _db = client[s.mongo_db]
                ensure_indexes(_db)
    return _db


def set_db(db) -> None:  # tests
    global _db
    _db = db


def ensure_indexes(db) -> None:
    db.users.create_index("email", unique=True)
    db.shipments.create_index("shipmentNo", unique=True)
    db.shipments.create_index("status")
    db.shipments.create_index("eta")
    db.shipment_events.create_index([("shipmentNo", 1), ("ts", -1)])
    db.revoked_tokens.create_index("exp", expireAfterSeconds=0)
    db.sso_state.create_index("createdAt", expireAfterSeconds=600)
    db.sso_codes.create_index("createdAt", expireAfterSeconds=120)
    db.audit_log.create_index([("ts", -1)])
