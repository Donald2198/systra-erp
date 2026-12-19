"""SyStra ERP — punto de entrada de la API (FastAPI)."""
import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from fastapi import Depends

from .api import calendar as calendar_api
from .api import hr as hr_api
from .api import accounting, admin, apps as apps_api, assets, attachments, auth, banking, budgets, collab, dashboards, demo, invoices, partners, reports
from .api import dgi, documents, finance, vault
from .core.deps import require_app
from .core import audit
from .core.config import get_settings
from .core.db import Base, SessionLocal, engine
from .core.errors import BusinessError

log = logging.getLogger("systra")
settings = get_settings()
audit.install(SessionLocal)

from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(_app):
    if settings.secret_key.startswith("CAMBIAR") and not settings.database_url.startswith("sqlite"):
        raise RuntimeError("Defina SYSTRA_SECRET_KEY antes de usar SyStra con PostgreSQL/producción")
    if settings.secret_key.startswith("CAMBIAR"):
        log.warning("SYSTRA_SECRET_KEY usa el valor por defecto: válido solo para desarrollo")
    if settings.auto_init:
        init_db()
    task = None
    if settings.scheduler_enabled:
        import asyncio

        from .services.scheduler import run_forever
        task = asyncio.create_task(run_forever())
    yield
    if task:
        task.cancel()


app = FastAPI(lifespan=lifespan, title="SyStra ERP API", version=settings.version,
              description="API del ERP SyStra Solutions. Autenticación Bearer (JWT) y encabezado X-Company-Id para el contexto de empresa.")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(BusinessError)
async def business_error(_: Request, exc: BusinessError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.message, "code": exc.code})


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    msgs = []
    for e in exc.errors():
        loc = ".".join(str(x) for x in e["loc"] if x not in ("body", "query"))
        msgs.append(f"{loc}: {e['msg']}")
    return JSONResponse(status_code=422, content={"detail": "Datos inválidos — " + "; ".join(msgs), "code": "validation_error"})


API = "/api/v1"
# Cada router de una aplicación desactivable queda bloqueado si la app no está activa en la empresa
GATED = {partners: "contactos", invoices: "facturacion", banking: "tesoreria", assets: "activos", budgets: "presupuestos",
         dashboards: "tableros", finance: "finanzas", vault: "caja_resguardo", documents: "documentos"}
for r in (auth, admin, accounting, partners, invoices, banking, assets, budgets, reports, attachments, demo, apps_api, collab, dashboards,
          finance, vault, documents, dgi):
    deps = [Depends(require_app(GATED[r]))] if r in GATED else []
    app.include_router(r.router, prefix=API, dependencies=deps)
app.include_router(calendar_api.router, prefix=API)
app.include_router(calendar_api.public_router, prefix=API)
for _router, _code in ((hr_api.employees_router, "empleados"), (hr_api.payroll_router, "nomina"),
                       (hr_api.attendance_router, "asistencias"), (hr_api.leaves_router, "vacaciones")):
    app.include_router(_router, prefix=API, dependencies=[Depends(require_app(_code))])

# Operaciones (inventarios, compras, ventas, CRM, POS, lotes, código de barras, logística, producción):
# cada router queda bloqueado si su aplicación no está activa en la empresa
from .api import crm as crm_api, inventory as inventory_api, operations_extra as ops_api, pos as pos_api  # noqa: E402
from .api import purchase_control as purchase_control_api, purchases as purchases_api, sales as sales_api  # noqa: E402
from .api import returns as returns_api, treasury as treasury_api  # noqa: E402

# v0.7: devoluciones (dependen de Facturación) y Tesorería (transferencias, tablero, recibos, reportes)
app.include_router(returns_api.router, prefix=API, dependencies=[Depends(require_app("facturacion"))])
app.include_router(treasury_api.router, prefix=API, dependencies=[Depends(require_app("tesoreria"))])

for _router, _app in ((inventory_api.router, "inventarios"), (sales_api.router, "ventas"), (crm_api.router, "crm"),
                      (pos_api.router, "pos"), (purchases_api.router, "compras"), (purchase_control_api.router, "control_compras"),
                      (ops_api.lots_router, "lotes"), (ops_api.barcode_router, "codigo_barras"),
                      (ops_api.logistics_router, "logistica"), (ops_api.production_router, "produccion")):
    app.include_router(_router, prefix=API, dependencies=[Depends(require_app(_app))])


@app.get(f"{API}/health", tags=["Sistema"])
def health():
    return {"status": "ok", "version": settings.version}


