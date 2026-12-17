# Análisis del catálogo de cuentas «GRUPO CASA»

Archivo analizado: `CATALOGO DE CUENTAS GRUPO CASA DEFINIDO (1).xlsx`. Este informe lo genera el mismo analizador que usa el sistema al importar (`backend/app/services/catalog.py`), así que lo que dice aquí es exactamente lo que se cargó.

## Resumen

- Cuentas resultantes: **249** (204 de detalle y 45 de grupo).
- Por nivel: nivel 1: 7, nivel 2: 12, nivel 3: 26, nivel 4: 204.
- Grupos a los que se asignó código (en el Excel tenían solo nombre, o no existían): 112 Cuentas y Documentos Por Cobrar, 113 Activos Biológicos No Consumibles, 114 Impuestos Acreditables, 115 Otros Activos Corrientes, 121 Propiedad Planta y Equipo, 122 Cuentas y Documento Largo Plazo, 19 Depreciación y Amortización Acumulada, 191 Depreciacion y Amortizaciones, 21 Pasivo Circulante, 211 Cuentas por Pagar, 212 Tarjetas por Pagar, 213 Prestamos por Pagar, 214 Otras cuentas por pagar, 215 Impuestos por Pagar, 216 Carga Patronal, 31 Capital Contable, 311 Capital, 41 Ingresos por Ventas, 411 Ventas, 51 Costo de Ventas, 511 Costo de Venta de Bienes y Servicios, 611 Gastos Admon- Salarios, 612 Gastos Admon- Operativos, 613 Gastos Admon- Dep y Amortizaciones, 621 Gastos Ope- Salarios, 622 Gastos Operaciones, 623 Gastos Ope- Dep y Amortizaciones, 63 Gastos de Ventas, 641 Otros Gastos Financieros y Diversos, 71 Otros Ingresos, 711 Otros Ingresos.
- Por instrucción del usuario (16/12/2026) se **eliminó la cuenta "Provisión para cuentas incobrables"** (fila 23 del Excel, que además repetía el código 11206000). Ninguna otra cuenta se descartó. Las correcciones se listan abajo para que el contador las confirme.

## Correcciones aplicadas y advertencias

