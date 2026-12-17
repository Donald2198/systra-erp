"""Importación/exportación del catálogo de cuentas.

Admite el formato original del cliente (Código | Nombre de la cuenta | Grupo | Moneda de la cuenta | Tipo)
y el formato de exportación de SyStra (mismas columnas + Tipo SyStra, Naturaleza, Nivel, Padre...).
El análisis devuelve la lista de inconsistencias detectadas y las correcciones aplicadas, para que el
contador las revise. Nada se corrige en silencio.
"""
import io
import re
from dataclasses import dataclass, field

from openpyxl import Workbook, load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import BusinessError
from ..models import ACCOUNT_TYPES, Account

# Nombres para niveles que el Excel no define explícitamente (se marcan como generados)
SYNTH_NAMES = {
    "19": "Depreciación y Amortización Acumulada",
    "21": "Pasivo Circulante",
    "31": "Capital Contable",
    "41": "Ingresos por Ventas",
    "51": "Costo de Ventas",
    "511": "Costo de Venta de Bienes y Servicios",
    "63": "Gastos de Ventas",
    "641": "Otros Gastos Financieros y Diversos",
    "71": "Otros Ingresos",
}

TYPE_LABEL_TO_INTERNAL = {v[0].lower(): k for k, v in ACCOUNT_TYPES.items()}


@dataclass
class Issue:
    row: int | None
    code: str | None
    severity: str  # error / corregido / advertencia / info
    message: str

    def as_dict(self):
        return self.__dict__


@dataclass
class ParsedCatalog:
    accounts: list[dict] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)

    def summary(self):
        lv = {}
        for a in self.accounts:
            lv[a["level"]] = lv.get(a["level"], 0) + 1
        return {"total": len(self.accounts), "por_nivel": lv, "detalle": lv.get(4, 0),
                "inconsistencias": len([i for i in self.issues if i.severity != "info"])}


def _clean(v):
    if v is None:
        return None
    s = str(v).strip()
    s = re.sub(r"\s+", " ", s)
    return s or None


def _code(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, float):
        return str(int(v))
    return str(v).strip().replace(".", "").replace("-", "")


def infer_type(code: str, name: str, source_type: str | None) -> str:
    n = name.lower()
    p3 = code[:3]
    if code.startswith("111"):
        return "asset_current" if "transitoria" in n else "asset_cash"
    if code.startswith("112"):
        if "provisi" in n or "incobrable" in n:
            return "asset_contra"
        return "asset_receivable" if code in ("11201000", "11202000", "11204000", "11205000") else "asset_current"
    if code.startswith("113"):
        return "asset_contra" if "estimaci" in n or "obsole" in n else "asset_inventory"
    if p3 in ("114", "115"):
        return "asset_current"
    if code.startswith("121"):
        return "asset_fixed"
    if code.startswith("122"):
        return "asset_fixed" if "intangible" in n else "asset_noncurrent"
    if code.startswith("19") or code.startswith("191"):
        return "asset_contra"
    if code.startswith("1"):
        return "asset_current"
    if code.startswith("211"):
        return "liability_payable"
    if code.startswith("212"):
        return "liability_credit_card"
    if code.startswith("2"):
        return "liability_current"
    if code.startswith("3"):
        return "equity_current_year" if "resultado del periodo" in n or "resultado del período" in n else "equity"
    if code.startswith("4"):
        return "income_contra" if "descuento" in n or "devoluci" in n else "income"
    if code.startswith("5"):
        return "cost_of_revenue"
    if code.startswith("64"):
        return "expense_other"
    if code.startswith("6"):
        if (p3 in ("613", "623")) and ("deprecia" in n or "amortiza" in n):
            return "expense_depreciation"
        return "expense"
    if code.startswith("7"):
        return "income_other"
    if source_type and source_type.lower() in TYPE_LABEL_TO_INTERNAL:
        return TYPE_LABEL_TO_INTERNAL[source_type.lower()]
    return "asset_current"


def level_of(code: str) -> int:
    return {1: 1, 2: 2, 3: 3}.get(len(code), 4)


def parent_code_of(code: str) -> str | None:
    if len(code) == 1:
        return None
    if len(code) == 2:
        return code[:1]
    if len(code) == 3:
        return code[:2]
    return code[:3]


