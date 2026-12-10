# RFC-NNNN: <Título>

| Campo | Valor |
|---|---|
| Estado | Borrador · En revisión · Aprobado · Implementado · Rechazado · Reemplazado por RFC-NNNN |
| Autor(es) | |
| Revisores | |
| Fecha | AAAA-MM-DD |
| Tamaño | L · XL |
| Issue / Épica | #NNN |
| Requisitos (Drive) | <enlace> |
| Cliente(s) | Todos · <cliente> (peldaño 0-3, ver docs/proceso/04) |

## 1. Resumen
Dos o tres frases: qué se propone y por qué ahora.

## 2. Problema y contexto
Qué pasa hoy, a quién le duele, con datos o ejemplos.

## 3. Objetivos y no-objetivos
- **Objetivos:** resultados medibles.
- **No-objetivos:** lo que explícitamente queda fuera de este RFC.

## 4. Propuesta
### 4.1 Modelo de datos
Colecciones, campos, índices. Indicar `tenant_id` y montos en `DecimalMoney`.
### 4.2 API
Endpoints, permisos requeridos por rol, ejemplos de request/response.
### 4.3 Reglas de negocio
Invariantes (ej. "debe = haber"), estados y transiciones.
### 4.4 Interfaz
Pantallas principales y enlace al diseño (Figma/Drive).
### 4.5 Patrones de diseño
Cuáles aplican según la matriz de `.agents/AGENTS.md` y por qué (o por qué no).

## 5. Alternativas consideradas
Al menos dos, con sus pros y contras y por qué se descartaron.

## 6. Seguridad y multi-tenant
Aislamiento, permisos, auditoría, datos sensibles.

## 7. Migración y compatibilidad
Qué pasa con los datos existentes. Script, `--dry-run`, plan de reversa.

## 8. Pruebas
Unitarias, integración, aislamiento entre tenants, casos de dinero, carga si aplica.

## 9. Plan de entrega por fases
| Fase | Alcance | Flag | Criterio de salida |
|---|---|---|---|
| 1 | | | |

## 10. Riesgos y preguntas abiertas
- [ ] …

## 11. Decisiones (ADR) que genera
- ADR-NNNN: …
