# 2. Ramas, commits y Pull Requests

## 2.1 Modelo de ramas: GitHub Flow (desarrollo basado en tronco)

Es el modelo que usan GitHub, Google, Meta o Shopify, y el que el equipo ya practica (los PR recientes van directo a `main`). Ver [ADR-0002](../adr/0002-modelo-de-ramas-github-flow.md).

- **`main`** es producción y siempre debe poder desplegarse. Está protegida: solo entra código por PR.
- Todo trabajo sale de `main` en una **rama corta** (idealmente menos de 3 días) y vuelve a `main` por PR.
- Lo que no está terminado llega a `main` **apagado detrás de un flag**, no se queda en una rama larga.
- `develop` queda **en desuso**. Si más adelante se necesita un entorno de staging permanente, se hará con un despliegue de `main` a un entorno aparte, no con una segunda rama de integración.

### Nombres de rama

| Prefijo | Uso | Ejemplo |
|---|---|---|
| `feat/` | Función nueva | `feat/contabilidad-libro-mayor` |
| `fix/` | Corrección | `fix/caja-cierre-redondeo` |
| `refactor/` | Cambio interno sin cambio de comportamiento | `refactor/ventas-separar-servicio` |
| `docs/` | Solo documentación o RFC | `docs/rfc-0001-contabilidad` |
| `chore/` | Dependencias, CI, configuración | `chore/actualizar-fastapi` |
| `hotfix/` | Arreglo urgente en producción | `hotfix/login-500` |
| `cliente/` | Extensión a medida de un cliente (ver documento 4) | `cliente/taboada-momentos-canje` |

## 2.2 Commits: Conventional Commits

```
<tipo>(<ámbito>): <qué cambia, en imperativo y en minúsculas>

<por qué, si no es obvio>

Refs #123
```

Tipos: `feat`, `fix`, `refactor`, `docs`, `test`, `chore`, `perf`, `ci`. Ámbitos frecuentes: `contabilidad`, `ventas`, `caja`, `inventario`, `auth`, `tenants`, `bi`, `launchpad`, `frontend`.

Un commit = un cambio lógico. Si el mensaje necesita la palabra "y", probablemente son dos commits.

## 2.3 Pull Requests

**Tamaño:** menos de ~400 líneas cambiadas (sin contar tests ni archivos generados). Un PR de 2 000 líneas no se revisa, se aprueba a ciegas.

**Antes de abrirlo:**
```bash
git fetch origin && git rebase origin/main
cd backend && ruff check . && pytest
cd frontend && npm run lint && npm run build
```

**Al abrirlo:**
- Usa la plantilla (se carga sola). Enlaza el issue con `Closes #123` y el RFC si existe.
- Marca el tamaño (S/M/L/XL) y si toca dinero, permisos o multi-tenant.
- Si no está listo, ábrelo como **Draft**: sirve para pedir opinión temprano.

**Revisión:**
- Quien revisa responde en menos de 1 día hábil.
- Los comentarios se etiquetan: `bloqueante:`, `sugerencia:`, `pregunta:`, `nit:` (detalle menor). Solo `bloqueante` impide aprobar.
- El autor resuelve o responde cada comentario; quien lo abrió es quien lo marca como resuelto.

**Merge:**
- **Squash and merge** con un título en formato Conventional Commit.
- Se borra la rama después del merge.

## 2.4 Protección de `main` (configurar en GitHub → Settings → Branches)

- Requerir PR antes de hacer merge, con 1 aprobación (cuando haya un segundo desarrollador).
- Requerir que pasen los checks: `frontend-check`, `backend-check` y los de seguridad.
- Requerir que la rama esté actualizada con `main`.
- Bloquear force-push y borrado.
- `CODEOWNERS` pide revisión automática a los responsables de las áreas sensibles.
