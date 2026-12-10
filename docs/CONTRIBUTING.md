# Guía de Contribución y Reglas del Equipo (SaaS "Taboada System")

Bienvenido al Monorepositorio del proyecto. Al estar en la raíz, este repositorio administra tanto el código del `frontend` como el del `backend`. Lee estas reglas de arquitectura y colaboración de Git detalladamente antes de abrir tu primer Pull Request.

---

## 1. El Monorepo Frontend/Backend

Este proyecto usa la estructura de monorepositorio:
- `/frontend`: Construido en React, Vite, TypeScript y Tailwind CSS. (Puerto 5173).
- `/backend`: API en Python usando FastAPI, Pydantic y Beanie OGM (MongoDB). Arquitectura en proceso a Clean Architecture. (Puerto 8000).

---

## 2. Flujo de trabajo

> **Este apartado fue reemplazado por el manual de ingeniería en [`docs/proceso/`](proceso/README.md).** Léelo antes de tu primer PR.

Resumen: rama corta desde `main` (`feat/…`, `fix/…`), PR a `main` con la plantilla, CI en verde y revisión. Los cambios grandes (módulos nuevos, dinero, permisos, multi-tenant, trabajo a medida para clientes) requieren un RFC aprobado antes de programar. `develop` ya no se usa ([ADR-0002](adr/0002-modelo-de-ramas-github-flow.md)).

---

## 3. Instrucciones de Desarrollo: El Módulo "Business Intelligence" (BI)

Para el(los) desarrollador(es) encargado(s) de agregar Analíticas, Reportes o Dashboards de Inteligencia de Negocios, **es estricto y obligatorio alinearse a la siguiente arquitectura:**

### En Backend (FastAPI - DB)
Tu objetivo es agregar insights basados en volúmenes altos de datos de venta sin romper la capacidad de la aplicación de generar operaciones transaccionales.

1. **PROHIBIDO procesar todo en Python**: No hagas consultas como `.find_all()` para traer miles de facturas y aplicar bucles "for" o lógicas `sum()` en Python. Eso consumirá toda la RAM del servidor Web.
2. **Utilizar Aggregation Pipelines**: Todo cálculo (ventas mensuales, productos más vendidos, agrupación horaria) DEBE realizarse usando "Aggregations" nativas de MongoDB (`$match`, `$group`, `$sum`, `$project`). Al backend solo le debe llegar el Mini-JSON con el resultado precocinado que FastAPI devuelve al cliente.
3. **Aislamiento en Módulos (Clean Architecture)**: Tus endpoints deben vivir en una ruta especializada. Ejemplo: `backend/app/api/v1/endpoints/analytics.py`. Aléjate de modificar los módulos de registro de Ventas (`sales_service.py`) para evitar problemas de regresión en el dominio core.

### En Frontend (Vite/React)
Para la parte gráfica:
1. Crea tu módulo bajo `frontend/src/pages/BI/`.
2. Emplea componentes de librerías modernas de charts sin estado (recomendamos `Recharts` o `Chart.js` según decisión de arquitectura aprobada).
3. Asegura que uses Loading States nativos mientras se consume el endpoint pesado del BI.

---

¡Gracias por leer! Sírvase consultar y discutir arquitectura en tus Pull Requests en GitHub.
