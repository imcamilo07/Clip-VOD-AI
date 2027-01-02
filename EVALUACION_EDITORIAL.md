# Evaluación editorial y entrega manual

## Primera revisión humana

Camilo revisó nueve vídeos completos. La etiqueta objetivo es una discontinuidad temporal de edición. Un cambio de encuadre que conserva la acción cuenta como reencuadre. Se consignaron dos cortes aproximados en una misma referencia, en 61 y 130 s. Los resultados comunicados por el equipo con tolerancia de **±1 s** fueron:

| Detector | Aciertos | Falsas alarmas | Omisiones |
|---|---:|---:|---:|
| Fijo propio | 0 | 0 | 2 |
| Adaptativo propio | 2 | 3 | 0 |
| Geométrico propio | 2 | 2 | 0 |
| PySceneDetect ContentDetector | 2 | 2 | 0 |
| PySceneDetect AdaptiveDetector | 2 | 2 | 0 |

Hay un solo vídeo positivo. La igualdad en el número de errores tampoco garantiza que los detectores hayan señalado los mismos momentos. El siguiente contraste debe incluir vídeos nuevos con cortes y escenas continuas. Esta ronda conserva la configuración de los detectores.

## Reproducir la evaluación sin decodificar vídeo

Desde la raíz del proyecto y con el Python del proyecto activo:

```sh
git fetch origin
git switch experiment/external-engines
git pull --ff-only origin experiment/external-engines
python -m unittest -q
mkdir -p private
DB=biblioteca_originales
python anotacion.py --datos "$DB" --importar evaluacion_camilo.json --cortes private/cortes-camilo.json
python comparar_motores.py --reevaluar private/escenas-9.jsonl \
  --anotaciones private/cortes-camilo.json --tolerancia 1
```

El JSONL es la salida del comparador de la ronda anterior. Si falta, regénéralo con el comando de nueve muestras de [la guía experimental](EXTERNAL_TECHNOLOGIES.md). Comprueba que cada detector informe nueve vídeos. El programa indica la cobertura efectivamente encontrada. Para futuros dictados copia el esquema de evaluacion_camilo.json. Los dictados nuevos y las anotaciones personales pueden guardarse en private/. Cada prefijo debe identificar exactamente un vídeo de la biblioteca. La reimportación sustituye la última revisión de ese contenido. Los vídeos incompletos se guardan con revisado=false y se excluyen del cálculo. Un evento sin instante solo es admisible para observaciones distintas del corte temporal. En los eventos de zoom y giro se usó el punto medio del intervalo dictado.

## Movimiento y formato

```sh
python anotacion.py --datos "$DB" --importar evaluacion_camilo.json --indexar-formatos
python anotacion.py --datos "$DB" --video /ruta/autorizada/muestra.mp4
```

El diagnóstico visual muestrea aproximadamente cuatro fotogramas por segundo, busca correspondencias geométricas y cambios de dirección del desplazamiento global. Emite posibles zooms, vibraciones, desplazamientos de cámara, movimiento local del sujeto y discontinuidades visuales. Un salto de imagen conserva la hipótesis conjunta corte/reencuadre hasta que una persona evalúe la continuidad. Movimiento local también puede corresponder a un objeto. Los planos cortos, el desenfoque y fondos con pocos detalles limitan estas hipótesis.

El formato admite setup, IRL, vehículo, pantalla dividida e indeterminado. Se guarda el formato revisado aparte de la sugerencia por palabras del dictado. La cámara fija por sí sola deja el formato indeterminado. El diagnóstico busca un separador estable vertical u horizontal y, con --datos, compara color y textura de cinco fotogramas con referencias de formato revisado. Excluye el mismo SHA, exige coincidencia de los dos vecinos más próximos y distancia suficiente respecto de otro formato. La ausencia de ejemplos de setup y la escasez de otros formatos en los nueve vídeos limitan el reconocimiento. La salida incluye los vecinos para comprobar por qué se sugirió una clase. Estas hipótesis son independientes de la puntuación de interés del selector.

## Aprendizaje y exploración

