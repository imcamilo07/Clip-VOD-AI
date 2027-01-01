# Referencias, OCR y conversación

## Una biblioteca para todas las tandas

Guarda los ZIP privados en un disco persistente y conserva sus rutas. Repite el primer comando con cada entrega nueva, apuntando siempre al mismo directorio de datos. Usa `--esperados 257` solo al incorporar la última tanda. El recuento corresponde a contenidos byte a byte; otra codificación de la misma publicación puede tener otro hash. Reimportar el mismo origen refresca sus filas en una transacción y conserva los demás orígenes. El importador enlaza cada alias al mismo análisis sin modificar los ZIP originales.

```sh
python importar.py --datos biblioteca /ruta/privada/tanda1/*.zip
python referencias.py --datos biblioteca --muestra 9
```

Los recuentos comunicados desde la otra sesión son 257 vídeos y un documento para el consolidado; 257 y 286 para los doce ZIP. Son dos presentaciones del corpus. Para contrastar los 286 documentos, importa los originales en una biblioteca independiente del consolidado.

Los datos completos quedan en reference_documents. En reference_links cada fila identifica origen, miembro, registro, evidencia y contenido JSON conservado con sus estadísticas y comentarios originales. Se reconocen nombres contiguos (incluidos sufijos .comments, .comentarios, .stats, .metadata), rutas explícitas, SHA-256 e IDs de publicación presentes en nombres de vídeo. Un manifiesto puede ser una lista o un diccionario con una colección videos, records, items, referencias, references, entries o publicaciones. Los conflictos y formatos desconocidos quedan para revisión. Se preservan listas vacías, valores null y campos ausentes. Para inspeccionar en privado:

```sql
SELECT source, member, record_key, evidence FROM reference_links WHERE digest IS NULL;
SELECT member, record_key, record_json FROM reference_links WHERE digest = ?;
SELECT framing, COUNT(*), AVG(duration), AVG(cuts_per_minute) FROM reference_patterns GROUP BY framing;
```

## Etapas y coste

Con la instalación Ubuntu usa `/opt/clipvod/venv/bin/python /opt/clipvod/referencias.py --datos /var/lib/clipvod/biblioteca` como usuario clipvod. Para importar usa ese mismo intérprete y usuario con importar.py. Asegura lectura de los ZIP para el usuario del servicio. Trabaja con un vídeo temporal a la vez y comprueba su hash. En el muestreo se alternan los archivos de origen disponibles; la muestra aborda procedencias, sin pretender equilibrio por audiencia o protagonista. Omitir `--muestra` recorre los pendientes. SQLite confirma cada etapa terminada por hash y configuración. Para conservar una configuración de ASR distinta usa una carpeta de modelo nueva.

- **Audiovisual.** Duración, dimensiones orientadas, formato, cambios visuales con tiempos, cortes/minuto y picos de movimiento o energía sonora. Un pico tardío sirve para proponer un remate a revisión. La escala de plano, las caras, el sarcasmo y el significado del remate requieren evaluación adicional.
- **OCR opcional.** En Ubuntu instala `sudo apt-get install tesseract-ocr tesseract-ocr-spa`. Añade `--ocr --lang spa --paso 2` al comando. Guarda por segundo muestreado y tercio aproximado de la imagen; la zona inferior puede contener subtítulos u otros rótulos. Las sobreimpresiones breves pueden caer entre muestras.
- **ASR opcional.** Instala `faster-whisper==1.2.1` en el entorno virtual y proporciona una carpeta de modelo multilingüe en formato CTranslate2 (por ejemplo la conversión de Whisper small). Usa `--modelo /ruta/al/modelo`. El análisis es local en CPU int8, en español, y guarda texto e intervalos en observations. No identifica interlocutores. No se conecta a una API de pago.
- **Selector contextual.** Para un VOD nuevo ejecuta `python referencias.py --modelo /ruta/al/modelo --transcribir-vod directo.mp4` antes de entregarlo al worker. Esto crea directo.asr.json. También acepta un JSON de segmentos ya disponible con start, end (segundos desde el comienzo) y text. Ejecuta `python clips.py --datos biblioteca analizar directo.mp4 --contexto` o configura CLIP_CONTEXT=1 en el worker. Usa la mediana de duración de las referencias analizadas (3–90 s) y desplaza hasta cuatro segundos los límites que cortarían una intervención, respetando los cortes vecinos. La puntuación de interés sigue siendo audiovisual. La transcripción debe corresponder al mismo vídeo y estar disponible desde la primera ejecución; los VOD completados conservan sus decisiones.

Las observaciones, transcripciones y textos OCR residen en la base privada. Los patrones agregados se calculan sobre referencias presentes para evitar contar dos veces una copia. Para evaluar calidad compara con intervalos humanos y mide omisiones de frases o remates silenciosos. El código registra candidatos e indicios, no una estimación de viralidad validada.