| Fila Excel | Código | Severidad | Detalle |
|---|---|---|---|
| 13 | 11104008 | corregido | 'Banpro Cta U$' sin moneda; por su nombre se asigna USD |
| 15 | 11104010 | corregido | 'Lafise Cta U$' sin moneda; por su nombre se asigna USD |
| 26 | 1130500 | corregido | Código de 7 dígitos '1130500' normalizado a 8 dígitos '11305000' (Estimación por obsolecencia de inventario) |
| 34 | 12 | info | Encabezado sin código 'Activo no Circulante' asignado al código 12 |
| 55 | 2 | info | Encabezado sin código 'Pasivos' asignado al código 2 |
| 57 | 21102000 | corregido | Moneda 'Crear moneda Dólar' interpretada como USD |
| 78 | 3 | info | Encabezado sin código 'Capital' asignado al código 3 |
| 85 | 4 | info | Encabezado sin código 'Ventas' asignado al código 4 |
| 90 | 5 | info | Encabezado sin código 'Costo de Ventas' asignado al código 5 |
| 91 | 51101000 | advertencia | El grupo '510101 Costo de Venta de Bienes' no coincide con el prefijo del código (511); se usa el prefijo |
| 92 | 51102000 | advertencia | El grupo '510101 Costo de Venta de Bienes' no coincide con el prefijo del código (511); se usa el prefijo |
| 94 | 6 | info | Encabezado sin código 'Gastos' asignado al código 6 |
| 95 | 61 | info | Encabezado sin código 'Gastos de Administracion' asignado al código 61 |
| 102 | 61107000 | corregido | Cuenta sin grupo: se ubica por su código en el subgrupo 611 |
| 105 | 61110000 | corregido | Cuenta sin grupo: se ubica por su código en el subgrupo 611 |
| 138 | 62 | info | Encabezado sin código 'Gastos de Operaciones' asignado al código 62 |
| 215 | 64 | info | Encabezado sin código 'Otros Gastos' asignado al código 64 |
| 216 | 64101000 | advertencia | El grupo '610101 Gastos Financieros por Obligaciones con Instituciones Financieras' no coincide con el prefijo del código (641); se usa el prefijo |
| 217 | 64102000 | advertencia | El grupo '610401 Otros Gastos Financieros' no coincide con el prefijo del código (641); se usa el prefijo |
| 218 | 64103000 | advertencia | El grupo '620101 Gastos Operativos Diversos' no coincide con el prefijo del código (641); se usa el prefijo |
| 219 | 64104000 | advertencia | El grupo '620101 Gastos Operativos Diversos' no coincide con el prefijo del código (641); se usa el prefijo |
| 220 | 64105000 | advertencia | El grupo '620101 Gastos Operativos Diversos' no coincide con el prefijo del código (641); se usa el prefijo |
| 221 | 64106000 | advertencia | El grupo '620101 Gastos Operativos Diversos' no coincide con el prefijo del código (641); se usa el prefijo |
| 222 | 64107000 | advertencia | El grupo '620101 Gastos Operativos Diversos' no coincide con el prefijo del código (641); se usa el prefijo |
| 224 | 7 | info | Encabezado sin código 'Otros Ingresos' asignado al código 7 |
|  | 112 | info | Se creó la cuenta de agrupación 112 'Cuentas y Documentos Por Cobrar' |
|  | 113 | info | Se creó la cuenta de agrupación 113 'Activos Biológicos No Consumibles' |
|  | 114 | info | Se creó la cuenta de agrupación 114 'Impuestos Acreditables' |
|  | 115 | info | Se creó la cuenta de agrupación 115 'Otros Activos Corrientes' |
|  | 121 | info | Se creó la cuenta de agrupación 121 'Propiedad Planta y Equipo' |
|  | 122 | info | Se creó la cuenta de agrupación 122 'Cuentas y Documento Largo Plazo' |
|  | 191 | info | Se creó la cuenta de agrupación 191 'Depreciacion y Amortizaciones' |
|  | 19 | corregido | Se creó la cuenta de agrupación 19 'Depreciación y Amortización Acumulada' |
|  | 211 | info | Se creó la cuenta de agrupación 211 'Cuentas por Pagar' |
|  | 21 | corregido | Se creó la cuenta de agrupación 21 'Pasivo Circulante' |
|  | 212 | info | Se creó la cuenta de agrupación 212 'Tarjetas por Pagar' |
|  | 213 | info | Se creó la cuenta de agrupación 213 'Prestamos por Pagar' |
|  | 214 | info | Se creó la cuenta de agrupación 214 'Otras cuentas por pagar' |
|  | 215 | info | Se creó la cuenta de agrupación 215 'Impuestos por Pagar' |
|  | 216 | info | Se creó la cuenta de agrupación 216 'Carga Patronal' |
|  | 311 | info | Se creó la cuenta de agrupación 311 'Capital' |
|  | 31 | corregido | Se creó la cuenta de agrupación 31 'Capital Contable' |
|  | 411 | info | Se creó la cuenta de agrupación 411 'Ventas' |
|  | 41 | corregido | Se creó la cuenta de agrupación 41 'Ingresos por Ventas' |
|  | 511 | corregido | Se creó la cuenta de agrupación 511 'Costo de Venta de Bienes y Servicios' |
|  | 51 | corregido | Se creó la cuenta de agrupación 51 'Costo de Ventas' |
|  | 611 | info | Se creó la cuenta de agrupación 611 'Gastos Admon- Salarios' |
|  | 612 | info | Se creó la cuenta de agrupación 612 'Gastos Admon- Operativos' |
|  | 613 | info | Se creó la cuenta de agrupación 613 'Gastos Admon- Dep y Amortizaciones' |
|  | 621 | info | Se creó la cuenta de agrupación 621 'Gastos Ope- Salarios' |
|  | 622 | info | Se creó la cuenta de agrupación 622 'Gastos Operaciones' |
|  | 623 | info | Se creó la cuenta de agrupación 623 'Gastos Ope- Dep y Amortizaciones' |
|  | 63 | corregido | Se creó la cuenta de agrupación 63 'Gastos de Ventas' |
|  | 641 | corregido | Se creó la cuenta de agrupación 641 'Otros Gastos Financieros y Diversos' |
|  | 711 | info | Se creó la cuenta de agrupación 711 'Otros Ingresos' |
|  | 71 | corregido | Se creó la cuenta de agrupación 71 'Otros Ingresos' |
|  | 113 | advertencia | El subgrupo 113 se llama 'Activos Biológicos No Consumibles' pero contiene inventarios; se respeta el nombre original |
|  | 19107000 | advertencia | 'Amortización de Cuentas Incobrables' está dentro de depreciación acumulada (191); se respeta la ubicación, revisar con el contador |
|  | 62307000 | advertencia | 'Seguros contra Asalto y Robo' está dentro de Depreciaciones (623); se clasifica como gasto operativo |
| varias | 24 cuentas | corregido | Sin columna 'Tipo': el tipo contable se infirió por el código (lista completa en el sistema al previsualizar la importación) |

## Puntos que debe decidir el contador

1. **11206000 duplicado (resuelto)**: el código aparecía dos veces. Se eliminó la fila "Provisión para cuentas incobrables"; 11206000 queda como Anticipo a Proveedores. Si más adelante necesita estimar incobrables, cree la cuenta desde Catálogo de cuentas.
2. **Grupo 113 "Activos Biológicos No Consumibles"** contiene el inventario de mercadería. Se respetó el nombre original, pero se recomienda renombrarlo a "Inventarios".
3. **62307000 Seguros** está bajo el grupo de depreciaciones. Se respetó la ubicación.
4. **19107000 Amortización de cuentas incobrables** está dentro de depreciación acumulada; se respetó la ubicación.
5. **Cuentas sugeridas que no existen** en el catálogo (no se crearon para no alterar su estructura): IR anual por pagar y anticipos IR (pago mínimo), superávit por revaluación, retenciones municipales a favor.
6. **Monedas**: se marcaron en US$ las cuentas cuyo nombre indica U$ (Banpro/Lafise U$) y la cuenta con la nota "Crear moneda Dólar". Esas cuentas solo aceptan movimientos en dólares.

## Distribución por tipo contable

| Tipo | Cuentas de detalle |
|---|---|
| Gastos | 96 |
| Pasivos corrientes | 19 |
| Depreciación | 18 |
| Banco y efectivo | 11 |
| Activos corrientes | 9 |
| Activos fijos | 9 |
| Depreciación/amortización acumulada | 8 |
| Otros gastos | 7 |
| Otro ingreso | 6 |
| Por cobrar | 4 |
| Activos no circulantes | 3 |
| Capital | 3 |
| Inventarios | 2 |
| Por pagar | 2 |
| Ingreso | 2 |
| Costo de ingresos | 2 |
| Tarjeta de crédito | 1 |
| Ganancias del año corriente | 1 |
| Descuentos/devoluciones sobre ventas | 1 |
