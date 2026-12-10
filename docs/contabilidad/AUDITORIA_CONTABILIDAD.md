# Auditoría del Módulo de Contabilidad — Pegasus Nexus

**Fecha:** 2026-12-03 · **Alcance:** backend (`backend/app`), frontend (`frontend/src`), integración con ventas, compras, caja, crédito, inventario, traslados, B2B y Momentos Taboada.
**Método:** revisión de código por 4 auditorías paralelas (flujos de negocio, seguridad/control interno, arquitectura, UI) + referencia de diseño de Odoo 19 (`account`, `account_accountant`, `account_reports`, `l10n_bo_reports`). Hallazgos críticos verificados manualmente.
**Este documento es la fuente de verdad para los subagentes que desarrollen el módulo.**

---

## 1. Dictamen

**Opinión: ADVERSA (no confiable para uso contable).**

El módulo tiene la forma correcta (plan de cuentas jerárquico, asientos con líneas debe/haber, `DecimalMoney`, aislamiento por tenant), pero hoy:

1. **Los estados financieros no salen de la contabilidad** y además probablemente devuelven ceros por filtros sobre campos inexistentes.
2. **El libro mayor está incompleto y es incorrecto**: solo 2 de ~30 eventos económicos generan asiento; las anulaciones no se revierten; las ventas a crédito se registran como efectivo.
3. **No hay controles internos mínimos**: inmutabilidad, periodos cerrados, numeración correlativa garantizada, segregación de funciones ni rastro de auditoría.

| Área | Nota (0-10) | Comentario |
|---|---|---|
| Modelo de datos | 4 | Base correcta; faltan diario, estado, sucursal, tercero, reversa |
| Integridad / partida doble | 2 | No valida debe = haber; errores tragados; saldo almacenado |
| Cobertura de eventos | 1 | Solo venta y recepción de compra |
| Reportes financieros | 1 | No leen el mayor; patrimonio por diferencia; filtros rotos |
| Seguridad multi-tenant | 8 | Todas las consultas filtran por tenant; sin IDOR |
| Control interno / auditoría | 2 | Sin roles contables, sin periodos, sin audit trail |
| Rendimiento | 3 | N+1, todo en memoria, índices incorrectos, hotspot de escritura |
| UI | 4 | 5 pestañas básicas; sin mayor, sin sumas y saldos, sin asiento manual |
| Tests | 0 | Ninguno |

**Fortalezas a conservar:** aislamiento por tenant, uso de `Decimal` interno, paso de `session` a operaciones, enums `TipoCuenta`/`NaturalezaCuenta`, concepto de asiento con líneas embebidas, auto-posting desde la operación (idea correcta, implementación no).

---

## 2. Hallazgos

### 2.1 Críticos (dan números falsos hoy)

| # | Hallazgo | Evidencia |
|---|---|---|
| C1 | Reportes filtran `is_active: True` en `Sale`, `Inventario`, `Deuda`, `CuentaPorPagar`, `CajaMovimiento`, que **no tienen ese campo** → resultados vacíos/cero | `contabilidad_reportes_service.py:24,49,76,84,88,94,133,147,156,166` |
| C2 | CxP filtrada por `"PAGADA"`; el enum es `PAGADO` | `contabilidad_reportes_service.py:94`, `cuenta_por_pagar.py:18` |
| C3 | Inventario valorizado con `{"_id": str}` vs `ObjectId` → siempre 0; además N+1 | `contabilidad_reportes_service.py:79` |
| C4 | Balance General calcula patrimonio como `activos − pasivos` → **cuadra por construcción** y nunca detecta errores | `contabilidad_reportes_service.py:101` |
| C5 | **Ventas a crédito se contabilizan como Caja**: `create_sale` elimina los pagos `CREDITO` antes de guardar y `post_sale` los busca en `sale.pagos` | `sales_service.py:303`, `contabilidad_auto_posting_service.py:153-160` |
| C6 | Anular una venta (y ERROR_COBRO, que crea una venta nueva) **no revierte ni genera asiento** | `sales_anulacion_service.py:36, 270-372` |
| C7 | Error en asiento se traga con `logger.warning` **dentro** de la transacción: o aborta la venta igual, o confirma saldos sin asiento | `sales_service.py:576-587`, `compra_service.py:325-336` |
| C8 | `post_caja_movimiento` nunca se llama → gastos de caja fuera del mayor | `contabilidad_auto_posting_service.py:243` |
| C9 | No se valida debe = haber; si falta la cuenta CxC el asiento sale descuadrado sin error | `contabilidad_auto_posting_service.py:174` |
| C10 | `GET /asientos` probablemente da 500: `float(Decimal128)` sobre documentos PyMongo crudos | `endpoints/contabilidad.py:115-136` |

