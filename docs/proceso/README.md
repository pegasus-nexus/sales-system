# Cómo construimos Pegasus Nexus

Este es el manual de ingeniería del proyecto. Si eres nuevo, léelo en este orden y en una hora sabrás cómo pasar de una idea a producción sin romper nada.

| # | Documento | Para qué sirve |
|---|---|---|
| 1 | [Ciclo de vida de un cambio](01-ciclo-de-vida.md) | Las etapas, desde la idea hasta producción, y qué se exige según el tamaño del cambio |
| 2 | [Ramas, commits y Pull Requests](02-git-y-pull-requests.md) | Cómo se trabaja en Git y cómo se revisa |
| 3 | [Decisiones de arquitectura (RFC y ADR)](03-rfc-y-adr.md) | Cuándo escribir un diseño antes de programar y cómo registrar decisiones |
| 4 | [Clientes especiales y personalización](04-clientes-especiales.md) | Cómo hacer diseños y funciones a medida sin crear un fork por cliente |
| 5 | [Qué va en GitHub y qué va en Drive](05-repo-vs-drive.md) | Dónde vive cada tipo de documento |
| 6 | [Releases e incidentes](06-releases-e-incidentes.md) | Cómo se publica, cómo se revierte y cómo se aprende de un error |

Reglas técnicas que este manual **no repite** (léelas también):

- [`.agents/AGENTS.md`](../../.agents/AGENTS.md): arquitectura limpia, `tenant_id`, `DecimalMoney`, transacciones, tamaño de archivos.
- [`backend/CONTRIBUTING.md`](../../backend/CONTRIBUTING.md): reglas específicas del backend.
- [`backend/docs/rollback_procedure.md`](../../backend/docs/rollback_procedure.md) e [`incident_runbook.md`](../../backend/docs/incident_runbook.md).

## Los cinco principios

1. **Primero se escribe, después se programa.** Todo cambio mediano o grande empieza con un documento corto que otros puedan criticar. Cambiar un párrafo cuesta minutos; cambiar código en producción cuesta días.
2. **Un solo producto, muchos clientes.** Nunca hay una rama o una copia del código por cliente. Lo especial de cada cliente es configuración, un módulo activable o una extensión aislada (ver documento 4).
3. **Nada llega a `main` sin revisión.** Toda línea pasa por un Pull Request con CI en verde y al menos una revisión.
4. **El riesgo decide el proceso, no la costumbre.** Un texto corregido no necesita un RFC; un cambio en contabilidad o dinero sí. Ver la tabla de tamaños en el documento 1.
5. **Las decisiones quedan escritas.** Si en seis meses alguien pregunta "¿por qué se hizo así?", la respuesta está en un ADR, no en la memoria de una persona.
