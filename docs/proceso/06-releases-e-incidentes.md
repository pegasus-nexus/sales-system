# 6. Releases e incidentes

## 6.1 Versionado

Versionado semántico `MAJOR.MINOR.PATCH` con etiquetas de Git (`v2.6.0`):
- **PATCH**: correcciones sin cambio de comportamiento visible.
- **MINOR**: funciones nuevas compatibles (un módulo nuevo es MINOR).
- **MAJOR**: cambios que rompen algo para el cliente (migraciones obligatorias, cambios de API pública).

## 6.2 Cómo se publica

1. Los PR se integran a `main` a medida que se aprueban; cada merge se despliega (Render + Vercel).
2. Las funciones grandes llegan **apagadas**. Se activan en este orden:
   1. Tenant interno o de pruebas.
   2. Un cliente piloto que acepta probar.
   3. El resto de los clientes.
3. Al cerrar un conjunto de funciones: etiqueta `vX.Y.Z`, entrada en `CHANGELOG.md` y notas de release en `docs/releases/`.
4. Seguimiento en Sentry durante 24-48 h.

## 6.3 Cambios de datos (migraciones)

- Todo script de migración va en `backend/scripts/migrations/`, es **idempotente** (se puede correr dos veces sin daño) y tiene modo `--dry-run`.
- Antes de correrlo en producción: respaldo (snapshot de Atlas) y prueba sobre una copia.
- El PR incluye **cómo revertirlo**.

## 6.4 Hotfix

1. Rama `hotfix/<tema>` desde `main`.
2. Arreglo mínimo + test que reproduce el error.
3. PR con revisión rápida (puede ser posterior al merge solo si producción está caída, y se anota en el PR).
4. Etiqueta PATCH.

Procedimiento de reversa: [`backend/docs/rollback_procedure.md`](../../backend/docs/rollback_procedure.md).

## 6.5 Postmortem sin culpables

Después de cualquier incidente que afecte a clientes (caída, datos incorrectos, cálculos de dinero erróneos):

```markdown
# Postmortem: <título> — AAAA-MM-DD
**Impacto:** quién se vio afectado, cuánto tiempo, qué datos.
**Cronología:** detección → diagnóstico → mitigación → resolución (con horas).
**Causa raíz:** técnica y de proceso (¿por qué no lo detectó un test o la revisión?).
**Qué funcionó / qué no.**
**Acciones:** cada una con responsable, fecha e issue de GitHub.
```

Se busca **qué falló en el sistema**, no a quién culpar. La versión con datos de clientes va a Drive (`05_Operaciones/`); la versión técnica, en `backend/docs/`.
