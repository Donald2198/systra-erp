# SyStra ERP — Documentación técnica (versión 0.1, módulo contable)

## 1. Arquitectura

```
Navegador (React SPA)  ──HTTPS──►  FastAPI (/api/v1, JWT + X-Company-Id)
                                     │  servicios de dominio (motor contable, facturación, bancos, cierres, reportes)
                                     │  SQLAlchemy 2 (ORM, transacciones)
                                     ▼
                                PostgreSQL  (+ carpeta de adjuntos)
```

- **Un solo proceso** sirve la API y las pantallas compiladas, lo que simplifica el despliegue (una imagen Docker). Se puede separar el frontend a un CDN sin cambios.
- **Capas**: `api/` (validación de entrada y permisos) → `services/` (reglas de negocio, sin dependencia de HTTP) → `models/` (tablas). Los futuros módulos (inventario, POS, nómina, CRM, RR. HH.) se agregan como paquetes nuevos en las tres capas y generan asientos llamando a `services/ledger.py`, igual que hoy lo hacen facturación, bancos y activos.
- **Multiempresa**: cada tabla de negocio hereda `CompanyScoped` (`company_id` obligatorio). El encabezado `X-Company-Id` se valida contra las empresas asignadas al usuario y todas las consultas filtran por esa empresa. Hay una prueba automática de aislamiento.
- **Multisucursal**: sucursales por empresa; facturas, asientos y reportes admiten filtro por sucursal.
- **Multimoneda**: moneda funcional C$ (NIO); documentos en US$ guardan monto en moneda original y equivalente en córdobas al tipo de cambio del día.

### Justificación de la tecnología

| Elección | Motivo |
|---|---|
| Python + FastAPI | Productivo para lógica de negocio, `Decimal` nativo para dinero, validación automática con Pydantic, documentación OpenAPI en `/docs`. |
| SQLAlchemy 2 | ORM maduro, transacciones explícitas, mismo código en PostgreSQL y SQLite. |
| PostgreSQL | Integridad referencial, restricciones `CHECK`, tipos `NUMERIC` exactos, respaldo estándar y disponible como servicio administrado en cualquier nube. |
| React + TypeScript + Vite | Ecosistema amplio, tipos estáticos que evitan errores en formularios contables, compilación rápida. |
| Tailwind CSS | Identidad visual propia y modo claro/oscuro sin dependencias de terceros. |
| TanStack Query | Caché y actualización automática de datos tras cada operación. |

## 2. Modelo de datos (33 tablas)

- **Núcleo**: `currencies`, `companies` (configuración por empresa en JSON: cuentas por defecto, tasas, mínimos), `branches`, `exchange_rates`, `roles`, `users`, `user_companies` (rol por empresa), `audit_logs`, `attachments`.
- **Contabilidad**: `accounts` (jerárquico, tipo, naturaleza, moneda restringida, cuenta de grupo/detalle), `cost_centers`, `journals` (diarios con numeración propia), `fiscal_years`, `periods`, `journal_entries`, `journal_lines` (CHECK: débito ≥ 0, crédito ≥ 0, no ambos), `taxes`, `budgets`, `budget_lines`.
- **Terceros**: `partners` (cliente, proveedor y/o empleado; RUC, crédito, agente retenedor).
- **Facturación**: `invoices`, `invoice_lines`, `payments`, `payment_allocations`.
- **Bancos**: `bank_accounts`, `bank_statements`, `bank_statement_lines`.
- **Activos**: `fixed_assets`, `depreciation_lines`.
- **Portal**: `company_apps`, `messages`, `notifications`, `dashboards`.

Todos los montos usan `NUMERIC(18,2)` y los tipos de cambio `NUMERIC(18,6)`. Toda tabla con datos de ejemplo tiene la columna `is_demo`.

## 2 bis. Portal de aplicaciones y arquitectura modular

La pantalla de inicio (`/`) es un **portal de aplicaciones**: cuadrícula de iconos sin menú lateral, con barra superior (logotipo, empresa y sucursal, buscador global `Ctrl K`, actividades pendientes, mensajes, notificaciones, configuración y perfil con cierre de sesión). Cada icono abre el entorno de trabajo de su aplicación, con sus propios menús y submenús en la barra superior y un botón (icono de cuadrícula) para volver al portal.