### 2.2 Altos (integridad y control interno)

| # | Hallazgo |
|---|---|
| A1 | `saldo_actual` almacenado en la cuenta con read-modify-write `save()` → pérdida de actualizaciones, hotspot de `WriteConflict` en el POS, no permite saldo a fecha. Ningún reporte lo usa. |
| A2 | Numeración `max+1` sin índice único → números duplicados posibles. |
| A3 | Sin índice único `(tenant_id, codigo)` en cuentas ni `(tenant_id, referencia_tipo, referencia_id)` en asientos (sin idempotencia). |
| A4 | Auto-seed del plan dentro del posting, sin `session` → carreras, duplicados, y si alguien crea una cuenta antes, el seed nunca corre y el posting devuelve `None` en silencio. |
| A5 | Códigos de cuenta hardcodeados (`1.1.1`, `4.1`, …) en el posting. |
| A6 | Sin estados (borrador/publicado/revertido), sin reversa, sin periodos ni fecha de bloqueo, sin cierre de gestión. |
| A7 | Asientos sin `sucursal_id` ni tercero (cliente/proveedor) → no hay EERR por sucursal ni mayor por cliente desde la contabilidad. |
| A8 | Un solo rol (admin) lee, crea, edita y siembra; no hay rol Contador ni Auditor solo-lectura; módulo no condicionado por `modulos_activos`. |
| A9 | Sin rastro de auditoría: `user_id` se descarta; `creado_por` guarda el nombre (mutable). `AuditLog` existente tiene TTL 90 días (insuficiente para registros contables; en Bolivia se conservan ≥ 8 años). |

### 2.3 Brechas funcionales (eventos sin contabilizar)

Genera asiento hoy: **venta POS** (con bug C5) y **recepción de compra**.
No genera asiento:

- **Ventas/crédito:** anulación, ERROR_COBRO, abono de cliente (sin transacción), anulación de abono (**rota**: usa `SubtipoMovimiento.EGRESO_OTROS`, que no existe → `AttributeError`, `credito_service.py:333,355`), descuentos (venta asentada neta sin cuenta de descuentos).
- **Caja:** gasto e ingreso manual, diferencia de arqueo (`monto_diferencia` nunca se escribe), no existen depósitos a banco ni transferencias entre cajas.
- **Compras:** no existe pago/abono a proveedor (`CuentaPorPagar.pagos` nunca se usa), ni anulación/devolución de compra.
- **Inventario:** ajustes manuales y masivos, conteo físico (además **no ajusta stock**), cuadre de kárdex, mermas B2B, consumo de producción (sin costo), revalorización por cambio de costo.
- **Traslados/pedidos internos:** sin asiento ni CxC/CxP entre sucursales; la diferencia enviado/recibido no se registra.
- **Momentos Taboada:** canjes con copago en caja chica separada sin asiento; premios sin costo; sin pasivo por sellos (hoy calculado, no acumulado — aceptable).
- **Meal plans prepagados:** reconocidos como ingreso total al vender; deberían ser ingreso diferido (pasivo) y reconocerse al consumir.

### 2.4 Fiscal (Bolivia)

- **No existe facturación SIN/SIAT** (CUF, CUFD, dosificación), ni IVA 13 %, ni IT 3 %, ni IUE. Solo flags `es_factura`, `factura_emitida` y NIT del cliente.
- **Costo:** "último costo" global por producto (no por sucursal); los lotes guardan costo propio pero la venta asienta el del producto. Para NIIF/NC-Bolivia lo aceptable es **promedio ponderado** o FIFO; último costo no lo es.

### 2.5 Arquitectura y rendimiento

- Servicios consultan Beanie directo; no hay repositorios (viola `AGENTS.md`). Endpoint `/asientos` contiene la query.
- Reportes cargan todas las ventas/movimientos a memoria y suman en Python; dinero devuelto como `float`.
- Índices sueltos inútiles (`fecha`, `numero` sin tenant); falta `(tenant_id, fecha, numero)` y el índice para mayor por cuenta.
- Orden por `codigo` lexicográfico (`1.10` antes de `1.2`).
- Fechas de filtros en UTC; Bolivia es UTC−4 → ventas de 20:00-23:59 caen en el día siguiente (backend y frontend).

### 2.6 UI

Una página (`ContabilidadPage.tsx`) con 5 pestañas. Faltan: libro mayor, sumas y saldos, asiento manual, gestión del plan (las funciones API existen sin pantalla), drill-down a documento origen, exportación Excel/PDF real, cierre de periodo, vista por sucursal. `formatBs` duplicado y frágil con `null`; márgenes recalculados con float.

