"""Administración de aplicaciones por empresa: instalar, activar, desactivar y configurar."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.apps import APP_BY_CODE, APPS, CATEGORIES, CHILDREN
from ..core.errors import BusinessError, NotFound
from ..models import Company, CompanyApp


def _rows(db: Session, cid: int) -> dict[str, CompanyApp]:
    return {r.app_code: r for r in db.scalars(select(CompanyApp).where(CompanyApp.company_id == cid))}


def ensure_company_apps(db: Session, company: Company, user_id=None):
    """Instala las aplicaciones disponibles que la empresa nunca ha tenido (empresas nuevas o actualizaciones)."""
    rows = _rows(db, company.id)
    for a in APPS:
        if a["status"] == "available" and a["code"] not in rows:
            db.add(CompanyApp(company_id=company.id, app_code=a["code"], state="active", settings={}, installed_by=user_id))
    db.flush()


def is_active(db: Session, cid: int, code: str) -> bool:
    if APP_BY_CODE[code]["core"]:
        return True
    return db.scalar(select(CompanyApp.state).where(CompanyApp.company_id == cid, CompanyApp.app_code == code)) == "active"


def user_can_access(app: dict, perms: set[str]) -> bool:
    return not app["perms"] or any(p in perms for p in app["perms"])


def list_apps(db: Session, cid: int, perms: set[str]) -> list[dict]:
    rows = _rows(db, cid)
    out = []
    for i, a in enumerate(APPS):
        r = rows.get(a["code"])
        st = (r.state if r else "not_installed") if a["status"] == "available" else "coming"
        if a["core"] and a["status"] == "available":
            st = "active"
        settings = (r.settings if r else None) or {}
        out.append({**a, "category_name": CATEGORIES[a["category"]], "state": st, "settings": settings,
                    "label": settings.get("label") or a["name"], "sequence": settings.get("sequence", (i + 1) * 10),
                    "accessible": user_can_access(a, perms),
                    "dependents": [b["code"] for b in APPS if a["code"] in b["depends"]]})
    # Aplicaciones integradas (v0.7): la principal es accesible si el usuario puede usar alguna de sus integradas, y la
    # integrada se oculta del portal mientras su principal esté activa y accesible.
    by = {a["code"]: a for a in out}
    for a in out:
        kids = [by[c] for c in CHILDREN.get(a["code"], []) if by[c]["state"] == "active" and by[c]["accessible"]]
        a["children"] = [k["code"] for k in kids]
        if a["state"] == "active" and kids and not a["accessible"]:
            a["accessible"] = True
            a["via_children"] = True
    for a in out:
        p = by.get(a["parent"]) if a["parent"] else None
        a["hosted_by"] = p["code"] if p and p["state"] == "active" and p["accessible"] else None
    return sorted(out, key=lambda x: (x["sequence"], x["name"]))


def _get(code: str) -> dict:
    a = APP_BY_CODE.get(code)
    if not a:
        raise NotFound("Aplicación no encontrada")
    if a["status"] != "available":
        raise BusinessError(f"«{a['name']}» está en desarrollo y todavía no se puede instalar", "app_not_available")
    return a


def install(db: Session, cid: int, code: str, user_id=None) -> list[str]:
    """Instala/activa la app y sus dependencias. Devuelve las apps que quedaron activas en esta operación."""
    a = _get(code)
    rows, changed = _rows(db, cid), []

    def _act(c):
        for d in APP_BY_CODE[c]["depends"]:
            _get(d)
            _act(d)
        r = rows.get(c)
        if APP_BY_CODE[c]["core"]:
            return
        if not r:
            r = CompanyApp(company_id=cid, app_code=c, state="active", settings={}, installed_by=user_id)
            db.add(r)
            rows[c] = r
            changed.append(c)
        elif r.state != "active":
            r.state = "active"
            changed.append(c)

    _act(a["code"])
    db.flush()
    return changed


def deactivate(db: Session, cid: int, code: str):
    a = _get(code)
    if a["core"]:
        raise BusinessError(f"«{a['name']}» es parte del núcleo del sistema y no se puede desactivar", "app_core")
    blocking = [b["name"] for b in APPS if code in b["depends"] and b["status"] == "available" and is_active(db, cid, b["code"])]
    if blocking:
        raise BusinessError(f"Primero desactive las aplicaciones que dependen de «{a['name']}»: {', '.join(blocking)}", "app_dependency")
    r = _rows(db, cid).get(code)
    if not r or r.state != "active":
        raise BusinessError("La aplicación no está activa")
    r.state = "inactive"  # los datos se conservan; solo se oculta y se bloquea su API
    db.flush()


def configure(db: Session, cid: int, code: str, label: str | None, sequence: int | None):
    _get(code)
    r = _rows(db, cid).get(code)
    if not r:
        if APP_BY_CODE[code]["core"]:
            r = CompanyApp(company_id=cid, app_code=code, state="active", settings={})
            db.add(r)
        else:
            raise BusinessError("Instale la aplicación antes de configurarla")
    s = dict(r.settings or {})
    if label is not None:
        label = label.strip()
        if len(label) > 40:
            raise BusinessError("El nombre visible admite máximo 40 caracteres")
        if label:
            s["label"] = label
        else:
            s.pop("label", None)
    if sequence is not None:
        s["sequence"] = int(sequence)
    r.settings = s
    db.flush()
    return r