- **Registro de aplicaciones**: `backend/app/core/apps.py` define las 29 aplicaciones (código, categoría, dependencias, permisos que dan acceso y estado). 11 están construidas (`available`) y 18 están planificadas (`coming`): se muestran como "Próximos módulos", no se pueden instalar y no tienen pantallas.
- **Estado por empresa**: tabla `company_apps` (activa / desactivada, nombre visible y orden personalizados). Sin fila = no instalada. Al crear una empresa se instalan las aplicaciones disponibles.
- **Reglas**: Contabilidad, Aplicaciones y Ajustes son núcleo y no se desactivan. Activar una app activa sus dependencias (Tesorería → Facturación → Contactos). No se puede desactivar una app de la que dependa otra activa. Desactivar conserva los datos.
- **Bloqueo real**: la API de una app desactivada responde 403 `app_inactive` (dependencia `require_app` en los routers de Contactos, Facturación, Tesorería, Activos, Presupuestos, Tableros y Auditoría). El portal muestra solo las apps activas a las que el rol del usuario tiene acceso; una URL directa a una pantalla no autorizada muestra "no disponible".
- **Aplicaciones del portal**: Contabilidad, Facturación, Tesorería, Contactos, Activos fijos, Presupuestos, Tableros e indicadores, Conversaciones (mensajería interna), Auditoría, Aplicaciones (administrador de módulos) y Ajustes.
- **Barra superior**: *Actividades* son tareas calculadas según los permisos del usuario (asientos en borrador, facturas vencidas, conciliación, períodos abiertos, depreciación, impuestos sin verificar, mensajes sin leer). *Notificaciones* son avisos dirigidos al usuario por eventos (le contabilizaron un asiento, cierre o reapertura de períodos, cierre de ejercicio, cambios de aplicaciones). *Sucursal de trabajo* se propone en nuevos asientos y facturas y filtra los reportes por defecto.
- **Tableros personalizables** (app Tableros e indicadores → Mis tableros): cada usuario crea tableros desde cero o desde una plantilla (Gerencial, Tesorería, Cobranza), con 20 widgets (13 indicadores y 7 gráficos o listas) calculados en vivo desde la contabilidad a la fecha elegida. Se pueden agregar, quitar, cambiar de tamaño, reordenar (arrastrando o con flechas), renombrar, compartir con la empresa, duplicar y eliminar. Solo el propietario edita; los demás pueden duplicar. Cada widget exige un permiso (`core/widgets.py`) y la API no envía los valores que el rol no puede ver. Tabla `dashboards`.
- **Agregar un módulo nuevo**: cambiar su `status` a `available` en `core/apps.py`, crear su router con `require_app("<código>")`, y en el frontend declarar sus menús en `src/lib/apps.tsx` y sus rutas en `App.tsx`.

## 3. Reglas contables implementadas

1. **Partida doble obligatoria**: un asiento no se contabiliza si débitos ≠ créditos, si tiene menos de dos líneas, si usa cuentas de grupo o inactivas, o si mueve una cuenta en US$ con otra moneda.
2. **Estados**: borrador → contabilizado (inmutable) → reversado mediante asiento espejo. Los borradores se pueden editar o anular; lo contabilizado nunca se modifica ni se borra.
3. **Numeración** por diario y año: `VEN/2026/00001`. Diarios: DIA, VEN, COM, CAJ, BAN, APE, CIE, DEP, DIF, NOM.
4. **Períodos**: no se registra en períodos o ejercicios cerrados. Cerrar un mes lo bloquea; reabrirlo requiere el permiso `periods.reopen` y queda en bitácora.
5. **Cierre de ejercicio**: genera el asiento de cierre que salda ingresos, costos y gastos contra el resultado del ejercicio, y traslada el resultado a 31103000 (Resultados acumulados) el 1 de enero. Se puede reabrir (anula los asientos de cierre).
6. **Asientos automáticos** desde facturas, cobros/pagos (con retenciones), conciliación bancaria (comisiones e intereses), depreciación mensual (idempotente), diferencial cambiario realizado al cobrar/pagar en US$, y revaluación de saldos en US$ a fin de mes.
7. **Reportes calculados en vivo** desde las líneas contabilizadas: no hay saldos guardados que puedan desincronizarse. El balance general incluye el resultado del período no cerrado y verifica Activo = Pasivo + Capital. El flujo de efectivo (método directo) clasifica por contrapartida y comprueba que la variación de caja cuadre.

## 4. Nicaragua: impuestos y tasas (configurables)

Todas las tasas se editan en **Impuestos y retenciones**; las cuentas contables de cada impuesto también. Valores precargados:

| Código | Concepto | Tasa | Cuenta |
|---|---|---|---|
| IVA-15 / IVA-15-C | IVA ventas / IVA acreditable compras | 15 % | 21501000 / 11401000 |
| IVA-0, EXENTO | Exportaciones (tasa 0) y exento | 0 % | — |
| RET-IR-2 | Retención IR 2 % compras de bienes y servicios (efectuada) | 2 % | 21503000 |
| RET-IR-10 | Retención IR 10 % servicios profesionales | 10 % | 21505000 |
| RET-IR-2-V | Retención IR 2 % que nos efectúan los clientes (a favor) | 2 % | 11402000 |
| RET-IMI-1 / IMI-1 | Retención y pago de impuesto municipal sobre ingresos | 1 % | 21506000 |
| INSS-LAB / INSS-PAT | INSS laboral / patronal | 7 % / 21.5 % | 216xxxxx |
| INATEC | Aporte INATEC | 2 % | 216xxxxx |

- Monto mínimo para aplicar retenciones: C$ 1,000 (configurable por empresa).
- IR salarial en la demo: tabla progresiva anual de rentas del trabajo (0 % hasta C$ 100,000; 15 %, 20 %, 25 % y 30 % en los tramos siguientes).
- Tipo de cambio oficial: C$ 36.6243 por US$, fijo porque el BCN aplica deslizamiento 0 % para 2024–2027. Se pueden registrar tasas diarias en **Monedas y tipo de cambio**.

**Validación pendiente con un contador o asesor fiscal.** Estas tasas se tomaron de fuentes públicas consultadas en diciembre de 2026 (Deloitte *Nicaragua Highlights*, PwC *Worldwide Tax Summaries — Nicaragua*, notas de prensa sobre la política cambiaria del BCN) y aparecen marcadas como "sin verificar" en el sistema. Puntos a confirmar: INSS laboral (las fuentes indican 7 % a 7.5 % según el régimen), INSS patronal 22.5 % para empleadores con 50 o más trabajadores, y alícuotas municipales distintas a Managua.

## 5. Seguridad

- Contraseñas con bcrypt; política de complejidad (mínimo 8 caracteres, con al menos una mayúscula y un número).
- Tokens JWT de 8 horas; bloqueo de cuenta tras 5 intentos fallidos durante 15 minutos.
- **37 permisos** (incluye `apps.manage` para administrar aplicaciones) verificados en el servidor en cada endpoint (el menú solo oculta lo que el rol no puede usar; la protección real está en la API).
- **Bitácora automática**: cada alta, cambio y baja queda registrada con usuario, fecha, valores anteriores y nuevos; además se registran inicio de sesión, contabilizaciones, reversiones y cierres.
- Adjuntos: máximo 15 MB, lista blanca de extensiones, almacenados fuera de la carpeta web y servidos solo a usuarios autorizados de la misma empresa.
- Respaldo de empresa: exportación completa en JSON (permiso `settings.manage`).
- Arranque bloqueado en producción si no se configuró `SYSTRA_SECRET_KEY`.

### Matriz de roles

| Rol | Alcance |
|---|---|
| Superadministrador | Todo, incluidas empresas y usuarios |
| Gerente general | Consulta total; contabiliza asientos y facturas; cierra períodos; aprueba presupuestos |
| Gerente financiero | Todo excepto usuarios y datos demo |
| Contador | Operación contable completa; no reabre períodos ni cambia configuración |
| Auxiliar contable | Registra borradores (asientos, facturas, cobros); no contabiliza |
| Contralor | Consulta, revierte asientos, cierra períodos, bitácora |
| Auditor | Solo lectura, bitácora y exportaciones |
| Cajero | Cobros y pagos, consulta de facturas y bancos |
| Usuario de consulta | Panel, reportes y catálogo |

Los roles son editables en **Usuarios y roles**, y se pueden crear roles nuevos.

## 6. API

Documentación interactiva en `http://localhost:8000/docs`. Todas las rutas bajo `/api/v1` requieren `Authorization: Bearer <token>` y `X-Company-Id: <id>` (excepto login). Grupos: `auth`, `company/branches/users/roles/audit/backup`, `accounts`, `journals`, `cost-centers`, `entries`, `fiscal-years/periods`, `exchange-rates/fx-revaluation`, `taxes`, `partners`, `invoices`, `payments`, `bank/*`, `assets`, `budgets`, `reports/*`, `attachments`, `demo`. Los reportes y listados aceptan `?format=xlsx` para exportar a Excel. Errores de negocio responden `{"detail": "...", "code": "..."}`.