def parse_catalog(content: bytes) -> ParsedCatalog:
    wb = load_workbook(io.BytesIO(content), data_only=True)
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        raise BusinessError("El archivo está vacío")
    header = [(_clean(h) or "").lower() for h in rows[0]]

    def col(*names):
        for n in names:
            for i, h in enumerate(header):
                if h.startswith(n):
                    return i
        return None

    c_code, c_name = col("código", "codigo"), col("nombre")
    c_group, c_cur, c_type = col("grupo"), col("moneda"), col("tipo de cuenta", "tipo")
    c_systype, c_active, c_notes = col("tipo systra"), col("activa"), col("notas")
    if c_code is None or c_name is None:
        raise BusinessError("Encabezados requeridos: 'Código' y 'Nombre de la cuenta'")
    # Notas libres del formato original (columna G sin encabezado)
    c_free_note = 6 if len(header) > 6 and not header[6] else None

    out = ParsedCatalog()
    by_code: dict[str, dict] = {}
    pending_headers: list[tuple[int, str]] = []
    group_labels: dict[str, str] = {}

    def add(acc, rownum):
        by_code[acc["code"]] = acc
        out.accounts.append(acc)

    for rownum, r in enumerate(rows[1:], start=2):
        r = list(r) + [None] * 12
        code, name = _code(r[c_code]), _clean(r[c_name])
        if not code and not name:
            continue
        if not code and name:  # encabezado sin código: se resuelve con la siguiente cuenta codificada
            pending_headers.append((rownum, name))
            continue
        if not name:
            out.issues.append(Issue(rownum, code, "error", "Cuenta sin nombre: omitida"))
            continue
        if not code.isdigit():
            out.issues.append(Issue(rownum, code, "error", f"Código no numérico '{code}': omitida"))
            continue
        original = code
        if len(code) == 7:
            code = original[:5] + "0" + original[5:]  # p.ej. 1130500 -> 11305000 (subgrupo 113, cuenta 05)
            out.issues.append(Issue(rownum, original, "corregido",
                                    f"Código de 7 dígitos '{original}' normalizado a 8 dígitos '{code}' ({name})"))
        if len(code) not in (1, 2, 3, 8):
            out.issues.append(Issue(rownum, code, "advertencia", f"Longitud de código no estándar ({len(code)} dígitos)"))
        if code in by_code:
            new = code
            base = int(code[:5])
            while new in by_code:
                base += 1
                new = f"{base:05d}{code[5:]}"
            out.issues.append(Issue(rownum, code, "corregido",
                                    f"Código duplicado {code} ('{by_code[code]['name']}' y '{name}'): a '{name}' se le asignó {new}"))
            code = new
        # Resolver encabezados sin código pendientes
        for hrow, hname in pending_headers:
            for plen in (1, 2):
                pc = code[:plen]
                if pc not in by_code and len(code) > plen:
                    add({"code": pc, "name": hname, "level": plen, "is_group": True, "source_type": None,
                         "source_group": None, "currency_code": None, "notes": None, "generated": False,
                         "account_type": infer_type(pc, hname, None)}, hrow)
                    out.issues.append(Issue(hrow, pc, "info", f"Encabezado sin código '{hname}' asignado al código {pc}"))
                    break
            else:
                out.issues.append(Issue(hrow, None, "advertencia", f"Encabezado sin código '{hname}' no se pudo ubicar"))
        pending_headers = []

        group = _clean(r[c_group]) if c_group is not None else None
        src_type = _clean(r[c_type]) if c_type is not None else None
        cur_raw = _clean(r[c_cur]) if c_cur is not None else None
        notes = _clean(r[c_notes]) if c_notes is not None else (_clean(r[c_free_note]) if c_free_note is not None else None)
        if group:
            m = re.match(r"^(\d+)\s+(.*)$", group)
            if m:
                gcode, gname = m.group(1), m.group(2)
                if len(code) == 8 and gcode != code[:3]:
                    out.issues.append(Issue(rownum, code, "advertencia",
                                            f"El grupo '{group}' no coincide con el prefijo del código ({code[:3]}); se usa el prefijo"))
                elif len(gcode) == 3:
                    group_labels.setdefault(gcode, gname)
        elif len(code) == 8:
            out.issues.append(Issue(rownum, code, "corregido", f"Cuenta sin grupo: se ubica por su código en el subgrupo {code[:3]}"))
        currency = None
        if cur_raw:
            up = cur_raw.upper()
            if up in ("NIO", "USD"):
                currency = up
            elif "DÓLAR" in up or "DOLAR" in up or "USD" in up:
                currency = "USD"
                out.issues.append(Issue(rownum, code, "corregido", f"Moneda '{cur_raw}' interpretada como USD"))
            else:
                out.issues.append(Issue(rownum, code, "advertencia", f"Moneda desconocida '{cur_raw}'"))
        elif len(code) == 8 and code.startswith("111") and re.search(r"(U\$|M\.E\.)", name):
            currency = "USD"
            out.issues.append(Issue(rownum, code, "corregido", f"'{name}' sin moneda; por su nombre se asigna USD"))
        elif len(code) == 8 and code.startswith("111") and re.search(r"(C\$|M\.N\.)", name):
            currency = "NIO"
        if not src_type and len(code) == 8:
            out.issues.append(Issue(rownum, code, "corregido", "Cuenta sin 'Tipo': se infiere por su código"))
        sys_type = _clean(r[c_systype]) if c_systype is not None else None
        acc_type = sys_type if sys_type in ACCOUNT_TYPES else infer_type(code, name, src_type)
        active = True
        if c_active is not None and r[c_active] is not None:
            active = str(r[c_active]).strip().lower() in ("1", "si", "sí", "true", "x", "yes")
        add({"code": code, "name": name, "level": level_of(code), "is_group": len(code) < 8,
             "source_type": src_type, "source_group": group, "currency_code": currency if currency != "NIO" else None,
             "notes": notes, "generated": False, "account_type": acc_type, "active": active}, rownum)

    # Completar jerarquía: subgrupos de 3 dígitos y grupos de 2 dígitos faltantes
    for acc in list(out.accounts):
        code = acc["code"]
        pc = parent_code_of(code)
        while pc and pc not in by_code:
            name = group_labels.get(pc) or SYNTH_NAMES.get(pc) or f"Grupo {pc}"
            add({"code": pc, "name": name, "level": level_of(pc), "is_group": True, "source_type": None,
                 "source_group": None, "currency_code": None, "generated": True, "account_type": infer_type(pc, name, None),
                 "notes": "Nivel generado por SyStra para completar la jerarquía del catálogo"}, None)
            sev = "info" if pc in group_labels else "corregido"
            out.issues.append(Issue(None, pc, sev, f"Se creó la cuenta de agrupación {pc} '{name}'"))
            pc = parent_code_of(pc)
    # Observaciones contables (no se modifican; requieren decisión del contador)
    if "113" in group_labels and "biol" in group_labels["113"].lower():
        out.issues.append(Issue(None, "113", "advertencia", "El subgrupo 113 se llama 'Activos Biológicos No Consumibles' pero contiene inventarios; se respeta el nombre original"))
    for a in out.accounts:
        if a["code"] == "62307000":
            out.issues.append(Issue(None, a["code"], "advertencia", "'Seguros contra Asalto y Robo' está dentro de Depreciaciones (623); se clasifica como gasto operativo"))
        if a["code"] == "19107000":
            out.issues.append(Issue(None, a["code"], "advertencia", "'Amortización de Cuentas Incobrables' está dentro de depreciación acumulada (191); se respeta la ubicación, revisar con el contador"))
    out.accounts.sort(key=lambda a: (a["code"].ljust(8, "0"), len(a["code"])))
    return out