```sh
python referencias.py --datos "$DB" --comunidad
python aprendizaje.py --datos "$DB"
# Cuando existan métricas de publicaciones reales en la biblioteca de revisión:
python aprendizaje.py --datos "$DB" --resultados private/resultados.json
```

Ejemplo de estructura (sustituye los valores por datos reales y el ID de la versión publicada):
```json
[{"cuenta":"cuenta-propia","post":"id-plataforma","clip":12,"dias":7,"vistas":2400,"comentarios":17,"retencion":0.43}]
```

Retención es la fracción que terminó el vídeo, entre cero y uno. Omite el campo cuando falte. Para cada publicación se usa la observación más tardía disponible. Las propias se comparan por cuenta y días exactos de exposición. Las referencias se comparan por cuenta y franja de antigüedad. Se utilizan vistas, comentarios por mil vistas y tasa de finalización cuando corresponda. Una métrica requiere tres valores con mediana positiva en la cohorte y tres contribuciones de la categoría. El modelo guarda por categoría ese soporte y un bono máximo de 0,05. Recalcular con la misma entrada es idempotente. Las categorías de referencias necesitan transcripción analizada. Las de publicaciones se recuperan de la evidencia de la versión o su antecesora. Conviene usar la misma biblioteca para referencias, selección y resultados.

El bono ordena ventanas con conversación. Los rechazos y preferencias del panel quedan en el historial personal y no intervienen en este cálculo. Una categoría sin estadísticas conserva su puntuación base. El panel mantiene 20 % de exploración inicial, configurable de 0 a 100. En lotes de varios candidatos se redondea la cuota. Para selecciones individuales se decide por una semilla derivada de la fuente, reproducible al reintentar. La cuota efectiva depende de que haya ventanas alternativas válidas sin solapamiento. Para decidir si el bono aporta valor, contrasta nuevas publicaciones por cuenta y horizonte, distinguiendo propuestas exploratorias y ordinarias.

Los títulos superiores priorizan intervenciones del corte con vocabulario presente en comentarios de al menos dos referencias y, en caso de empate, la risa y el remate posterior. Se sugiere una frase breve basada en lo dicho. El humor colombiano y la fidelidad de la transcripción requieren revisión antes de publicar.

## VOD y directo autorizados

```sh
MODEL=/ruta/al/modelo-Whisper-CTranslate2-multilingue
CLIP_WHISPER_MODEL="$MODEL" python kick.py --solo-local --datos "$DB" --autorizados /ruta/autorizados
python vivo.py --datos "$DB" --sesion prueba-voz --entrada /ruta/cola --seguir --modelo "$MODEL"
```

El primer comando procesa entradas nuevas con el convenio UUID de kick.py. Si existe un sidecar ASR válido se utiliza en primer lugar. Con un modelo disponible, el worker transcribe en español en CPU y guarda las intervenciones por SHA y ruta de modelo. Los VOD ya completados conservan la deduplicación. Para comparar versiones de selección sobre una grabación procesada usa otra biblioteca de prueba. En el directo, el manifiesto puede aportar voz como lista de start, end y text relativos al segmento. Si falta voz, --modelo activa la transcripción de segmentos con audio. La propuesta final obtiene sus subtítulos y texto del intervalo seleccionado después de compensar el retraso del chat. Frases partidas entre dos segmentos pueden transcribirse de forma incompleta. La prueba de transporte sigue siendo local. Una sesión real requiere fuente audiovisual autorizada y, para chat oficial, receptor de eventos verificados.

## Paquete para TikTok

```sh
python clips.py --datos "$DB" revisar
# Sustituir 12 por el ID de la versión aprobada
python paquete.py --datos "$DB" --clip 12 --salida private/tiktok-12
```

La carpeta de salida debe ser nueva. Incluye clip.mp4, portada.jpg, publicacion.json y texto.txt. Un candidato base se compone en vertical 720×1280 conservando el plano completo, con título sugerido y subtítulos completos dentro del corte cuando hay evidencia. Una copia editada aprobada se entrega con sus bytes y formato aprobados. La portada se extrae del vídeo terminado. Los hashtags de nombres provienen de la conversación o del título. Revisa el paquete antes de subirlo manualmente. La herramienta solo escribe archivos locales.