---

## 3. Marco normativo y estándares de referencia

| Estándar | Qué exige al sistema | Estado |
|---|---|---|
| **Principio de partida doble / NIIF para PyMEs (Secc. 2, 3, 13)** | Débito = crédito; estados derivados de registros; inventario a costo (FIFO/promedio) | ✗ |
| **Código de Comercio Bolivia (Art. 36-65)** | Libros Diario, Mayor e Inventarios y Balances, correlativos, sin alteraciones, conservación | ✗ |
| **Normativa SIN (RND SIAT en línea, Libro de Compras y Ventas IVA)** | Facturación electrónica, LCV, IVA débito/crédito, IT | ✗ (fase posterior, si Taboada factura) |
| **ISO 27001 Anexo A (A.5.15, A.8.15, A.8.3)** | Control de acceso por rol, registro de eventos, integridad | Parcial |
| **ISO 9001 (7.5 info documentada, trazabilidad)** | Registros controlados y trazables | ✗ |
| **Controles tipo SOX / COSO (ITGC)** | Segregación de funciones, inmutabilidad, cierre de periodos, conciliaciones | ✗ |
| **ISO 25010 (calidad de software)** | Confiabilidad, rendimiento, mantenibilidad, testabilidad | Bajo |

Principios de diseño a cumplir (no negociables):

1. **Inmutabilidad:** un asiento publicado no se edita ni se borra; se revierte con contraasiento enlazado.
2. **Completitud:** todo evento económico genera asiento en la **misma transacción** que la operación; si el asiento falla, la operación falla.
3. **Fuente única:** saldos y reportes se derivan del mayor; nunca de tablas operativas ni de saldos almacenados.
4. **Correlatividad:** numeración atómica, única y sin huecos por diario/ejercicio.
5. **Periodos:** fecha de bloqueo por tenant; nada se publica en periodo cerrado.
6. **Trazabilidad:** usuario (id), fecha, origen (documento) y motivo en cada asiento; log de cambios en plan y configuración con retención ≥ 8 años.
7. **Segregación:** rol Contador (escribe), Auditor (solo lee), Admin (configura); el cajero nunca toca contabilidad.

---

## 4. Arquitectura objetivo

```
domain/models/contabilidad/
  cuenta.py          CuentaContable (+ tipo_interno, permite_conciliar; sin saldo_actual)
  asiento.py         AsientoContable (diario, estado, sucursal, reversa_de/por, hash) + LineaAsiento (sucursal_id, tercero_id, tercero_tipo); validador debe==haber
  diario.py          Diario (VENTAS, COMPRAS, CAJA, BANCO, INVENTARIO, GENERAL)
  periodo.py         PeriodoContable / fecha_bloqueo por tenant
  config.py          ConfigContable: rol_contable -> cuenta_id (por tenant, opcional por sucursal/método de pago)
  contador.py        secuencias atómicas ($inc)
domain/repositories/        interfaces (cuenta, asiento, mayor)
infrastructure/repositories/ mongo_* (insert con session, agregaciones $unwind/$group con Decimal128)
application/services/contabilidad/
  posting_service.py   publicar(): valida balance, periodo, cuentas de detalle, idempotencia, numera, inserta
  reversal_service.py  revertir(asiento_id, motivo)
  rules/               Strategy por evento: venta, anulacion_venta, abono_cliente, compra, pago_proveedor, caja, ajuste_inventario, traslado, canje
  plan_cuentas_service.py + data/plan_cuentas_bo.json
  reportes/            libro_diario, libro_mayor, sumas_y_saldos, estado_resultados, balance_general (por prefijos estilo l10n_bo)
api/v1/endpoints/contabilidad/  plan_cuentas, asientos, reportes, configuracion, periodos
schemas/contabilidad.py  DTOs con DecimalMoney (nunca float)
```

**Decisiones técnicas:**

