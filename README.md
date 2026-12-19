# SyStra ERP — SyStra Solutions

ERP modular para empresas de Nicaragua. La pantalla de inicio es un **portal de aplicaciones** (29 módulos, 11 construidos) y esta primera etapa entrega el **módulo contable completo** (catálogo, asientos, facturación, cobros y pagos, bancos y conciliación, activos fijos, presupuestos, centros de costo, impuestos, cierres y reportes financieros), multiempresa, multisucursal y multimoneda (C$ / US$).

- Backend: Python 3.11+ · FastAPI · SQLAlchemy 2 · PostgreSQL (producción) o SQLite (pruebas locales)
- Frontend: React 18 · TypeScript · Vite · Tailwind CSS · Recharts
- Documentación técnica: [`docs/DOCUMENTACION_TECNICA.md`](docs/DOCUMENTACION_TECNICA.md)
- Análisis del catálogo de cuentas recibido: [`docs/ANALISIS_CATALOGO.md`](docs/ANALISIS_CATALOGO.md)

## 0. Probar la demo con doble clic

El paquete de demostración ya trae las pantallas compiladas; solo necesita **Python 3.11 o superior** ([descargar](https://www.python.org/downloads/); en Windows marque *Add python.exe to PATH*).

- **Windows**: doble clic en `iniciar-systra.bat`.
- **Mac / Linux**: `./iniciar-systra.sh` en una terminal.

La primera vez instala dependencias (1 a 3 minutos) y crea la empresa demo. Luego abre http://localhost:8000. Entre con `admin@systra.local` / `Admin123*`. Para detenerlo, cierre la ventana.

### Compartir un enlace público temporal (para que otra persona lo pruebe)

- **Windows**: doble clic en `publicar-systra.bat`. La primera vez le pide contraseñas nuevas para el administrador y los usuarios demo (el sistema queda expuesto a internet), descarga el túnel gratuito de Cloudflare ([Quick Tunnels](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/)) y muestra una dirección `https://…trycloudflare.com` para compartir.
- **Mac / Linux**: instale `cloudflared` y ejecute `./publicar-systra.sh`.
- El enlace funciona mientras la ventana y la computadora estén encendidas, y cambia cada vez que se inicia. Es para pruebas; para uso real hay que alojarlo en un servidor (ver sección 2).

## 1. Instalación rápida (local, para evaluar)

Requisitos: Python 3.11 o superior, Node.js 18 o superior.

```bash
# Backend
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate     Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # opcional; sin .env usa SQLite local

# Frontend (compilar una vez)
cd ../frontend
npm install
npm run build

# Arrancar (sirve API y pantallas en el mismo puerto)
cd ../backend
python -m uvicorn app.main:app --port 8000
```

Abra **http://localhost:8000**. La primera vez el sistema crea la base de datos, los 9 roles, el usuario administrador y la empresa de demostración (tarda unos 10–20 segundos).

| Usuario | Contraseña | Rol |
|---|---|---|
| `admin@systra.local` | `Admin123*` | Superadministrador |
| `contador@demo.systra.local` | `Demo1234*` | Contador (empresa demo) |
| `gerente@`, `finanzas@`, `auxiliar@`, `contralor@`, `auditor@`, `cajero@`, `consulta@` + `demo.systra.local` | `Demo1234*` | Gerente general, Gerente financiero, Auxiliar contable, Contralor, Auditor, Cajero, Usuario de consulta |

**Cambie la contraseña del administrador al primer ingreso** (menú de usuario → Mi contraseña).

### Modo desarrollo (recarga en caliente)

```bash
cd backend && python -m uvicorn app.main:app --reload --port 8000
cd frontend && npm run dev     # http://localhost:5173 (redirige /api al puerto 8000)
```

## 2. Producción con PostgreSQL

```bash
# Linux con Docker
export SYSTRA_SECRET_KEY=$(python -c "import secrets;print(secrets.token_urlsafe(48))")
export POSTGRES_PASSWORD='una-clave-fuerte'
docker compose up -d --build
```

Sin Docker: cree una base PostgreSQL y defina en `backend/.env`:

```
SYSTRA_DATABASE_URL=postgresql+psycopg://usuario:clave@servidor:5432/systra
SYSTRA_SECRET_KEY=<clave aleatoria larga>
SYSTRA_LOAD_DEMO_ON_INIT=false        # si no quiere la empresa demo
```

El sistema **se niega a arrancar con PostgreSQL si no se cambió `SYSTRA_SECRET_KEY`**. Ponga un proxy HTTPS (Nginx, Caddy o el balanceador de su nube) delante del puerto 8000. Respalde la base con `pg_dump` y la carpeta de adjuntos (`SYSTRA_STORAGE_DIR`).

### 2.1 Publicar en internet con Render (sin servidor propio)

El repositorio incluye `render.yaml` (Blueprint). En Render: **New → Blueprint**, elija el repositorio y complete las tres contraseñas que se piden
(`SYSTRA_ADMIN_PASSWORD`, `SYSTRA_ACCOUNTANT_PASSWORD`, `SYSTRA_DEMO_PASSWORD`). Render crea la base PostgreSQL y el servicio web;
la clave secreta se genera sola. Al primer arranque se crean:

| Usuario | Rol | Puede |
|---|---|---|
| `admin@systra.local` | Superadministrador | todo: usuarios, roles, aplicaciones, empresa, reabrir períodos |
| `contador@systra.local` | Contador | operación contable completa; no administra usuarios, aplicaciones ni configuración de la empresa, ni reabre períodos |
| `alias@demo.systra.local` | roles de ejemplo | gerente, finanzas, auxiliar, contralor, auditor, cajero, consulta |

Plan gratuito: el servicio se duerme tras 15 min sin uso (la primera visita tarda ~1 min) y la base gratuita vence a los 30 días
(luego plan pago desde ~US$6/mes). Los adjuntos se guardan también en la base, así que no se pierden cuando el servicio se reinicia.

### 2.2 Usuarios iniciales y variables

`SYSTRA_ADMIN_EMAIL/PASSWORD`, `SYSTRA_ACCOUNTANT_EMAIL/PASSWORD/NAME` (usuario contador que se crea si no existe) y `SYSTRA_DEMO_PASSWORD`.
Las URL `postgres://…` de los proveedores se aceptan tal cual. Al arrancar se aplican solas las migraciones de esquema (Alembic, carpeta `backend/migrations`).

Correo de invitaciones y recordatorios (opcional): `SYSTRA_SMTP_HOST`, `SYSTRA_SMTP_PORT`, `SYSTRA_SMTP_USER`, `SYSTRA_SMTP_PASSWORD`,
`SYSTRA_SMTP_FROM` y `SYSTRA_PUBLIC_URL`. Sin ellas los correos quedan en la bandeja de salida (Calendario) hasta que se configuren.

## 3. Pruebas automáticas

```bash
cd backend
python -m pytest -q                         # SQLite temporal
SYSTRA_SECRET_KEY=x SYSTRA_TEST_DATABASE_URL=postgresql+psycopg://u:p@localhost/systra_test python -m pytest -q
```

Más de 100 pruebas de integración (v0.7). Incluyen, entre otras: autenticación y bloqueo, aislamiento entre empresas, permisos por rol, importación del catálogo, partida doble, períodos cerrados, facturas con retenciones, diferencial cambiario, depreciación, cierre de ejercicio, conciliación, bitácora, adjuntos, datos demo, y portal (activar/desactivar aplicaciones, bloqueo de API, permisos por rol, mensajería, notificaciones y actividades) tableros personalizables, IR (anticipos y liquidación anual) y restricción por sucursal; RR. HH. y nómina, operaciones, calendario con series y correo, feriados, planilla quincenal, INSS/VET,
verificación en dos pasos, migraciones y una prueba de humo de toda la API. Pasan en SQLite y en PostgreSQL 16.

## 4. Datos de demostración

La empresa **"Distribuidora Ejemplo, S.A. (DEMO)"** es ficticia. Tiene 2025 cerrado y 2026 en curso: ~1,070 asientos, ~420 facturas, ~400 cobros y pagos, nómina con 9 empleados (planillas mensuales, aguinaldo 2025 y una liquidación por renuncia), asistencias y vacaciones, activos depreciándose, préstamo, presupuesto 2026 y un estado de cuenta BAC por conciliar. Todos los registros llevan la marca `is_demo` y el texto "(DEMO)".

En **Ajustes → Datos de demostración** puede eliminarlos (no toca catálogo, impuestos, usuarios reales ni configuración) o volver a cargarlos.

## 5. Estructura

```
backend/
  app/core       configuración, BD, seguridad, permisos, bitácora
  app/core/apps.py  registro de aplicaciones del portal
  app/models     33 tablas (empresa, contabilidad, terceros, facturación, bancos, activos)
  app/services   motor contable, facturación, bancos, activos, cierres, reportes, demo
  app/api        endpoints REST /api/v1 (documentación interactiva en /docs)
  app/data       catálogo GRUPO CASA original
  tests/         pruebas de integración
frontend/src     pantallas React (pages/), componentes y cliente API (lib/)
docs/            documentación técnica y análisis del catálogo
```