def _add_missing_columns(baseline: dict[str, set[str]]):
    """Bases anteriores a Alembic: agrega columnas (anulables) del esquema base que falten en tablas existentes."""
    from sqlalchemy import inspect as sa_inspect, text

    insp = sa_inspect(engine)
    existing_tables = set(insp.get_table_names())
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing_tables or table.name not in baseline:
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name not in have and col.nullable and col.name in baseline[table.name]:
                    ddl = col.type.compile(dialect=engine.dialect)
                    conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN "{col.name}" {ddl}'))
                    log.info("Columna agregada: %s.%s", table.name, col.name)


def init_db():
    """Crea el esquema y, si la base está vacía, el superadministrador, la empresa demo y una empresa base."""
    from .models import Company, Role, User, UserCompany
    from .core.security import hash_password
    from .services import demo as demo_svc
    from .services import setup

    from .core import migrate

    def _legacy_sync(baseline):
        # tablas del esquema base que falten (instalaciones v0.4 o anteriores); lo posterior lo crean las migraciones
        from sqlalchemy import inspect as sa_inspect

        have = set(sa_inspect(engine).get_table_names())
        missing = [t for name, t in Base.metadata.tables.items() if name in baseline and name not in have]
        if missing:
            Base.metadata.create_all(engine, tables=missing)
        _add_missing_columns(baseline)

    rev = migrate.upgrade(_legacy_sync)
    log.info("Esquema de base de datos en la revisión %s", rev)
    with SessionLocal() as db:
        setup.ensure_currencies(db)
        setup.ensure_roles(db)
        from .services.apps import ensure_company_apps
        for c in db.scalars(select(Company)):
            ensure_company_apps(db, c)
        from .services.payroll import backfill_employees
        backfill_employees(db)
        # v0.7: clasificar las cajas existentes (general / chica / punto de venta) una sola vez
        from .models import BankAccount
        for b in db.scalars(select(BankAccount).where(BankAccount.kind == "cash", BankAccount.cash_type.is_(None))):
            n = (b.name or "").lower()
            b.cash_type = "petty" if "chica" in n else "pos" if ("pos" in n.split() or "punto de venta" in n) else "general"
        db.flush()
        from .services import demo_v05
        for c in db.scalars(select(Company).where(Company.is_demo.is_(True))):
            try:
                with db.begin_nested():
                    if demo_v05.backfill(db, c):
                        log.info("Datos demo de Finanzas, Caja de resguardo y Documentos agregados a %s", c.name)
            except Exception:  # nunca impedir el arranque por datos de demostración
                log.exception("No se pudieron agregar los datos demo v0.5 a %s", c.name)
        if not db.scalar(select(User).where(User.is_superadmin.is_(True))):
            admin = User(email=settings.admin_email, full_name="Superadministrador", is_superadmin=True,
                         password_hash=hash_password(settings.admin_password))
            db.add(admin)
            db.flush()
            if settings.load_demo_on_init:
                log.info("Generando empresa de demostración…")
                company = demo_svc.create_demo_company(db)
                db.add(UserCompany(user_id=admin.id, company_id=company.id,
                                   role_id=db.scalar(select(Role.id).where(Role.code == "superadmin"))))
                db.flush()
                demo_svc.demo_inbox(db, company, admin)
        if settings.accountant_email and not db.scalar(select(User).where(User.email == settings.accountant_email.lower())):
            acct = User(email=settings.accountant_email.lower(), full_name=settings.accountant_name,
                        password_hash=hash_password(settings.accountant_password))
            db.add(acct)
            db.flush()
            role_id = db.scalar(select(Role.id).where(Role.code == "contador"))
            for c in db.scalars(select(Company)):
                db.add(UserCompany(user_id=acct.id, company_id=c.id, role_id=role_id))
            log.info("Usuario contador creado: %s", acct.email)
        from .services.calendar import ensure_demo_calendar
        ensure_demo_calendar(db)
        from .services import ops_demo
        ops_demo.on_startup(db)  # permisos de operaciones en roles existentes y demo de operaciones
        db.commit()


# Frontend compilado (SPA) servido por el mismo proceso en producción
dist: Path = settings.frontend_dist
if dist.exists():
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": "Ruta de API no encontrada", "code": "not_found"}, status_code=404)
        root = dist.resolve()
        f = (dist / path).resolve()
        if path and f.is_file() and root in f.parents:
            return FileResponse(f)
        return FileResponse(dist / "index.html")
