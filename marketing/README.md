# Marketing — videos diarios de Pegasus Nexus

Es una cadena de dos agentes de Claude Code (definidos en `.claude/agents/`):

1. **Gabo — guionista** (`gabo-guionista`): elige el tema del día, escribe el guion y lo guarda en `guiones/AAAA-MM-DD.md`.
2. **Vera — productora de video** (`vera-video`): convierte el guion en prompts listos para Google Flow, más una lista de edición, y los guarda en `flow/AAAA-MM-DD.md`.

## Uso diario
En Claude Code, dentro de este repo:

```
Usa gabo-guionista para el video de hoy y luego vera-video con ese guion.
```

Después:
1. Abre `flow/AAAA-MM-DD.md`.
2. En Google Flow, pega primero el **bloque de estilo** y luego el prompt de cada escena (clips de 8 s, 9:16).
3. Graba en pantalla las escenas marcadas como `GRABACIÓN DE PANTALLA` (la IA no puede mostrar la interfaz real del sistema).
4. Une todo en CapCut u otro editor siguiendo la lista de edición.

## Archivos
- `marca.md`: el brief de marca. **Completa los campos [COMPLETAR]** antes del primer video.
- `temas-usados.md`: registro para no repetir temas.
- `guiones/`: guiones de Gabo.
- `flow/`: paquetes de prompts de Vera.
- `assets/`: logo, música y grabaciones de pantalla (no subir videos pesados a git).
