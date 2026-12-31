import io

from openpyxl import Workbook


def xlsx_bytes(rows: list[list], sheet="Data", info_query_date: str | None = None) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    for r in rows:
        ws.append(r)
    if info_query_date:
        info = wb.create_sheet("Info")
        info.append(["Query Date", info_query_date])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


BOM_HEADERS = ["Site", "Top Parent Bom Code", "Lvl(C)", "Parent Item", "Component", "Component Desc", "COMP UOM",
               "PM(C)", "PS Quantity Per", "PS Scrap Percent", "PLT(C)", "Commodity", "Supplier", "Structure Type"]

# FG1 -> STAMP1 (x2) -> STRIP (x0.5) ; FG1 -> RESINPART (P, x1); alternate branch must be skipped; scrap credit skipped
BOM_ROWS = [
    ["49560", "FG1", 1, "FG1", "STAMP1", "Stamped contact PIN", "EA", "L", 2, 0, 0, "", "", ""],
    ["49560", "FG1", 2, "STAMP1", "STRIP", "Copper strip C26000", "KG", "P", 0.5, 20, 7, "METAL STRIP", "Wieland", ""],
    ["49560", "FG1", 1, "FG1", "BUY1", "Buy part", "EA", "P", 1, 0, 14, "", "Acme", ""],
    ["49560", "FG1", 1, "FG1", "ALT1", "Alternate", "EA", "BOM", 1, 0, 0, "", "", "A"],
    ["49560", "FG1", 2, "ALT1", "ALTCHILD", "Alt child", "EA", "P", 1, 0, 0, "", "", ""],
    ["49560", "FG1", 1, "FG1", "CREDIT", "Scrap credit", "EA", "P", -1, 0, 0, "", "", ""],
    ["49540", "FG1", 1, "FG1", "WRONGSITE", "Other site", "EA", "P", 9, 0, 0, "", "", ""],
]

PLAN_HEADERS = ["Site", "Order", "Item Number", "Item Description", "HPL", "Item Group", "Cust Sort Name",
                "Required Date", "Promised Due Date", "Qty Ordered", "Quantity Invoiced", "Price", "Currency"]
