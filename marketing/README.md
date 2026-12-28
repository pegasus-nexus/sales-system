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

## Activar el Estudio de Marketing en el sistema
La pantalla funciona sin claves, pero no genera nada y avisa cuáles faltan. Para activarla, en Render → servicio del backend → **Environment**:

| Variable | Para qué |
|---|---|
| `GEMINI_API_KEY` | Guiones, prompts y clips. Los clips requieren facturación activa en Google |
| `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` | Guardar los clips y unir el video final |

Guarda, espera a que Render reinicie el servicio y genera **un solo clip** de prueba antes de producir un video entero. Los topes diarios (20 clips, 50 textos) se cambian con `MARKETING_MAX_CLIPS_PER_DAY` y `MARKETING_MAX_TEXTS_PER_DAY`.

## Archivos
- `marca.md`: el brief de marca. **Completa los campos [COMPLETAR]** antes del primer video.
- `temas-usados.md`: registro para no repetir temas.
- `guiones/`: guiones de Gabo.
- `flow/`: paquetes de prompts de Vera.
- `assets/`: logo, música y grabaciones de pantalla (no subir videos pesados a git).
