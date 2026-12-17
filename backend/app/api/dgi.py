"""DGI: declaración mensual (DMI), archivos VET y datos fiscales de facturación."""
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..core import audit
from ..core.deps import Ctx, require
from ..core.errors import BusinessError
from ..services import dgi
from .common import xlsx_response

router = APIRouter(prefix="/dgi", tags=["DGI / VET"])


def _ym(year, month):
    t = date.today()
    y, m = year or t.year, month or t.month
    if not 1 <= m <= 12:
        raise BusinessError("Mes inválido")
    return y, m


@router.get("/monthly")
def monthly(year: int | None = None, month: int | None = None, ctx: Ctx = Depends(require("reports.read"))):
    y, m = _ym(year, month)
    return dgi.monthly(ctx.db, ctx.company, y, m)


@router.get("/monthly/export")
def monthly_export(year: int | None = None, month: int | None = None, ctx: Ctx = Depends(require("data.export"))):
    y, m = _ym(year, month)
    d = dgi.monthly(ctx.db, ctx.company, y, m)
    audit.log(ctx.db, "export", "DGI", f"{y}-{m:02d}", f"Exportación DMI/VET {m:02d}/{y}")
    ctx.db.commit()
    return xlsx_response(dgi.to_xlsx(ctx.company, d), f"DMI_VET_{y}_{m:02d}.xlsx")


@router.get("/settings")
def get_settings(ctx: Ctx = Depends(require("dashboard.read"))):
    return dgi.dgi_settings(ctx.company)


class DgiSettings(BaseModel):
    renglones: dict[str, str] = {}
    auth_number: str | None = Field(None, max_length=60)
    series: str | None = Field(None, max_length=10)
    range_from: int | None = None
    range_to: int | None = None
    auth_date: date | None = None
    printer: str | None = None
    printer_ruc: str | None = None
    regime: str | None = None
    economic_activity: str | None = None


@router.put("/settings")
def put_settings(data: DgiSettings, ctx: Ctx = Depends(require("taxes.write"))):
    if data.range_from and data.range_to and data.range_from > data.range_to:
        raise BusinessError("El rango de numeración autorizado es inválido")
    s = dict(ctx.company.settings or {})
    old = s.get("dgi") or {}
    new = data.model_dump(mode="json")
    # el correlativo continúa; si cambia el rango autorizado, inicia en el nuevo "desde"
    same_range = old.get("range_from") == new["range_from"] and old.get("series") == new["series"]
    new["next_number"] = old.get("next_number") if same_range else new["range_from"]
    s["dgi"] = new
    ctx.company.settings = s
    audit.log(ctx.db, "update", "Company", ctx.company_id, "Datos fiscales DGI actualizados")
    ctx.db.commit()
    return dgi.dgi_settings(ctx.company)
