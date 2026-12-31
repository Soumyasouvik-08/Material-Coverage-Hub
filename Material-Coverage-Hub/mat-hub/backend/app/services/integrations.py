"""Source adapters. Today the hub ingests QAD Excel / CSV exports; a read-only ODBC
view or REST endpoint can be added later by returning the same list-of-dict rows —
the parsers in ingest.py are source-agnostic."""
from __future__ import annotations

import os
from typing import Protocol


class RowSource(Protocol):
    def fetch(self, feed: str) -> list[dict]:
        """feed ∈ {'bom','plan','inventory','po'} → rows keyed by QAD column header."""


class OdbcViewSource:
    """Read-only ODBC (e.g. a QAD reporting view). Disabled until QAD_ODBC_DSN is set.

    Uses pyodbc (optional dependency). Each feed maps to a SELECT-only view name in
    QAD_ODBC_VIEWS (JSON). Only SELECT on pre-defined views is ever issued."""

    def __init__(self, dsn: str | None = None, views: dict[str, str] | None = None):
        self.dsn = dsn or os.environ.get("QAD_ODBC_DSN", "")
        self.views = views or {}

    def fetch(self, feed: str) -> list[dict]:
        if not self.dsn:
            raise NotImplementedError("ODBC source not configured (set QAD_ODBC_DSN).")
        import pyodbc  # type: ignore

        view = self.views[feed]
        if not view.replace("_", "").replace(".", "").isalnum():
            raise ValueError("Unsafe view name")
        conn = pyodbc.connect(self.dsn, readonly=True, autocommit=True)
        try:
            cur = conn.cursor()
            cur.execute(f"SELECT * FROM {view}")
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]
        finally:
            conn.close()
