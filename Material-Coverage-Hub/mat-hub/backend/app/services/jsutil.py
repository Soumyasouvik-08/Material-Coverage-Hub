"""Helpers that reproduce the JavaScript coercion semantics used by the original
single-file hub (parseFloat, parseInt, String(), `||`, `??`, object key order),
so the ported logic yields identical numbers for identical input files."""
from __future__ import annotations

import math
import re
from datetime import date, datetime
from typing import Any, Iterable

_FLOAT_RE = re.compile(r"^\s*[+-]?(?:\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)")
_INT_RE = re.compile(r"^\s*[+-]?\d+")
_INDEX_RE = re.compile(r"^(?:0|[1-9]\d*)$")


def parse_float(v: Any) -> float:
    """JS parseFloat(): leading numeric prefix, NaN when none."""
    if v is None or isinstance(v, bool):
        return math.nan
    if isinstance(v, (int, float)):
        return float(v)
    m = _FLOAT_RE.match(str(v))
    return float(m.group(0)) if m else math.nan


def parse_int(v: Any) -> float:
    """JS parseInt(v, 10); returns NaN as float('nan') when not parseable."""
    if v is None or isinstance(v, bool):
        return math.nan
    if isinstance(v, (int, float)):
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            return math.nan
        return float(int(v))
    m = _INT_RE.match(str(v))
    return float(int(m.group(0))) if m else math.nan


def num_or(v: Any, default: float = 0.0) -> float:
    """JS `parseFloat(v) || default` (NaN and 0 both fall back)."""
    x = parse_float(v)
    return default if (math.isnan(x) or x == 0) else x


def js_str(v: Any) -> str:
    """JS String(v) for spreadsheet cell values."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        if math.isnan(v):
            return "NaN"
        if v.is_integer() and abs(v) < 1e21:
            return str(int(v))
        return repr(v)
    if isinstance(v, datetime):
        return v.isoformat()
    return str(v)


def truthy(v: Any) -> bool:
    if v is None or v is False:
        return False
    if isinstance(v, (int, float)):
        return not (v == 0 or (isinstance(v, float) and math.isnan(v)))
    if isinstance(v, str):
        return v != ""
    return True


def js_or(*vals: Any) -> Any:
    """a || b || c  — returns first truthy, else the last value."""
    for v in vals[:-1]:
        if truthy(v):
            return v
    return vals[-1] if vals else None


def pick(row: dict, *keys: str, default: Any = None) -> Any:
    """a ?? b ?? c on row[key]: first key that EXISTS in the row (even if '')."""
    for k in keys:
        if k in row and row[k] is not None:
            return row[k]
    return default


def strip_dot_zero(s: str) -> str:
    return re.sub(r"\.0$", "", s)


def js_key_order(keys: Iterable[str]) -> list[str]:
    """Order keys the way a JS object enumerates them: canonical array-index
    strings ascending first, then the remaining keys in insertion order."""
    ints: list[tuple[int, str]] = []
    rest: list[str] = []
    for k in keys:
        if _INDEX_RE.match(k) and int(k) < 4294967295:
            ints.append((int(k), k))
        else:
            rest.append(k)
    ints.sort(key=lambda t: t[0])
    return [k for _, k in ints] + rest


def iso_date(v: Any) -> str:
    """Port of parseExcelDateCell(): returns YYYY-MM-DD or ''."""
    if v is None or v == "" or v == 0:
        return ""
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if 20000 < v < 80000:
            from datetime import timedelta

            return (datetime(1899, 12, 30) + timedelta(days=float(v))).date().isoformat()
        return ""
    s = str(v).strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        return s[:10]
    try:
        from dateutil import parser as _p  # type: ignore

        return _p.parse(s).date().isoformat()
    except Exception:
        return ""
