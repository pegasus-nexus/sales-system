# 1. Ciclo de vida de un cambio

```
 Idea ──► Descubrimiento ──► Diseño (RFC) ──► Plan (Issues) ──► Desarrollo ──► Revisión ──► Release ──► Seguimiento
 Drive      Drive              repo            GitHub          rama + PR      PR + CI      main        Sentry / Drive
```

## 1.1 Tamaños de cambio: el proceso según el riesgo

Antes de empezar, clasifica el cambio. **Si dudas entre dos tamaños, elige el mayor.**

| Tamaño | Ejemplos | Qué se exige |
|---|---|---|
| **S — Pequeño** | Corregir un texto, un estilo, un bug acotado a un archivo, un test nuevo | Issue (o descripción en el PR) → PR → CI verde → 1 revisión |
| **M — Mediano** | Pantalla nueva, endpoint nuevo, cambio en un módulo existente, reporte nuevo | Issue con criterios de aceptación → PR(s) → revisión de arquitectura (Bruno) y tests (Teo) → prueba manual en preview |
| **L — Grande** | Módulo nuevo (ej. **Contabilidad**), cambio de modelo de datos, migración, integración externa, todo lo que toque **dinero, permisos, autenticación o multi-tenant**, trabajo a medida para un cliente | **RFC aprobado antes de programar** → Épica con issues → PRs pequeños detrás de un flag → revisión de seguridad (Sara) → plan de migración y de rollback → release con notas |
| **XL — Estratégico** | Cambiar de base de datos, nueva línea de producto, facturación electrónica (SIAT) | Igual que L, más un documento de negocio en Drive (costos, alcance, cliente) y ADR por cada decisión clave |

> Regla de oro: **todo lo que mueva dinero o asientos contables es, como mínimo, tamaño L.**

## 1.2 Etapas

### Etapa 1 — Idea
Cualquiera puede proponer. Se registra como **Issue** con la plantilla *Propuesta de función* en GitHub. Si la idea viene de un cliente, se anota también en la carpeta del cliente en Drive (reunión, pedido, captura).

### Etapa 2 — Descubrimiento (Drive)
Objetivo: entender el problema antes de pensar en la solución.
- ¿Quién lo pide y qué problema tiene hoy? ¿Cómo lo resuelve ahora (Excel, papel, otro sistema)?
- ¿Cuánto vale para el negocio? ¿Es para un cliente o para todos?
- Material de referencia: capturas, ejemplos de reportes, normativa (ej. normas contables de Bolivia), diseños de Figma.

Resultado: un documento de requisitos en Drive (`02_Producto/Requisitos`) enlazado desde el issue.

### Etapa 3 — Diseño técnico (RFC en el repo)
Solo para tamaños **L** y **XL**. Ver [03-rfc-y-adr.md](03-rfc-y-adr.md).
- Se copia `docs/rfc/0000-plantilla.md`, se abre un PR **solo con el documento** y se discute ahí.
- Cuando se aprueba, se hace merge del RFC. Recién entonces se empieza a programar.

### Etapa 4 — Plan (GitHub Issues / Projects)
- El RFC se divide en una **Épica** y varios issues, cada uno entregable en **1 a 3 días** y en un PR de menos de ~400 líneas.
- Cada issue debe cumplir la **Definición de Listo** (abajo) antes de que alguien lo tome.
- Tablero recomendado en GitHub Projects con columnas: `Backlog → Listo → En curso → En revisión → Hecho`.

### Etapa 5 — Desarrollo
Ver [02-git-y-pull-requests.md](02-git-y-pull-requests.md). Resumen:
- Rama corta desde `main` (`feat/contabilidad-asientos-manuales`).
- Trabajo incompleto que deba llegar a `main` va **oculto detrás de un flag** (`modulos_activos` del tenant o un flag de configuración), nunca en una rama que vive semanas.
- Tests junto con el código, no después.

### Etapa 6 — Revisión
- CI verde (lint, build, tests, seguridad).
- Revisión humana y, según el tamaño, de los agentes del repo:
  - **Bruno** (`bruno-backend`): capas, `tenant_id`, `DecimalMoney`, transacciones.
  - **Teo** (`teo-tests`): tests de aislamiento entre tenants, permisos, dinero.
  - **Sara** (`sara-seguridad`): obligatoria en tamaño L/XL y antes de cada merge a `main` que toque auth, permisos o multi-tenant.
- Prueba manual en el **preview de Vercel** del PR.

### Etapa 7 — Release
Ver [06-releases-e-incidentes.md](06-releases-e-incidentes.md). Merge a `main` → despliegue automático → activar el flag primero para un tenant de prueba, luego para los clientes.

### Etapa 8 — Seguimiento
- Revisar Sentry las primeras 24-48 h.
- Confirmar con el cliente que el problema de la Etapa 2 quedó resuelto.
- Cerrar la Épica y actualizar `CHANGELOG.md`.

## 1.3 Definición de Listo (antes de tomar un issue)

- [ ] El problema y el usuario están claros (quién, qué, por qué).
- [ ] Hay **criterios de aceptación** verificables ("Dado… cuando… entonces…").
- [ ] Tamaño asignado (S/M/L/XL). Si es L o XL, el RFC está aprobado.
- [ ] Se sabe qué roles y qué tenants lo usarán.
- [ ] Si hay diseño visual, el enlace a Figma o Drive está en el issue.

## 1.4 Definición de Hecho (antes de cerrar un issue)

- [ ] Código revisado y en `main`; CI en verde.
- [ ] Tests nuevos para la lógica nueva (aislamiento por tenant y permisos si aplica).
- [ ] Sin secretos, sin `print`, sin código comentado.
- [ ] Migraciones de datos probadas y con plan de reversa.
- [ ] Documentación actualizada (RFC marcado como *Implementado*, ADR si hubo decisión nueva, guía de usuario si cambia la operación).
- [ ] `CHANGELOG.md` actualizado.
- [ ] Probado en preview o staging con datos realistas.