def load_catalog(db: Session, company_id: int, parsed: ParsedCatalog, update_existing: bool = True) -> dict:
    """Crea/actualiza cuentas por código (upsert). Nunca elimina cuentas existentes."""
    existing = {a.code: a for a in db.scalars(select(Account).where(Account.company_id == company_id))}
    created = updated = 0
    for a in sorted(parsed.accounts, key=lambda x: (len(x["code"]) if len(x["code"]) < 8 else 8, x["code"])):
        atype = a["account_type"]
        cls, nature = ACCOUNT_TYPES[atype][1], ACCOUNT_TYPES[atype][2]
        parent = existing.get(parent_code_of(a["code"]) or "")
        acc = existing.get(a["code"])
        if acc is None:
            acc = Account(company_id=company_id, code=a["code"])
            db.add(acc)
            existing[a["code"]] = acc
            created += 1
        elif not update_existing:
            continue
        else:
            updated += 1
        acc.name = a["name"]
        acc.level = a["level"]
        acc.is_group = a["is_group"]
        acc.account_type = atype
        acc.account_class = cls
        acc.nature = nature
        acc.currency_code = a.get("currency_code")
        acc.reconcile = atype in ("asset_receivable", "liability_payable", "asset_cash")
        acc.source_type = a.get("source_type")
        acc.source_group = a.get("source_group")
        acc.notes = a.get("notes")
        acc.active = a.get("active", True)
        db.flush()
        acc.parent_id = parent.id if parent else None
    db.flush()
    return {"created": created, "updated": updated}


def export_catalog(db: Session, company_id: int) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Catálogo"
    ws.append(["Código", "Nombre de la cuenta", "Grupo", "Moneda de la cuenta", "Tipo", "Tipo SyStra", "Naturaleza",
               "Nivel", "Cuenta padre", "Es grupo", "Activa", "Notas"])
    accounts = db.scalars(select(Account).where(Account.company_id == company_id)).all()
    by_id = {a.id: a for a in accounts}
    for a in sorted(accounts, key=lambda x: (x.code.ljust(8, "0"), len(x.code))):
        p = by_id.get(a.parent_id)
        ws.append([a.code, a.name, a.source_group or (f"{p.code} {p.name}" if p else None), a.currency_code,
                   a.source_type or ACCOUNT_TYPES[a.account_type][0], a.account_type,
                   "Deudora" if a.nature == "debit" else "Acreedora", a.level, p.code if p else None,
                   "Sí" if a.is_group else "No", "Sí" if a.active else "No", a.notes])
    for col, w in zip("ABCDEFGHIJKL", (12, 48, 40, 10, 24, 22, 12, 7, 12, 9, 8, 40)):
        ws.column_dimensions[col].width = w
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
