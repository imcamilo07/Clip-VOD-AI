# Motores externos y procesamiento en vivo

Rama `experiment/external-engines`, base estable `141778a`. La única dependencia externa incorporada como opción ejecutable es PySceneDetect. Permite contrastar dos algoritmos sobre exactamente los mismos bytes y revisar sus desacuerdos. El selector, el detector y la política de revisión de la versión estable siguen disponibles.

## Qué aporta cada repositorio

Se inspeccionaron los árboles de código, manifiestos, licencias y archivos de prueba en las revisiones enlazadas. La columna de pruebas identifica cobertura presente en el repositorio de origen. La ejecución en Codex se limitó al comparador, PySceneDetect y nuestra suite. Las licencias indicadas corresponden al código principal. Los pesos, fuentes, herramientas de sistema y proveedores tienen condiciones propias.

| Repositorio y revisión | Implementación y dependencias observadas | Pruebas localizadas | Decisión para esta ronda |
|---|---|---|---|
| [Peaksnip f0a5f81](https://github.com/ahmadtahir1399/peaksnip/blob/f0a5f81/studio/live.py) · MIT | FFmpeg registra segmentos MPEG-TS cerrados en CSV, un reloj de sesión y purga por antigüedad. Acepta enlaces Kick en el flujo de resolución de medios. El cliente de chat abre IRC de Twitch. FastAPI, NumPy, yt-dlp y almacenamiento de la aplicación. | Suite de carga, cola y conexión en tests/. | Adoptamos el diseño de ventana temporal con implementación propia y segmentos locales autorizados. El IRC de Twitch no proporciona chat de Kick. |
| [LocalClip 535b5a6](https://github.com/MarkyADHD/LocalClip/blob/535b5a6/backend/src/kick_signals.py) · AGPL-3.0 | Backend FastAPI/SQLAlchemy y frontend independientes. Para Kick reconstruye el chat de un **VOD** paginando un endpoint de la web, normaliza emotes y deduplica por ID. El análisis recibe mensajes con tiempo relativo. | test_kick_signals.py, pruebas unitarias y E2E. | Referencia conceptual para actividad temporal. Implementación propia para mensajes autorizados. Sin incorporar código AGPL ni usar ese endpoint. |
| [py-autovod a8c6b49](https://github.com/0jc1/py-autovod/blob/a8c6b49/src/stream_monitor.py) · MIT | Monitor por canal, sesiones y procesamiento separado. utils.py construye la URL Kick y Streamlink resuelve el stream. El proyecto completo declara Torch y módulos de subida. | test_stream_monitor, test_stream_manager, test_session y test_processor. | Adoptamos la separación descubrimiento / productor / consumidor. Que el plugin de Streamlink reconozca Kick no concede acceso al contenido. |
| [ClipSmith 34a7604](https://github.com/ricardogr07/clipsmith/blob/34a7604/src/clipsmith/selection/selector.py) · MIT | Extrae conversación de los 60 s anteriores y 30 posteriores al centro de un candidato. Valida límites del resultado. faster-whisper y proveedores de LLM, incluido Ollama opcional. Ingesta orientada a Twitch. | Unitarias, smoke y E2E del pipeline. | Conservamos contexto alrededor de cada reacción. Posponemos un segundo selector conversacional hasta contar con decisiones humanas comparables sobre los mismos cortes. |
| [ClipsAI 8e73c8a](https://github.com/ClipsAI/clipsai/blob/8e73c8a/clipsai/clip/clipfinder.py) · MIT | ClipFinder segmenta transcripciones con embeddings y TextTiler. Usa PyTorch, admite CPU y separa transcripción y reencuadre. Sin adaptador Kick identificado. | test_clip, test_transcribe, test_resize. | Pospuesto. Primero hay que medir omisiones de remates en conversación española para justificar embeddings y modelos adicionales. |
| [PySceneDetect v0.6.7.1](https://github.com/Breakthrough/PySceneDetect/tree/v0.6.7.1-release/scenedetect/detectors) · BSD-3-Clause | ContentDetector puntúa diferencias entre fotogramas. AdaptiveDetector compara la actividad local con una ventana temporal. OpenCV en CPU. Se contrastó también la arquitectura de la revisión 1588ea6. | tests/ y benchmarks upstream. Ambos detectores ejecutados aquí. | Seleccionado como comparador en proceso y entorno independientes, con parámetros por defecto de la versión fijada. |
| [WhisperX 46a4714](https://github.com/m-bain/whisperX/blob/46a4714/whisperx/alignment.py) · BSD-2-Clause | ASR separado de alineación por palabra mediante modelos acústicos. Torch, Transformers y dependencias de audio. La diarización puede requerir pesos y acceso adicionales. | Pruebas de fallback de modelo, pyannote opcional e interpolación. | Pospuesto hasta medir errores de sincronía de los subtítulos reales. Conservamos Whisper CPU. |
| [opensource-clipping 1dcfcc6](https://github.com/NaufalRizqullah/opensource-clipping/tree/1dcfcc6/clipping) · MIT | Biblioteca con contratos, proveedores, encuadre, render y análisis de repeticiones. Configuraciones offline y de modelos separadas mediante Docker y requirements. Sin receptor oficial Kick identificado en el núcleo. | Suite de replay heatmap, selección, subtítulos y proveedores. | Pospuesto. La pila editorial completa duplicaría componentes locales. |
| [FunClip 9df570b](https://github.com/modelscope/FunClip/blob/9df570b/funclip/videoclipper.py) · MIT | Recorte guiado por transcripción, FunASR, audio y UI Gradio. Proveedores LLM separables. | tests/ cubre arranque e integraciones. | Pospuesto. Antes de instalar otro ASR se necesita una comparación anotada de habla colombiana. |
| [autoclipper 6d02eb9](https://github.com/VadlapatiKarthik/autoclipper/tree/6d02eb9/backend/app/services) · sin licencia raíz identificada | Servicios Twitch/YouTube, Celery, yt-dlp y FFmpeg. Incluye una ruta de subida. | Sin suite identificada. | Descartado para integración. Permiso de redistribución indeterminado y poco aporte específico a Kick. |
| [lxgic-clipper bd9ec9b](https://github.com/lxgicstudios/lxgic-clipper/tree/bd9ec9b/scripts) · MIT | Scripts shell, captura mediante yt-dlp/FFmpeg, análisis de audio, transcripción opcional y publicación. Kick depende del extractor genérico. | Sin suite identificada. | Descartado. La cola persistente y la revisión local cubren necesidades que los scripts no verifican. |
| [peakcut 599da67](https://github.com/sennju/peakcut/blob/599da67/studio/live.py) · MIT | Flujo de segmentos muy similar a Peaksnip, chat IRC de Twitch, servidor FastAPI y dependencias de audio. | Suite de almacenamiento, carga, permisos y herramientas. | Descartado como segundo motor. La arquitectura observada solapa la ya estudiada en Peaksnip. |

## Kick y entrada autorizada

`kick.py --intervalo 60` ya consulta el canal Westcol en la API oficial y registra cada inicio. Requiere KICK_ACCESS_TOKEN o KICK_CLIENT_ID y KICK_CLIENT_SECRET. La detección comunica la presencia del directo. La entrega de vídeo requiere una fuente independiente autorizada por el titular, por ejemplo una salida del codificador, un FIFO local o una grabación. El experimento no tiene credenciales ni una señal real del canal.

Para eventos de producción, la app necesita una suscripción autorizada a chat.message.sent v1 con alcance events:subscribe y un receptor HTTPS que valide las firmas de Kick antes de entregar los eventos. livestream.status.updated permite recibir cambios de estado. En esta ronda se implementó la entrada local del evento verificado. El registro de suscripciones, la recepción HTTPS y la conexión al codificador del canal quedan pendientes. [Eventos](https://github.com/KickEngineering/KickDevDocs/blob/fcbf093/events/event-types.md) · [Verificación](https://github.com/KickEngineering/KickDevDocs/blob/fcbf093/events/webhook-security.md)

El productor escribe MP4 independientes de idéntico formato y un JSON por segmento (00000000.mp4 / 00000000.json y sucesivos). Publica el JSON por rename después de cerrar el MP4. Puede incluir `{"chat":[{"id":"demo","segundo":1.2,"texto":"😂"}]}`. El segundo es relativo al segmento. También admite `kick_chat` como lista de cuerpos oficiales ya verificados y `inicio_utc` como hora del primer fotograma con zona. El receptor filtra el canal y alinea created_at con ese reloj. El marcador final `{"segmentos":N}` se llama fin.json. Un productor en directo puede añadir entregas mientras corre el consumidor.

vivo.py procesa en orden, espera el segmento ausente y conserva la posición en SQLite. Un solo consumidor por sesión mantiene el bloqueo. La ventana de contexto espera suficiente vídeo y chat futuro antes de cerrar el candidato. La reacción se atribuye a la hora del mensaje menos el retraso configurado. Cuenta mensajes únicos y símbolos emoji/emotes por ventana. Familias y secuencias de emoji pueden contabilizar varios símbolos. Un pico que alcanza el mínimo centra el corte; en caso contrario usa el mejor intervalo del selector audiovisual del segmento. La puntuación mostrada es la audiovisual. No se conserva el texto del chat en SQLite. Los límites absolutos y el solapamiento deduplican propuestas. Cada segmento origina como máximo una propuesta. Un remate semántico o una segunda escena en el mismo segmento pueden pasar inadvertidos.

El búfer conserva los segundos configurados y cualquier segmento aún necesario para contexto. El límite es temporal y redondea a segmentos completos. Los candidatos y SQLite son persistentes. `--consumir` borra MP4 y JSON de una **cola de entrega dedicada** después de copiarlos y registrarlos. Sin ese argumento, la entrada sigue siendo propiedad del productor. Tras un reinicio, reutiliza la misma sesión, cola y base. Un hueco espera reenvío con el mismo número. Una discontinuidad real de reloj o de formato requiere una nueva sesión. El emisor de ejemplo exige una carpeta nueva por captura; la reconexión del transporte remoto corresponde al productor.

### Prueba local

Desde la raíz del proyecto con su entorno Python habitual:

```sh
git fetch origin experiment/external-engines
git switch experiment/external-engines
python -m unittest -v test_motores
mkdir -p private
python emitir_segmentos.py /ruta/autorizada/directo.mp4 private/entrada-demo --segmento 10
python vivo.py --entrada private/entrada-demo --datos private/revision-demo --sesion demo \
  --antes 12 --despues 8 --retraso 4 --retencion 120 --seguir
python clips.py --datos private/revision-demo revisar
```

Se puede iniciar el consumidor antes del productor. Para reproducir chat sincronizado añade `--chat /ruta/privada/chat.json` al **emisor** con una lista de id, segundo absoluto desde el inicio del medio y texto. En una biblioteca nueva el panel recibe propuestas pendientes de aprobación.

## Comparación reproducible sobre la biblioteca

El comparador abre SQLite en modo lectura y verifica el SHA-256 del medio antes de lanzar los motores sobre la misma copia. La primera orden de comparación selecciona las referencias con análisis histórico v1. La segunda recorre hasta 257 vídeos por SHA. Usa el intérprete del proyecto para comparar y otro entorno exclusivamente para PySceneDetect. Se necesitan los ZIP originales en sus rutas de importación o rutas reasignadas mediante respaldo.py.

```sh
python -m venv private/scene-env
private/scene-env/bin/python -m pip install -r deploy/requirements-scenedetect-linux.txt
DB=biblioteca_originales
SCENE=private/scene-env/bin/python
python comparar_motores.py --datos "$DB" --previos --muestra 9 --python-scene "$SCENE" > private/escenas-9.jsonl
python comparar_motores.py --datos "$DB" --muestra 257 --python-scene "$SCENE" > private/escenas-257.jsonl
```

Para comparar calidad añade `--anotaciones /ruta/privada/cortes.json` en la misma invocación. Formato JSON de SHA completo a lista de segundos. Incluye una lista vacía únicamente si alguien revisó el vídeo completo y encontró cero cortes. Un SHA ausente produce calidad null. Los TP, FP y FN usan emparejamiento uno a uno con tolerancia de 0,5 s.

Cada fila JSONL incluye tiempos de detección, tiempo de reloj, segundos CPU de usuario y sistema y máximo RSS en KiB observado por wait4 en Linux (máximo individual, sin sumar memoria concurrente). El coste incluye arranque, imports y decodificación. Excluye extracción del ZIP común a los motores. Los tres detectores propios comparten una sola medición de la tubería AV completa, incluida actividad audiovisual y validación geométrica. Cada detector externo se mide en su propio proceso. Es una comparación de coste de ejecución de estos flujos. Para comparar velocidad intrínseca de algoritmos habría que igualar las operaciones adicionales y repetir con orden alternado. Todos los flujos medidos funcionan en CPU local y sin APIs de pago.

En una referencia sintética con cambio visual a los 2 s, los cinco detectores devolvieron 2,0 s. Se midieron **4,13 s** para el flujo propio conjunto, **0,66 s** para ContentDetector y **1,03 s** para AdaptiveDetector. Es una ejecución de prueba.

En las nueve referencias reales, los recuentos comunicados fueron **0 / 5 / 4 / 4 / 4** (fijo, adaptativo, geométrico, ContentDetector y AdaptiveDetector). Geométrico y AdaptiveDetector coincidieron en cuatro instantes. ContentDetector añadió 78,87 s en 045b7c9f y omitió 16,70 s en 0a111725 respecto a esos cuatro. La anotación humana de estos dos desacuerdos y de los intervalos sin avisos permitirá decidir si cambiar de detector. Esta sesión carecía de esos nueve MP4.
