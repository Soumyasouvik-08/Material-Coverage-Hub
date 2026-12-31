"""Excel (xlsxwriter) and PDF (reportlab) renderers for MRP, where-used and shipment reports.

xlsxwriter is the Python counterpart of ExcelJS: styled headers, frozen panes,
auto-filters and number formats, streamed from memory."""
from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any, Iterable

import xlsxwriter

HEAD_BG = "#0F172A"
HEAD_FG = "#E2E8F0"


def _wb(buf: io.BytesIO):
    return xlsxwriter.Workbook(buf, {"in_memory": True, "default_date_format": "yyyy-mm-dd"})


def _write_table(wb, ws, headers: list[str], rows: Iterable[list[Any]], widths: list[int] | None = None,
                 num_cols: set[int] | None = None) -> int:
    head = wb.add_format({"bold": True, "bg_color": HEAD_BG, "font_color": HEAD_FG, "border": 1,
                          "border_color": "#334155", "text_wrap": True, "valign": "vcenter"})
    num = wb.add_format({"num_format": "#,##0.0000"})
    for c, h in enumerate(headers):
        ws.write(0, c, h, head)
        ws.set_column(c, c, (widths[c] if widths and c < len(widths) else max(12, min(36, len(h) + 4))))
    r = 0
    for r, row in enumerate(rows, start=1):
        for c, v in enumerate(row):
            if num_cols and c in num_cols and isinstance(v, (int, float)):
                ws.write_number(r, c, v, num)
            else:
                ws.write(r, c, v)
    ws.freeze_panes(1, 2)
    ws.autofilter(0, 0, max(r, 1), len(headers) - 1)
    ws.set_row(0, 30)
    return r


def mrp_rows_xlsx(rows: list[dict], buckets: list[dict], sheet_name: str = "MRP") -> bytes:
    buf = io.BytesIO()
    wb = _wb(buf)
    ws = wb.add_worksheet(sheet_name[:31])
    headers = ["Level", "Component", "Description", "Process / Category", "P/L/M", "UOM", "Supplier", "Scoped FGs",
               "Unnetted Gross Req", "Saved by Parent Stock", "Netted Req", "On-Hand", "Open PO (P Only)",
               "Net Shortage", "Status"] + [f"Net Req ({b['label']})" for b in buckets]
    data = []
    for r in rows:
        data.append([f"L{r['lvl']}", r["code"], r["desc"], r["proc"], r["pm"], r["um"], r["sup"], r["fgCount"],
                     round(r["cumUnnetReq"], 4), round(r["savedByParent"], 4), round(r["cumNetReq"], 4),
                     round(r["onHand"], 4), round(r["openPO"], 4) if r["pm"] == "P" else 0,
                     round(r["shortage"], 4), r["status"]] + [round(x, 4) for x in r["bucketNet"]])
    _write_table(wb, ws, headers, data, widths=[7, 22, 38, 24, 7, 7, 24, 10] + [16] * 7 + [15] * 6,
                 num_cols=set(range(8, len(headers))) - {14})
    wb.close()
    return buf.getvalue()


def where_used_xlsx(component: str, matches: list[dict]) -> bytes:
    buf = io.BytesIO()
    wb = _wb(buf)
    ws = wb.add_worksheet("WhereUsed")
    headers = ["Component", "FG Part", "HPL", "Item Group", "Direct Parent", "BOM Level", "Edge Factor",
               "FG Open Qty", "Unnetted Req", "Parent QOH"]
    data = [[component, m["fgCode"], m["hpl"], m["grp"], m["parent"], m["lvl"], m["factor"], m["fgOpen"],
             round(m["fgOpen"] * m["factor"], 4), m["pQoh"]] for m in matches]
    _write_table(wb, ws, headers, data, widths=[22, 22, 8, 16, 22, 10, 12, 14, 14, 14], num_cols={6, 7, 8, 9})
    wb.close()
    return buf.getvalue()


def shipments_xlsx(rows: list[dict]) -> bytes:
    buf = io.BytesIO()
    wb = _wb(buf)
    ws = wb.add_worksheet("Shipments")
    headers = ["Shipment No", "Reference", "Direction", "Mode", "Carrier", "Tracking No", "Origin", "Destination",
               "ETD", "ETA", "ATA", "Need By", "Status", "Risk", "Days to ETA", "Items", "Shortage Items"]
    data = [[r["shipmentNo"], r["reference"], r["direction"], r["mode"], r["carrier"], r["trackingNo"],
             r["origin"]["name"], r["destination"]["name"], r.get("etd") or "", r.get("eta") or "",
             r.get("ata") or "", r.get("needBy") or "", r["status"], r["risk"],
             r["daysToEta"] if r["daysToEta"] is not None else "",
             ", ".join(f"{l['item']} x{l['qty']:g}" for l in r["lines"]), ", ".join(r["shortageItems"])]
            for r in rows]
    _write_table(wb, ws, headers, data, widths=[18, 18, 10, 9, 18, 18, 22, 22, 11, 11, 11, 11, 15, 8, 10, 40, 30])
    wb.close()
    return buf.getvalue()


