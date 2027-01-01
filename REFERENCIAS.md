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
