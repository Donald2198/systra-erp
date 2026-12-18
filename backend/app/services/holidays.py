"""Feriados de Nicaragua.

Feriados nacionales obligatorios con goce de salario — Código del Trabajo (Ley 185) art. 66, reformado por la
Ley 1272 (vigente desde el 20 de enero de 2026, agrega 18 de enero, 2 y 21 de febrero y 8 de noviembre), más el
30 de mayo (Día de las Madres, decreto de asueto con goce de salario). Las horas laboradas en feriado se pagan como
extraordinarias (art. 62: doble). Los feriados locales (p. ej. fiestas patronales de Managua 1 y 10 de agosto) los
agrega cada empresa. Verificado en diciembre de 2026; confirme con su asesor laboral ante nuevos decretos.
"""
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import BusinessError
from ..models.hr import Holiday

LEY_1272 = date(2026, 1, 20)
FIXED = [((1, 1), "Año Nuevo", None), ((1, 18), "Natalicio de Rubén Darío", LEY_1272),
         ((2, 2), "Día Nacional de la Reconciliación y la Paz", LEY_1272), ((2, 21), "Paso a la inmortalidad de Augusto C. Sandino", LEY_1272),
         ((5, 1), "Día Internacional de los Trabajadores", None), ((5, 30), "Día de las Madres", None),
         ((7, 19), "Aniversario de la Revolución Popular Sandinista", None), ((9, 14), "Batalla de San Jacinto", None),
         ((9, 15), "Día de la Independencia", None), ((11, 8), "Paso a la inmortalidad del Comandante Carlos Fonseca", LEY_1272),
         ((12, 8), "Día de la Inmaculada Concepción", None), ((12, 25), "Navidad", None)]
SCOPES = {"national": "Nacional", "local": "Local (municipio)", "company": "De la empresa"}


def easter(y: int) -> date:
    """Domingo de Pascua (algoritmo gregoriano anónimo de Meeus/Jones/Butcher)."""
    a, b, c = y % 19, y // 100, y % 100
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(y, month, day + 1)


def national_holidays(year: int) -> list[tuple[date, str]]:
    out = [(date(year, m, d), name) for (m, d), name, since in FIXED if not since or date(year, m, d) >= since]
    e = easter(year)
    out += [(e - timedelta(days=3), "Jueves Santo"), (e - timedelta(days=2), "Viernes Santo")]
    return sorted(out)


def ensure_year(db: Session, cid: int, year: int) -> int:
    """Carga los feriados nacionales del año en la empresa (sin duplicar ni tocar los que el usuario modificó)."""
    have = set(db.scalars(select(Holiday.date).where(Holiday.company_id == cid, Holiday.date >= date(year, 1, 1),
                                                     Holiday.date <= date(year, 12, 31))))
    n = 0
    for d, name in national_holidays(year):
        if d not in have:
            db.add(Holiday(company_id=cid, date=d, name=name, scope="national", paid=True))
            n += 1
    if n:
        db.flush()
    return n


def holiday_dates(db: Session, cid: int, d1: date, d2: date) -> set[date]:
    for y in range(d1.year, d2.year + 1):
        ensure_year(db, cid, y)
    return set(db.scalars(select(Holiday.date).where(Holiday.company_id == cid, Holiday.date >= d1, Holiday.date <= d2)))


def save(db: Session, cid: int, data: dict, h: Holiday | None = None) -> Holiday:
    name = (data.get("name") or "").strip()
    if not name:
        raise BusinessError("Indique el nombre del feriado")
    if data.get("scope", "local") not in SCOPES:
        raise BusinessError("Tipo de feriado inválido")
    dup = db.scalar(select(Holiday).where(Holiday.company_id == cid, Holiday.date == data["date"]))
    if dup and (h is None or dup.id != h.id):
        raise BusinessError(f"Ya existe un feriado el {data['date']:%d/%m/%Y}: {dup.name}")
    if h is None:
        h = Holiday(company_id=cid)
        db.add(h)
    h.date, h.name, h.scope, h.paid = data["date"], name[:160], data.get("scope", "local"), bool(data.get("paid", True))
    db.flush()
    return h
