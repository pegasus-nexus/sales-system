# ADR-0002: GitHub Flow (main + ramas cortas) como modelo de ramas

- **Estado:** Aceptado
- **Fecha:** 2026-12-07

## Contexto
`docs/CONTRIBUTING.md` describía un Git Flow con `develop` como rama de integración, pero en la práctica los PR se integran directo a `main` (ej. PR #13) y existen ramas paralelas `dev` y `develop` desactualizadas. Tener dos ramas de integración produce merges grandes, conflictos y dudas sobre qué está en producción.

## Decisión
- `main` es la única rama de larga vida y refleja producción.
- Todo trabajo se hace en ramas cortas desde `main` y vuelve por PR con CI verde.
- El trabajo incompleto se integra apagado detrás de flags (`modulos_activos` u otro flag de configuración).
- `develop` y `dev` quedan en desuso y se archivarán.
- El entorno de pruebas por cambio es el **preview de Vercel** de cada PR. Si existe un servicio de staging en Render que despliega desde `develop`, se reapunta a `main` o se apaga antes de archivar la rama.

## Consecuencias
- **Positivas:** integración continua real, PR pequeños, siempre se sabe qué hay en producción.
- **Negativas:** exige disciplina con flags y PR pequeños; no hay una rama de staging que "acumule" cambios.
- **Revertir:** volver a crear `develop` desde `main` y apuntar los PR ahí.