- **Atomicidad:** el posting recibe la `session` de la operación (Unit of Work). Sin `try/except` silencioso.
- **Escalabilidad del mayor:** colección desnormalizada `mayor_movimientos` (una fila por línea: tenant, cuenta, fecha, sucursal, tercero, debe, haber, asiento_id) escrita en la misma transacción. Índice `(tenant_id, cuenta_id, fecha)` → libro mayor paginado y sumas y saldos rápidos sin `$unwind`.
- **Saldos rápidos:** snapshots de saldo por cuenta al cierre de cada mes (`saldos_periodo`); saldo a fecha = snapshot + movimientos posteriores.
- **Integridad verificable:** hash encadenado SHA-256 por asiento (`hash = sha256(prev_hash + contenido)`) → detecta alteraciones directas en la BD (evidencia de auditoría).
- **Desacople futuro:** outbox de eventos de dominio (`VentaConfirmada`, `VentaAnulada`…) solo si se necesita procesamiento asíncrono; hoy, llamada directa transaccional.
- **Costeo:** migrar a **costo promedio ponderado** por producto (y opcionalmente por sucursal); registrar `ProductCostHistory` en toda revalorización.
- **Zona horaria:** todos los rangos de fecha contables en `America/La_Paz` vía `utils/date_utils.py`.
- **Retención:** registros contables sin TTL; audit log contable separado sin expiración.

**Plan de cuentas Bolivia** alineado a prefijos de `l10n_bo_reports`: `111` Disponible (Caja por sucursal, Bancos, QR por cobrar), `112` CxC, `113` Inventarios, `123` PPE, `211` Obligaciones financieras, `212` CxP, `213` Obligaciones sociales y fiscales (IVA DF, IT por pagar), `215` Ingresos diferidos (meal plans), `310` Capital, `331`/`332` Resultados, `410` Ventas, `411` Descuentos s/ventas (contra-ingreso), `420`/`430` Otros ingresos, `510` Costo de ventas, `520` Comercialización, `530` Administración, `540` Financieros, `550` Otros operativos (mermas, diferencias de arqueo), `570` IUE.

---

## 5. Plan de acción

### Fase 0 — Hotfixes (Taboada, inmediato, bajo riesgo)
1. Quitar filtros `is_active` inexistentes, corregir `PAGADO`, `ObjectId` + `$in` en inventario (C1-C3).
2. Corregir detección de crédito en `post_sale` (C5).
3. Arreglar `anular_abono` (`EGRESO_OTROS` inexistente).
4. `GET /asientos` vía Beanie / conversión `Decimal128` (C10).
5. Fechas en `America/La_Paz` en reportes y UI.
6. Tests de regresión de cada fix.

### Fase 1 — Núcleo confiable del mayor
1. Modelo: diario, estado, sucursal/tercero por línea, reversa, `ConfigContable`, contador atómico, índices únicos; eliminar `saldo_actual` (migración sin borrar datos).
2. `posting_service.publicar()` con todas las validaciones; posting atómico sin `try/except`.
3. Reversa en anulación de venta y ERROR_COBRO.
4. Contabilizar: gastos/ingresos de caja, abonos de cliente (+ transacción), diferencia de arqueo.
5. Plan de cuentas Bolivia como datos + seed idempotente (upsert).
6. Migración: re-generar asientos históricos de Taboada desde operaciones (script idempotente, en dry-run primero).
7. Tests: partida doble, idempotencia, reversa, concurrencia de numeración, aislamiento de tenant.

### Fase 2 — Reportes desde el mayor
Libro diario, libro mayor por cuenta, sumas y saldos, EERR y Balance por prefijos (sin "plug"), filtros por sucursal/fecha, drill-down al documento, exportación Excel/PDF.

### Fase 3 — Cobertura operativa completa
Pago a proveedores (nuevo flujo), anulación/devolución de compras, ajustes y conteo físico (que sí ajuste stock), mermas B2B, traslados (inventario en tránsito), pedidos internos, canjes Momentos Taboada, meal plans como ingreso diferido, bancos y cuentas QR.

### Fase 4 — Control interno y cierre
Roles Contador/Auditor, gate por `modulos_activos`, audit log contable sin TTL, periodos y fecha de bloqueo, cierre de gestión (asiento de cierre a `331`), hash encadenado, conciliación CxC/CxP.

### Fase 5 — Fiscal y multi-rubro
IVA/IT si se factura, Libro de Compras y Ventas, integración SIAT (proyecto propio), costo promedio ponderado, plantillas de reglas por rubro (retail, restaurante/catering con recetas y propinas, distribución con consignación y rutas).

---

## 6. Orquestación con subagentes

| Agente | Rol en cada fase |
|---|---|
| **Explore** | Mapear impacto antes de cada cambio |
| **general-purpose / claude** | Implementar (una rama por fase, un writer por conjunto de archivos) |
| **Teo (teo-tests)** | Tests de regresión y de invariantes contables antes y después |
| **Bruno (bruno-backend)** | Revisión de capas y `AGENTS.md` tras cada entrega |
| **Sara (sara-seguridad)** | Revisión de seguridad/control interno antes de merge a `main` |

Regla: ningún cambio contable se fusiona sin tests de partida doble verdes y revisión de Bruno + Sara.
