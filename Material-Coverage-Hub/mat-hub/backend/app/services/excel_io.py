"""Spreadsheet / CSV reading (QAD exports) → list of row dicts, mirroring
XLSX.utils.sheet_to_json(sheet, {defval: ''})."""
from __future__ import annotations

import csv
import io
from typing import Any

from .jsutil import iso_date


class IngestError(ValueError):
    pass


def _clean_header(v: Any) -> str:
    return "" if v is None else str(v).strip()


def read_rows(content: bytes, filename: str) -> tuple[list[dict], str]:
    """Returns (rows, query_date). query_date comes from an 'Info' sheet, if any."""
    name = (filename or "").lower()
    if name.endswith(".csv") or name.endswith(".txt"):
        return _read_csv(content), ""
    if name.endswith(".xlsx") or name.endswith(".xlsm") or name.endswith(".xltx"):
        return _read_xlsx(content)
    if name.endswith(".xls"):
        raise IngestError("Legacy .xls is not supported. Re-save the QAD export as .xlsx or .csv.")
    raise IngestError("Unsupported file type. Upload .xlsx or .csv exports.")


def _read_csv(content: bytes) -> list[dict]:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = content.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:  # pragma: no cover
        raise IngestError("Cannot decode CSV file.")
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    return _rows_from_matrix(reader)


def _rows_from_matrix(matrix) -> list[dict]:
    it = iter(matrix)
    headers: list[str] = []
    for first in it:
        headers = [_clean_header(h) for h in first]
        if any(headers):
            break
    if not any(headers):
        return []
    rows: list[dict] = []
    for raw in it:
        if raw is None or all(c is None or c == "" for c in raw):
            continue
        row: dict[str, Any] = {}
        for i, h in enumerate(headers):
            if not h:
                continue
            v = raw[i] if i < len(raw) else None
            row[h] = "" if v is None else v
        rows.append(row)
    return rows


def _read_xlsx(content: bytes) -> tuple[list[dict], str]:
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise IngestError(f"Cannot open workbook: {exc}") from exc
    try:
        sheet = wb["Data"] if "Data" in wb.sheetnames else wb[wb.sheetnames[0]]
        rows = _rows_from_matrix(sheet.iter_rows(values_only=True))
        qdate = ""
        if "Info" in wb.sheetnames:
            qdate = _query_date(wb["Info"])
        return rows, qdate
    finally:
        wb.close()


def _query_date(ws) -> str:
    for r in ws.iter_rows(values_only=True):
        cells = list(r)
        for i in range(len(cells) - 1):
            if "query date" in str(cells[i] or "").lower():
                d = iso_date(cells[i + 1])
                if d:
                    return d
    return ""
