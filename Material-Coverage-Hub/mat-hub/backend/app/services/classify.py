"""Item classification for uploaded Master BOMs (port of classifyItemJS)."""
from __future__ import annotations

import re

_RESIN_DESC = re.compile(r"ZYTEL|PA10T|PA9T|LCP |PPA |PBT |ULTEM|LEXAN|VICNYL|NYLON")
_MOULD_CH = re.compile(r"ZYTEL|PA10T|LCP|PPA|PBT|NYLON|VICNYL")
_PLATE_CH = re.compile(r"CHEMICAL|PRECIOUS METALS|GOLD|SILVER")
_PLATE_DESC = re.compile(r"PLATED|PLATING|LUBED|TIN|GOLD")
_STAMP_CH = re.compile(r"METAL STRIP|FLAT BA|WIRES|BRASS|BRONZE")
_STAMP_DESC = re.compile(r"BLNK|BLANK|STAMP|CONT|PIN|TERM|SHELL")
_PACK_DESC = re.compile(r"CARTON|TRAY|BOX|BAG|LABEL|LBL|DESICCANT|TAPE|REEL")


def classify_item(item: str, meta: dict, parent_has_children: set, parent_child_comms: dict,
                  parent_child_descs: dict) -> tuple[str, int]:
    comm = (meta.get("comm") or "").upper()
    desc = (meta.get("desc") or "").upper()
    pm = (meta.get("pm") or "P").upper()
    has_ch = item in parent_has_children
    ch_comms = " | ".join(parent_child_comms.get(item, []))
    ch_descs = " | ".join(parent_child_descs.get(item, []))

    if not has_ch and ("RESIN" in comm or _RESIN_DESC.search(desc)):
        return "Resin (RM)", 1
    if not has_ch and ("METAL STRIP" in comm or "FLAT BA" in comm or "WIRES" in comm or ("STRIP" in desc and pm == "P")):
        return "Copper / Metal Strip (RM)", 1
    if not has_ch and ("CHEMICAL" in comm or "PRECIOUS METALS" in comm or "GOLD" in comm or "SILVER" in comm):
        return "Plating Chem / Precious (RM)", 1
    if has_ch:
        if "RESIN" in ch_comms or _MOULD_CH.search(ch_descs):
            return "Moulding", 0
        if _PLATE_CH.search(ch_comms) or _PLATE_DESC.search(desc):
            return "Plating", 0
        if _STAMP_CH.search(ch_comms) or _STAMP_DESC.search(desc):
            return "Stamping", 0
        return "Inhouse Sub-Assembly", 0
    if "PACKAGING" in comm or _PACK_DESC.search(desc):
        return "Packaging", 0
    if pm in ("L", "M"):
        return "Inhouse Manufacturing", 0
    return "Purchased Component", 0