## 7. Importación y exportación Excel

- Catálogo de cuentas: importación con **vista previa** que lista cada corrección antes de aplicarla; exportación con la misma estructura del Excel original.
- Asientos (por lotes), clientes y proveedores, estados de cuenta bancarios.
- Todos los reportes financieros y listados se exportan a Excel.

## 8. Novedades v0.4 (módulo contable listo para pruebas)

- **IR anticipos y liquidación anual** (Contabilidad › Configuración › IR): anticipo mensual = tasa de pago mínimo (1 % por defecto) × ingresos brutos del mes
  (Débito 11403000 Anticipos de IR / Crédito 21508000 Anticipo de IR por pagar). Liquidación al 31/12: IR = mayor entre 30 % de la renta neta y la suma
  de anticipos; se acreditan anticipos y retenciones a favor (11402000) y el saldo va a 21507000 IR anual por pagar (gasto 64108000, tipo "Impuesto
  sobre la renta"). El Estado de resultados muestra "Resultado antes de IR", la sección IR y el resultado neto. Las cuatro cuentas se agregan solas si faltan.
- **Impresión de facturas** (`/facturas/:id/imprimir`): formato carta, "Imprimir / Guardar PDF". Es representación interna; no sustituye la factura autorizada DGI.
- **Restricción por sucursal**: un usuario con sucursal asignada solo ve asientos y facturas de su sucursal, sus reportes se limitan a ella y todo
  lo que registra queda en su sucursal (lo impone el servidor; en la barra superior la sucursal queda fija).
- **Usuario contador independiente** (`SYSTRA_ACCOUNTANT_*`) y el rol Contador ya no administra aplicaciones.
- Pantallas sin permiso muestran un aviso en lugar de una tabla vacía. Adjuntos guardados también en la base de datos. Migración ligera de columnas nuevas.
- `render.yaml` para publicar en Render; el Dockerfile usa el puerto `PORT` del proveedor.

## 9. Funciones pendientes (no incluidas en esta versión)

Estas funciones **no están construidas**; el sistema no las simula:

1. ~~Módulo de nómina~~: construido en v0.5 (ver sección «Recursos humanos y nómina»).
2. **Inventario perpetuo (kardex)**: el costo de ventas se registra con el sistema periódico (asiento mensual).
3. **Factura electrónica DGI** (emisión en línea con sello de la DGI): no existe. Sí existe la factura impresa en formato fiscal (numeración autorizada, serie, rango y n.º de autorización; ver sección 10).
4. **Envío automático a la VET**: el sistema genera el Excel de la declaración y de retenciones, pero la carga en la VET la hace el contador. Los códigos de renglón y las columnas C–G deben validarse con la plantilla vigente de la DGI.
5. **Restaurar sobre la misma empresa**: la restauración crea siempre una empresa nueva (no sobrescribe).
6. **Migraciones completas (Alembic)**: al iniciar se agregan columnas nuevas, pero cambios de tipo o renombres requieren migraciones.
7. Doble factor de autenticación, notificaciones por correo y flujo de aprobación de varios niveles.
8. Los 10 módulos marcados "Próximamente" en el portal (Ventas, Compras, Inventarios, Punto de venta, CRM, Código de barras, Lotes, Control de compras, Logística, Producción).
10. Documentos: sin vista previa integrada (se descarga), sin edición en línea ni firma electrónica certificada (Ley 729).
9. Conversaciones: mensajes uno a uno; aún sin grupos, adjuntos ni notificaciones en tiempo real (se actualiza cada 10 a 30 segundos).

## App Calendario (v0.5)

- Modelos: `calendar_events`, `calendar_attendees`, `google_accounts` (`backend/app/models/calendar.py`).
- API `/api/v1/calendar/*` (`backend/app/api/calendar.py`): eventos (crear, editar, cancelar, eliminar, responder),
  `/upcoming`, `/people`, `/events/{id}/ics`, `/events/{id}/meet`, conexión con Google (`/google/connect`, `/google/callback`, `/google/disconnect`).
- Vistas mes, semana, día y agenda; participantes internos (usuarios), contactos y correos externos; eventos públicos o privados.
- Recordatorios: se generan como notificaciones (campana) al consultar el sistema y como aviso emergente del navegador
  mientras SyStra está abierto. No requieren procesos en segundo plano.
- Google Meet, dos modos:
  1. Sin configuración: botón «Crear sala en Google Meet» (abre meet.google.com/new) y se pega el enlace; además
     «Agregar a Google Calendar» abre una plantilla prellenada.
  2. Automático: cada usuario conecta su cuenta de Google (OAuth, permiso `calendar.events`) y SyStra crea el evento en su
     Google Calendar con `conferenceData` (Meet); Google envía las invitaciones por correo. Requiere las variables
     `SYSTRA_GOOGLE_CLIENT_ID` y `SYSTRA_GOOGLE_CLIENT_SECRET` (cliente OAuth «Aplicación web» en Google Cloud con la API de
     Google Calendar habilitada y el URI de redirección `https://<dominio>/api/v1/calendar/google/callback`).
     Los tokens se guardan cifrados con una clave derivada de `SYSTRA_SECRET_KEY`.
- Datos demo: 10 eventos relativos a la fecha actual; se agregan solos a las empresas demo existentes y se eliminan con la purga.
- Pendiente: eventos recurrentes, recordatorios por correo propios (hoy los envía Google si la cuenta está conectada),
  sincronización inversa desde Google Calendar.


## Recursos humanos y nómina (v0.5)

Cuatro aplicaciones independientes (se activan/desactivan en Aplicaciones): **Empleados**, **Nómina**, **Asistencias** y
**Vacaciones y permisos**. Código: `models/hr.py`, `services/payroll.py`, `api/hr.py`, `frontend/src/pages/HR.tsx`. Pruebas: `tests/test_hr.py`.

- **Empleados**: expediente (cédula, No. INSS, cargo, departamento, sucursal, contrato, salario, banco). Cada empleado crea o
  actualiza su tercero contable (Contactos) para el auxiliar de *Salarios por pagar*. Importación y exportación Excel. Los
  **departamentos** definen el grupo de cuentas de gasto (611 administración, 621 operación, 631 ventas) y el centro de costo.
- **Nómina**: planilla mensual, décimo tercer mes y liquidación final. Estados borrador → contabilizada → pagada (o anulada con
  reversión). Las entradas variables (horas extra, comisiones, bonificaciones, adelantos) se editan en borrador; las horas extra
  vienen de Asistencias y los días sin goce o de subsidio de Vacaciones y permisos. Exporta la planilla a Excel e imprime colillas.
- **Cálculos** (tasas configurables en Nómina > Configuración y guardadas en cada planilla):
  INSS laboral 7 %, patronal 21.5 % (<50 trabajadores) o 22.5 % (≥50), sin techo (Decreto 06-2019); INATEC 2 % (Decreto 40-94);
  IR rentas del trabajo con la tarifa anual del art. 23 LCT y método de **promedio acumulado** para salarios variables
  (Reglamento art. 19); horas extra al doble (CT art. 62); vacaciones 2.5 días por mes (art. 76); aguinaldo 1/12 por mes, del
  1-dic al 30-nov, con el salario más alto de los últimos 6 meses (arts. 93–97), exento de INSS e IR hasta un mes; indemnización
  art. 45: 30 días por año los primeros 3 años y 20 días desde el cuarto, tope 150 días, exenta de IR hasta 5 meses y aplicada
  a renuncia, despido sin causa y mutuo acuerdo en contratos indeterminados.
- **Asiento automático** (diario NOM): gasto por concepto y centro de costo (salarios, horas extra, comisiones, INSS patronal,
  INATEC y provisiones de vacaciones, aguinaldo e indemnización) contra INSS por pagar (21601000), INATEC (21602000), IR retenido
  (21502000), adelantos a empleados (11203000), provisiones (21603000–21605000) y salarios por pagar (21606000) por empleado.
  Las prestaciones pagadas consumen primero la provisión y el exceso va al gasto. El pago se contabiliza contra la caja o banco.
- **Asistencias**: marcaciones manuales o importadas de Excel (Código, Fecha, Entrada, Salida); descuenta 1 h de almuerzo en
  jornadas de más de 5 h y cuenta horas extra en bloques de media hora. No se modifican días ya pagados.
- **Vacaciones y permisos**: solicitudes con aprobación, validación de saldo y de cruces de fechas; saldo inicial migrable.
- **Permisos nuevos**: `hr.read`, `hr.write`, `attendance.write`, `leaves.request`, `leaves.approve`, `payroll.read`,
  `payroll.write`, `payroll.post`. Se agregan una sola vez a los roles del sistema existentes al actualizar.
- **Actualización**: al arrancar, los terceros marcados como empleado se convierten en empleados de la app (una vez por empresa).
- **Pendiente**: planilla quincenal o catorcenal, reportes oficiales en formato SIE (INSS) y VET (DGI), feriados nacionales
  en el conteo de días, subsidios con pago parcial del empleador, préstamos con cuotas automáticas.

## 10. Finanzas, Caja de resguardo, Documentos y pendientes contables (v0.5)

**Finanzas** (`/finanzas/*`, API `/api/v1/finance`, permisos `finance.read` / `finance.write`):
- *Análisis financiero*: razón corriente, prueba ácida, razón de efectivo, capital de trabajo, endeudamiento, pasivo/patrimonio,
  márgenes bruto/operativo/neto, ROA, ROE, EBITDA, días de cobro/pago/inventario y rotación de activos, calculados del balance a la
  fecha y del estado de resultados de los últimos 12 meses.
- *Flujo de caja proyectado* semanal (4 a 52 semanas): saldo real de cuentas `asset_cash` + saldos de facturas abiertas por fecha de
  vencimiento (vencidas en la semana 1) ± partidas planificadas (`cash_plan_items`, únicas o mensuales). Alerta de déficit.
- *Créditos, préstamos e inversiones* (`fin_instruments`, `fin_movements`): cada desembolso, abono, pago de intereses, aporte, retiro o
  rendimiento genera y contabiliza su asiento contra una caja/banco de la misma moneda. Validaciones: cupo disponible de la línea,
  abonos/retiros no mayores al capital vigente. Cuentas por defecto: 21301000 Préstamos por pagar, 64101000 Intereses, 11507000
  Inversiones temporales (creada por SyStra), 71101000 Intereses devengados.

**Caja de resguardo** (`/boveda`, API `/api/v1/vaults`, permisos `vault.read/write/count/approve`):
- Cada bóveda tiene su cuenta de efectivo (subcuenta 111060NN creada automáticamente o una existente). Saldo = saldo contable.
- Ingresos/retiros contra caja o banco (asiento automático), fondos en custodia de terceros (pasivo 21406000 creado por SyStra),
  tope asegurado con alerta, n.º de bolsa/sello.
- Arqueo por denominaciones (billetes y monedas NIO/USD). **Control dual**: lo aprueba un usuario distinto de quien contó; al aprobar se
  contabiliza la diferencia (sobrante 71104000, faltante 64109000 creada por SyStra).

**Documentos** (`/documentos`, API `/api/v1/documents`, permisos `documents.read/write`): carpetas y subcarpetas, documentos con
etiquetas, historial de versiones (archivo guardado en BD con huella SHA-256), solicitud de firmas a usuarios de la empresa con
notificación, firma/rechazo que registra versión, huella, fecha e IP; un documento firmado no admite versiones ni se elimina (se archiva).
Vista unificada de los adjuntos contables.

**Pendientes contables cerrados**:
- *Restaurar respaldo* (`POST /api/v1/backup/restore`, solo superadministrador): restaura el JSON como empresa nueva, con ids nuevos y
  todas las referencias reasignadas. Los binarios (documentos, adjuntos) viajan en base64 desde esta versión.
- *Declaración mensual DGI* (`/dgi`, API `/api/v1/dgi/monthly` y `/monthly/export`): IVA débito/crédito por código, retenciones IR
  efectuadas en pagos del mes con detalle por proveedor, anticipo IR menos retenciones sufridas, retenciones municipales aparte, total a
  pagar. Excel con hojas *Resumen DMI*, *VET Retenciones* (sin encabezados ni totales: A RUC 14, B nombre limpio, C ingreso, D INSS,
  E fondo de pensiones, F base, G retenido, H alícuota, I renglón), *Detalle retenciones*, *Compras crédito IVA* y *Ventas débito IVA*.
  Referencia: preguntas frecuentes VET de la DGI (dgi.gob.ni/FAQ/declaraciones_y_archivos_previ.htm).
- *Factura en formato DGI* (`/dgi/configuracion`): n.º de autorización, serie, rango, imprenta/proveedor, régimen. Con rango configurado
  cada factura de venta validada recibe `fiscal_number` correlativo; al agotarse el rango se bloquea la validación. La impresión muestra
  contado/crédito, número fiscal, IVA desglosado y la autorización al pie (Disposición Técnica 09-2007).

Datos demo (`services/demo_v05.py`): línea de crédito BAC, préstamo en US$, certificado de depósito, partidas planificadas, dos bóvedas
con movimientos, custodia y arqueo aprobado con faltante, cuatro carpetas y cinco documentos PDF con firmas. Se eliminan con la demo.
