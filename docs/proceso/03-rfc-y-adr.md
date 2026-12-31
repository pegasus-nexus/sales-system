# 3. Decisiones de arquitectura: RFC y ADR

Dos documentos distintos, con propósitos distintos:

| | **RFC** (*Request for Comments*, documento de diseño) | **ADR** (*Architecture Decision Record*) |
|---|---|---|
| Pregunta que responde | "¿Cómo vamos a construir X?" | "¿Qué decidimos sobre Y y por qué?" |
| Extensión | 2 a 8 páginas | Media página |
| Cuándo | Antes de programar un cambio L o XL | Cada vez que se toma una decisión técnica difícil de revertir |
| Vida | Se discute, se aprueba, se implementa | Inmutable: si cambia la decisión, se escribe un ADR nuevo que reemplaza al anterior |
| Dónde | `docs/rfc/NNNN-titulo.md` | `docs/adr/NNNN-titulo.md` |

Un RFC suele generar uno o varios ADR. Ejemplo: el RFC del módulo de contabilidad produce el ADR "Los saldos se calculan desde el libro mayor y no se almacenan".

## 3.1 Flujo de un RFC

1. Copia [`docs/rfc/0000-plantilla.md`](../rfc/0000-plantilla.md) como `docs/rfc/NNNN-titulo-corto.md` (siguiente número libre).
2. Rama `docs/rfc-NNNN-titulo`, abre un PR **solo con el documento**. Estado: `Borrador`.
3. Discusión en el PR. Plazo sugerido: 2 a 5 días hábiles. Cambia el estado a `En revisión`.
4. Se aprueba con el merge del PR. Estado: `Aprobado`. Recién ahora se crean los issues.
5. Al terminar la implementación, estado `Implementado` y enlace a la Épica.
6. Si se abandona: estado `Rechazado` o `Reemplazado por RFC-NNNN`. **No se borra**: el razonamiento sirve.

## 3.2 Qué hace bueno a un RFC

- Empieza por el **problema** y los **no-objetivos** (lo que explícitamente no se hará).
- Muestra **al menos dos alternativas** y por qué se descartaron.
- Describe el **modelo de datos**, la **API** y los **permisos** antes que las pantallas.
- Responde siempre: ¿cómo afecta a multi-tenant?, ¿cómo se migra lo existente?, ¿cómo se revierte?, ¿cómo se prueba?
- Divide la entrega en **fases** que se puedan publicar por separado.

## 3.3 Flujo de un ADR

1. Copia [`docs/adr/0000-plantilla.md`](../adr/0000-plantilla.md) con el siguiente número.
2. Inclúyelo en el PR que implementa la decisión (o en el del RFC).
3. Nunca se edita un ADR aceptado salvo para marcarlo `Reemplazado por ADR-NNNN`.

Índices: [docs/rfc/README.md](../rfc/README.md) · [docs/adr/README.md](../adr/README.md)
