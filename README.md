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

## Westcol en Kick

El worker consulta el canal por slug con `GET /public/v1/channels?slug=westcol`. Guarda el identificador del broadcaster, el inicio y el título de cada directo observado. Los sondeos repetidos actualizan esa transmisión. Una transmisión que empieza y termina entre sondeos puede pasar inadvertida.

Configura `KICK_CLIENT_ID` y `KICK_CLIENT_SECRET` como variables del entorno de ejecución para solicitar un token de aplicación, o proporciona `KICK_ACCESS_TOKEN` con acceso de lectura al canal. La comprobación en Codex Cloud se hizo sin credenciales. La integración de directo se probó con respuestas simuladas. [Canales](https://github.com/KickEngineering/KickDevDocs/blob/main/apis/channels.md) · [OAuth](https://github.com/KickEngineering/KickDevDocs/blob/main/getting-started/generating-tokens-oauth2-flow.md)

La documentación consultada cubre directos y canales. No encontramos una API pública documentada de archivo o descarga de VOD. El worker lee los enlaces de grabaciones que aparezcan en el HTML de la página oficial de vídeos de Westcol. Este descubrimiento es parcial: depende de que Kick entregue enlaces en el HTML inicial. En Codex esa página respondió HTTP 403. Un bloqueo o una página sin enlaces reconocibles deja el catálogo sin verificar, conserva los registros anteriores e informa del fallo. No se infiere que un VOD exista a partir del fin de un directo. [Vídeos de Westcol](https://kick.com/westcol/videos) · [Documentación oficial](https://github.com/KickEngineering/KickDevDocs/tree/main/apis)

### Entrega y revisión

Crea una carpeta de entrada exclusiva para grabaciones de Westcol que tengas derecho a procesar. Entrega cada copia completa como `<UUID-del-VOD>.mp4` (también MKV, MOV o WEBM). El UUID es el último componente del enlace de Kick. Mueve el archivo a su nombre definitivo cuando termine la copia. La carpeta es la fuente autorizada aunque Kick esté inaccesible. El token de lectura del canal sirve para metadatos; obtener el archivo original requiere acceso independiente.

```sh
mkdir -p autorizados
python kick.py --autorizados autorizados
python kick.py --estado
python clips.py revisar
```

La primera orden de Python ejecuta un ciclo. Añade `--intervalo 300` para repetir cada cinco minutos o `--solo-local` para procesar la entrada sin consultar Kick. Un fallo de descubrimiento se informa incluso si las grabaciones locales se procesan bien. En modo de un solo ciclo el código de salida es 0 si todo terminó bien y 1 si hay errores. Los comandos comparten `--datos` con el panel. Cada biblioteca empieza en modo manual y respeta después la opción seleccionada en el panel.

El worker usa SQLite y un bloqueo local de proceso. Un enlace descubierto queda a la espera del archivo autorizado. Dos copias idénticas, incluso con UUID diferentes, comparten el resultado por SHA-256. Cada corte del worker tiene identidad estable por contenido e intervalo para poder reintentar. Si llega otro contenido con un UUID ya procesado, el worker informa del conflicto. Los directos observados y los VOD tienen identificadores independientes.

## Biblioteca ClipVOD-v3

```sh
python importar.py --datos biblioteca --esperados 257 /ruta/a/la/tanda/*.zip
```

También admite carpetas. Indexa los vídeos por contenido, registra las rutas relativas originales y guarda los documentos UTF-8 JSON, JSONL, NDJSON, CSV, TSV, TXT, SRT y VTT, incluidos sus comentarios. SQLite conserva el origen y el nombre del miembro para consultar los documentos junto a sus vídeos. Los ZIP se leen directamente; deben seguir disponibles para abrir los vídeos originales. Cada documento de texto admite hasta 64 MiB. La reimportación refresca ese origen y una discrepancia con el total esperado revierte toda la tanda. Las referencias se guardan separadas de los candidatos del selector.

El importador admite el manifiesto consolidado ClipVOD-v3.json. Recorre las listas por ID de publicación, conserva los metadatos originales y comprueba el SHA-256 del MP4. Para actualizar una biblioteca ya importada, ejecuta `python importar.py --datos biblioteca --revincular --esperados 257`. El resumen distingue vídeos cubiertos, registros vinculados y documentos pendientes.

## Ejecución bajo demanda

`python kick.py --autorizados RUTA --datos RUTA` es el punto de entrada finito del trabajo. Puede ejecutarse en Codex Cloud sin servicios externos de cómputo. En un futuro despliegue en una VM de Google Cloud puede usarse el mismo comando con un disco POSIX persistente, Python, las dependencias y FFmpeg. La base de datos, los candidatos y la entrada deben sobrevivir entre trabajos. Para Cloud Run Jobs con almacenamiento de objetos queda pendiente un adaptador de almacenamiento y coordinación duradera apropiado para múltiples instancias. No se han creado recursos ni activado facturación de Google Cloud.

Ejecuta `python -m unittest -v` para probar la detección con respuestas de Kick simuladas, la entrega al selector con un vídeo sintético, la revisión manual, la deduplicación y el rollback del importador.

Para iniciar la VM, instalar los servicios y abrir el panel por SSH, consulta [la guía de Google Cloud](GOOGLE_CLOUD.md). El [contexto](PROJECT_CONTEXT.md) y la [hoja de ruta](ROADMAP.md) conservan las decisiones del proyecto.

El worker guarda los rasgos por bloques de cinco minutos en SQLite. Tras una interrupción recupera los bloques completos y repite el bloque en curso. Elimina el caché al completar el archivo. Para seleccionar todos los intervalos sin solapamiento por encima de un mínimo, configura CLIP_MIN_SCORE entre 0 y 1. La puntuación combina rareza audiovisual y actividad dentro de esa grabación, y necesita calibración con referencias reales.

En el panel puedes seleccionar aprobación manual, automática o semiautomática. En la última, el umbral decide si un candidato puntuado pasa a aprobados. Los cortes marcados sin puntuación quedan pendientes en ese modo. «Editar copia» acorta un clip y opcionalmente lo exporta con el plano completo en vertical 720×1280; guarda la versión para revisión y mantiene el original. Las decisiones humanas y la relación entre versiones quedan en SQLite.

Consulta [análisis e importación de referencias](REFERENCIAS.md) para asociar los archivos por tandas, detectar cambios de escena, guardar texto visible y conversaciones y usar estas últimas en los límites de los cortes.

[Validación de los detectores, exportación de estadísticas y pruebas del editor con el corpus real](VALIDACION.md).

[Metadatos reales, cohortes, conocimiento editable, respaldo/restauración, lotes y prueba de continuidad en Linux](SESION_LOCAL.md).

En la rama experimental, consulta la [evaluación humana, el aprendizaje editorial y la exportación manual para TikTok](EVALUACION_EDITORIAL.md).
