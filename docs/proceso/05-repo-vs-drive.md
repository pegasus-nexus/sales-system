# 5. Qué va en GitHub y qué va en Drive

**Regla:** si lo necesita alguien que lee el **código**, va en el repo (versionado junto al código). Si lo necesita alguien del **negocio** o contiene datos privados de clientes o dinero, va en Drive.

| Va en **GitHub (repo)** | Va en **Drive** |
|---|---|
| RFC y ADR | Requisitos de negocio, notas de reuniones con clientes |
| Manual de ingeniería (esta carpeta) | Contratos, cotizaciones, acuerdos de alcance |
| README de módulos, guías de API | Diseños (Figma exportados), maquetas, capturas de referencia |
| Runbooks de incidentes y rollback | Postmortems con datos de clientes (en el repo va la versión sin datos sensibles) |
| CHANGELOG y notas de release técnicas | Manuales de usuario final, videos de capacitación |
| Plantillas de issues y PR | Normativa (leyes contables, SIAT), plan de cuentas de referencia |
| Issues, Épicas, tablero (GitHub Projects) | Hojas de costos, precios, métricas de negocio, roadmap comercial |

**Nunca en el repo:** contraseñas, tokens, `.env`, datos reales de clientes, exportaciones de la base de datos, contratos.
**Nunca en Drive:** decisiones técnicas que no estén también en un ADR (Drive no versiona junto al código).

Cuando un documento de Drive es relevante para un issue o RFC, **se enlaza**; no se copia.

## 5.1 Estructura recomendada de la unidad compartida

Crear una **unidad compartida** (Shared Drive) llamada `Pegasus Nexus`, no una carpeta personal, para que los archivos no dependan de una sola cuenta.

```
Pegasus Nexus/
├── 00_Empresa/                 Acuerdos de socios, identidad de marca, accesos (sin contraseñas: usar un gestor)
├── 01_Onboarding/              Bienvenida, enlaces a este manual, cuentas que pedir, glosario del negocio
├── 02_Producto/
│   ├── Roadmap/                Roadmap trimestral y prioridades
│   ├── Requisitos/             Un documento por función grande (enlazado desde el issue)
│   └── Diseño/                 Exportaciones de Figma, guía visual, componentes
├── 03_Modulos/
│   ├── Contabilidad/           Normativa, plan de cuentas modelo, ejemplos de reportes, validaciones con contador
│   ├── Ventas_Caja/
│   └── BI/
├── 04_Clientes/
│   └── <Cliente>/              Una carpeta por cliente
│       ├── Contrato_y_Alcance/
│       ├── Pedidos/            Una ficha por pedido (fecha, qué pide, peldaño, issue de GitHub)
│       ├── Diseños_Aprobados/
│       └── Reuniones/
├── 05_Operaciones/             Postmortems, reportes de costos de infraestructura, auditorías
└── 06_Capacitacion/            Manuales de usuario y videos por módulo
```

### Convenciones
- Nombres de archivo: `AAAA-MM-DD_tema_version` (ej. `2026-12-07_requisitos-contabilidad_v2`).
- Cada documento de requisitos empieza con: estado, responsable, enlace al issue o RFC.
- Permisos: el equipo edita; clientes solo ven su propia carpeta (y solo si se decide compartirla).
