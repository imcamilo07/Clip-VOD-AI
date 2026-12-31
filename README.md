# Clip-VOD-AI

Selecciona momentos de una grabación local y guarda los candidatos para revisarlos cuando quieras. El selector aprende qué ventanas del directo son poco habituales mediante Isolation Forest y prioriza las que también tienen movimiento o actividad sonora. Funciona en CPU y también admite vídeo sin audio. Esta primera versión analiza señales audiovisuales. La comprensión de diálogos y del contexto del juego queda fuera de su alcance.

## Uso

Requiere Python 3.10 o posterior y FFmpeg con ffprobe y libx264.

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python clips.py analizar directo.mp4 --duracion 30 --cantidad 5
python clips.py revisar
```

Abre [el panel local](http://127.0.0.1:3000). Reproduce cualquier propuesta, apruébala, descártala o déjala pendiente. Los aprobados se pueden guardar como MP4 o devolver a revisión. La aprobación manual está activa al empezar. El cambio a automática afecta a los candidatos futuros de la misma biblioteca. Las decisiones anteriores se conservan al cambiar de modo y al reiniciar.

Para proponer un corte propio, indica inicio y fin en segundos con `python clips.py marcar directo.mp4 45 72`. Puedes dejar abierto el panel mientras analizas otro VOD y actualizar la página al terminar. La biblioteca guarda una copia en MP4 de cada candidato y sus decisiones. Para cambiar de biblioteca añade `--datos RUTA` antes del subcomando. La cantidad solicitada es un máximo de clips sin solapamiento.
