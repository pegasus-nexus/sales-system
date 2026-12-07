# ADR-0001: Registrar las decisiones de arquitectura con ADR

- **Estado:** Aceptado
- **Fecha:** 2026-12-07

## Contexto
El proyecto empieza a sumar módulos críticos (contabilidad) y trabajo a medida para clientes. Hoy las decisiones técnicas viven en la memoria del autor, en reportes sueltos de `backend/docs/` o en mensajes de commits. Una persona nueva no puede saber por qué algo se hizo de cierta forma.

## Decisión
Toda decisión técnica difícil de revertir se registra como ADR en `docs/adr/`, con número correlativo, usando la plantilla `0000-plantilla.md`. Los ADR aceptados no se editan: se reemplazan con uno nuevo.

## Consecuencias
- **Positivas:** historial de decisiones versionado junto al código; incorporación más rápida de personas nuevas.
- **Negativas:** 10-15 minutos extra por decisión.
- **Revertir:** dejar de escribirlos; los existentes siguen siendo útiles como historia.