## Prueba del consolidado, calibración y comunidad

Tras actualizar desde df89729 usa las mismas bases de datos que en la prueba anterior. Ejemplo con dos bibliotecas separadas:

```sh
python importar.py --datos biblioteca_consolidada --revincular --esperados 257
python referencias.py --datos biblioteca_originales --comparar-escenas
python referencias.py --datos biblioteca_originales --comunidad
```

El primer comando reconstruye los vínculos desde SQLite sin volver a descomprimir vídeos. Cada fila de ClipVOD-v3.json conserva la clave publicación/índice y el registro completo, incluidos zip, archivo, video y datos. Un vínculo exige que el MP4 esté en el mismo origen y que su contenido coincida con el SHA-256 de la ruta declarada. La salida distingue registros vinculados y vídeos distintos cubiertos. En el consolidado real esperamos cobertura 257/257; el número de registros puede ser mayor.

El segundo comando se limita a referencias con resultados v1, muestra ambos juegos de tiempos y conserva los resultados anteriores. Antes se descartaba todo lo que no superase 0,32. Ahora cada vídeo tiene un umbral entre 0,10 y 0,32 calculado a partir de la mediana y la desviación absoluta mediana de la señal de escena. Se agrupan picos cercanos. En un ensayo de dos planos de diferente gris, el algoritmo anterior omitió el corte en 1 s y la nueva versión lo detectó. Un paneo rápido o un destello pueden dar falsos positivos. Un directo con encuadre continuo puede tener cero cortes auténticos.

Para calibrar sobre las nueve referencias, mira los vídeos y anota los cambios de plano en segundos bajo su SHA-256 completo en un JSON. Usa una lista vacía para un vídeo revisado sin cortes. Ejecuta `python referencias.py --datos biblioteca_originales --anotaciones cortes.json`. Compara aciertos, omisiones y falsas alarmas con tolerancia de medio segundo. Reserva otros vídeos para validar el ajuste.

El tercer comando actualiza community_topics y community_evidence dentro de la biblioteca privada. Conserva frecuencia, likes acumulados y referencias en las que se observó cada término, deduplicando comentarios por vídeo e ID o texto. Extrae únicamente las listas de comentarios reconocidas. Con dos o más referencias distintas un término puede contribuir a la puntuación contextual. Las coapariciones son señales editoriales, no hechos biográficos.

## Conversación, subtítulos y decisiones

Para activar ASR en Ubuntu instala las versiones de `deploy/requirements-asr.txt` en el entorno virtual. Coloca un modelo multilingüe faster-whisper en formato CTranslate2 en una carpeta local legible por clipvod (model.bin, config.json, tokenizer.json y vocabulario). La conversión pública Systran/faster-whisper-tiny sirve para probar; evalúa un modelo mayor con las voces reales antes de comparar calidad. Luego ejecuta:

```sh
python referencias.py --datos biblioteca_originales --muestra 3 --ocr --lang spa --paso 1 --modelo /ruta/modelo
```

La etapa roles contrasta palabras visibles con el habla contemporánea. Una coincidencia suficiente se marca como subtítulo probable incluso si aparece arriba. El texto superior repetido sin ese acuerdo queda como candidato a meme. Un texto ambiguo permanece sin clasificar. Ambas etapas guardan el texto original y las marcas temporales. Repetir la misma configuración reutiliza resultados.

El selector con --contexto (o CLIP_CONTEXT=1) usa el JSON temporal de conversaciones del VOD y, si existen, los temas de su base de conocimiento en la misma biblioteca. Combina actividad audiovisual (62 %), cobertura de conversación (13 %), indicios léxicos de humor (10 %), contraste de energía sonora (8 %) y vocabulario de la comunidad (7 %). Sin intervenciones aplicables conserva la puntuación audiovisual. Los pesos son iniciales; una subida de energía puede ser ruido. Los candidatos con habla reciben una propuesta de texto de plantilla que cita un fragmento y puede usar una expresión colombiana en contexto de humor. El panel muestra la propuesta sin quemarla en el vídeo.

La tabla candidate_evidence guarda las señales por candidato. La vista review_examples reúne el historial de decisiones humanas, el candidato de origen y los ajustes temporales de las copias editadas. Las tablas revisions y clips también conservan ediciones aún pendientes. Para entrenar en el futuro, elegir la última decisión por versión, separar directos entre entrenamiento y evaluación y revisar versiones con varias ediciones. Esta entrega recopila evidencia; ningún cambio de peso se aplica automáticamente.

La base incluye community_aliases (nombres y alias con procedencia en el contexto del proyecto) y community_comentions (dos nombres mencionados juntos en un comentario, con referencia al vídeo). Esta evidencia sirve para investigar bromas y dinámicas; no identifica quién aparece en pantalla.
