from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    email: str
    password: str


class BootstrapIn(BaseModel):
    email: str
    name: str = ""
    password: str


class RefreshIn(BaseModel):
    refreshToken: str


class ExchangeIn(BaseModel):
    code: str


class ScopeIn(BaseModel):
    sites: list[str] = Field(default_factory=list)
    hpls: list[str] = Field(default_factory=list)


class UserCreateIn(BaseModel):
    email: str
    name: str = ""
    role: str = "viewer"
    password: str
    scope: ScopeIn = Field(default_factory=ScopeIn)
    grant: list[str] = Field(default_factory=list)
    deny: list[str] = Field(default_factory=list)


class UserPatchIn(BaseModel):
    role: Optional[str] = None
    active: Optional[bool] = None
    name: Optional[str] = None
    scope: Optional[ScopeIn] = None
    grant: Optional[list[str]] = None
    deny: Optional[list[str]] = None
    password: Optional[str] = None


class RoleIn(BaseModel):
    label: str = ""
    permissions: list[str] = Field(default_factory=list)


class SettingsPatchIn(BaseModel):
    mrp: Optional[dict] = None
    shipments: Optional[dict] = None
    ingest: Optional[dict] = None
    alert_rules: Optional[list[dict]] = None


class AnalysisParams(BaseModel):
    anchor: Optional[str] = None                      # "YYYY-MM"
    dateBasis: Literal["promised", "required"] = "promised"
    site: str = "ALL"
    netFgStock: bool = False
    hpl: str = "ALL"
    group: str = "ALL"
    monthScope: str = "ALL"
    fg: str = ""
    fgSearch: str = ""


class WhereUsedIn(AnalysisParams):
    component: str


class ExportIn(AnalysisParams):
    report: Literal["explorer", "radar", "master", "whereused"]
    format: Literal["xlsx", "pdf"] = "xlsx"
    mode: Literal["single", "scope"] = "single"
    bomFilter: str = "ALL"
    bomSearch: str = ""
    radarSearch: str = ""
    radarCat: str = "ALL"
    radarStatus: str = "SHORT"
    component: str = ""


class PlaceIn(BaseModel):
    name: str = ""
    code: str = ""
    country: str = ""
    lat: Optional[float] = None
    lng: Optional[float] = None


class LineIn(BaseModel):
    item: str
    qty: float = 0
    uom: str = "EA"


class ShipmentIn(BaseModel):
    shipmentNo: str
    reference: str = ""
    direction: str = "inbound"
    mode: str = "road"
    carrier: str = ""
    trackingNo: str = ""
    origin: PlaceIn = Field(default_factory=PlaceIn)
    destination: PlaceIn = Field(default_factory=PlaceIn)
    etd: Optional[str] = None
    eta: Optional[str] = None
    needBy: Optional[str] = None
    status: str = "planned"
    lines: list[LineIn] = Field(default_factory=list)


class EventIn(BaseModel):
    ts: Optional[str] = None
    status: Optional[str] = None
    location: str = ""
    lat: Optional[float] = None
    lng: Optional[float] = None
    note: str = ""
    eta: Optional[str] = None


class CarrierEventIn(EventIn):
    shipmentNo: str


class CarrierBatchIn(BaseModel):
    events: list[CarrierEventIn]


def dump(model: BaseModel) -> dict[str, Any]:
    return model.model_dump()