def template_xlsx(headers: list[str], sheet: str = "Data") -> bytes:
    buf = io.BytesIO()
    wb = _wb(buf)
    ws = wb.add_worksheet(sheet)
    _write_table(wb, ws, headers, [], widths=[max(14, len(h) + 4) for h in headers])
    info = wb.add_worksheet("Info")
    info.write(0, 0, "Query Date")
    info.write(0, 1, datetime.now(timezone.utc).date().isoformat())
    wb.close()
    return buf.getvalue()


# ----------------------------- PDF -----------------------------

def _pdf(title: str, subtitle: str, headers: list[str], data: list[list[str]], col_widths: list[float],
         max_rows: int = 600) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=10 * mm, rightMargin=10 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm, title=title)
    ss = getSampleStyleSheet()
    small = ParagraphStyle("small", parent=ss["BodyText"], fontSize=7, leading=8.5)
    story = [Paragraph(title, ss["Title"]), Paragraph(subtitle, small), Spacer(1, 4 * mm)]
    shown = data[:max_rows]
    head_style = ParagraphStyle("head", parent=small, textColor=colors.white)
    cells = [[Paragraph(f"<b>{h}</b>", head_style) for h in headers]] + \
            [[Paragraph(str(c).replace("&", "&amp;").replace("<", "&lt;"), small) for c in row] for row in shown]
    t = Table(cells, colWidths=[w * mm for w in col_widths], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(t)
    if len(data) > max_rows:
        story += [Spacer(1, 3 * mm), Paragraph(f"Showing first {max_rows} of {len(data)} rows. Use the Excel export for the full list.", small)]
    doc.build(story)
    return buf.getvalue()


def _f(v: float) -> str:
    if abs(v) < 1e-9:
        return "0"
    if abs(v) < 1:
        return f"{v:,.4f}"
    if abs(v) < 100:
        return f"{v:,.2f}"
    return f"{v:,.0f}"


def mrp_rows_pdf(title: str, subtitle: str, rows: list[dict]) -> bytes:
    headers = ["Lvl", "Component / Description", "Process", "P/L/M", "UOM", "Unnetted", "Saved by Parent",
               "Netted Req", "On-Hand", "Open PO", "Shortage", "Status"]
    data = [[f"L{r['lvl']}", f"{r['code']} — {r['desc']}", r["proc"], r["pm"], r["um"], _f(r["cumUnnetReq"]),
             _f(r["savedByParent"]), _f(r["cumNetReq"]), _f(r["onHand"]), _f(r["openPO"]) if r["pm"] == "P" else "—",
             _f(r["shortage"]), r["status"]] for r in rows]
    return _pdf(title, subtitle, headers, data, [9, 70, 32, 11, 11, 22, 22, 22, 22, 22, 22, 28])


def where_used_pdf(component: str, matches: list[dict]) -> bytes:
    headers = ["FG Part", "HPL / Group", "Direct Parent", "Lvl", "Edge Factor", "FG Open Qty", "Unnetted Req", "Parent QOH"]
    data = [[m["fgCode"], f"HPL {m['hpl']} / {m['grp']}", m["parent"], f"L{m['lvl']}", _f(m["factor"]),
             _f(m["fgOpen"]), _f(m["fgOpen"] * m["factor"]), _f(m["pQoh"]) if m["lvl"] > 1 else "—"] for m in matches]
    return _pdf(f"Where-Used — {component}", f"{len(matches)} paths", headers, data, [45, 40, 45, 12, 25, 28, 28, 28])


def shipments_pdf(rows: list[dict]) -> bytes:
    headers = ["Shipment", "Reference", "Mode", "Carrier", "Route", "ETA", "Status", "Risk", "Shortage items"]
    data = [[r["shipmentNo"], r["reference"], r["mode"], r["carrier"],
             f"{r['origin']['name'] or '?'} → {r['destination']['name'] or '?'}", r.get("eta") or "",
             r["status"], r["risk"], ", ".join(r["shortageItems"])] for r in rows]
    return _pdf("Shipment Tracking Report", f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC — {len(rows)} shipments",
                headers, data, [28, 30, 16, 30, 62, 22, 26, 14, 45])
