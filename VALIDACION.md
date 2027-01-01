# Validación local con las referencias de Westcol

Ejecuta los comandos desde la raíz del repositorio. La biblioteca necesita acceso de lectura a los ZIP en sus rutas importadas. Todo lo que se genera en `private/` es privado e incluye vídeos de revisión. El servidor de ejemplos escucha en loopback.

## 1. Conservar la prueba anterior

```bash
git switch main
git pull --ff-only origin main
python -m pip install -r requirements.txt
python -m unittest -v
DB=biblioteca_originales
OUT=private/validacion
mkdir -p "$OUT"
python importar.py --datos "$DB" --revincular --esperados 257
python referencias.py --datos "$DB" --comunidad
python referencias.py --datos "$DB" --comparar-escenas
python revision_escenas.py --datos "$DB" --solo-v1 --limite 257 --preparar "$OUT/inicial"
python -m http.server 3913 --bind 127.0.0.1 --directory "$OUT/inicial"
```

Abre http://127.0.0.1:3913 en el mismo equipo. En la base descrita por Dot, `--solo-v1` recupera las nueve referencias anteriores, incluidas las que tuvieron cero detecciones. El cuaderno muestra el vídeo completo, los dos fotogramas alrededor de cada aviso y una sugerencia geométrica. Marca cada corte real y cualquier omisión a su segundo exacto. Etiqueta también cámara, zoom, movimiento de protagonista o reacción grupal cuando corresponda. Dos marcas del mismo instante pueden representar fenómenos distintos. Los fotogramas anterior y posterior distan 0,12 s; los controles del reproductor permiten avanzar o retroceder 0,1 s en cualquier punto.

Marca «Revisé el vídeo completo» solo tras ver toda su duración. Descarga las anotaciones y guarda el archivo como `private/validacion/anotaciones.json`. El borrador del navegador facilita retomar la tarea en ese navegador; el JSON es la copia portable. En otra terminal, desde el repo:

```bash
DB=biblioteca_originales
OUT=private/validacion
python revision_escenas.py --datos "$DB" --evaluar "$OUT/anotaciones.json" --geometria "$OUT/inicial/geometria.json"
```

Se evalúan tres variantes sobre los mismos vídeos completados. La primera usa un umbral fijo y la segunda usa el adaptativo anterior. La tercera descarta avisos adaptativos cuando hay indicios geométricos de zoom, traslación de cámara o movimiento local con fondo estable; conserva los inciertos. La correspondencia con anotaciones es uno a uno con tolerancia de ±0,5 s. La salida da verdaderos positivos, falsas alarmas, omisiones, precisión, exhaustividad y F1 microagregados. Un denominador cero se indica como null.

## 2. Ampliar la evaluación y exportar las 257 referencias

```bash
python referencias.py --datos "$DB"
python revision_escenas.py --datos "$DB" --particion desarrollo --limite 25 --preparar "$OUT/desarrollo"
python revision_escenas.py --datos "$DB" --particion reserva --limite 25 --ciega --preparar "$OUT/reserva"
python informe.py --datos "$DB" --anotaciones "$OUT/anotaciones.json" --salida "$OUT/informe"
```

Sirve cada cuaderno con `python -m http.server 3913 --bind 127.0.0.1 --directory "$OUT/reserva"` (detén primero el servidor anterior). Guarda archivos de anotación distintos por partición y evalúa cada uno contra su geometria.json. La reserva por hash representa aproximadamente un quinto del corpus, sin entrenar parámetros. Aparta también las reediciones de una misma escena o VOD en un solo conjunto antes de sacar conclusiones. Mantén la reserva ciega hasta fijar el detector. No hay una medición de F1 real sin anotaciones humanas.

El informe exporta una fila por SHA-256 a referencias.csv y referencias.json, y las medianas y coberturas a resumen.json. Usa la duración y el ritmo del análisis visual disponible, y distingue métricas ausentes de cero. Las métricas sociales proceden de una misma instantánea seleccionada de forma determinista por disponibilidad de vistas y completitud. Las tasas son por 1.000 vistas. El rendimiento relativo divide vistas por mediana de su cuenta y franja de edad (0–7, 8–30, 31–90 o más de 90 días) cuando hay al menos tres observaciones. Guarda nombre de documento y clave para contrastar los campos con los JSON originales. Si faltan fechas de captura o campos reconocidos, aparecerán nulos. Las reacciones grupales son conteos humanos de los vídeos revisados; las categorías automáticas son coincidencias léxicas con el habla.

Para ampliar cobertura OCR y transcripción donde haya modelo CPU y Tesseract español, usa estos comandos indicando la carpeta real del modelo. El primero limita las etapas nuevas a nueve referencias; omite `--muestra 9` cuando decidas cubrir el resto.

```bash
MODEL=/ruta/al/modelo-local
python -m pip install -r deploy/requirements-asr.txt
python referencias.py --datos "$DB" --modelo "$MODEL" --ocr --lang spa --paso 1 --muestra 9
python informe.py --datos "$DB" --asr "v1:$(realpath "$MODEL")" --roles "v1:spa:1:v1:$(realpath "$MODEL")" --anotaciones "$OUT/anotaciones.json" --salida "$OUT/informe"
```

Sin argumentos de configuración el informe usa una etapa si hay una única variante disponible para ese vídeo. Los campos ambiguos permanecen vacíos. «Texto superior» y «subtítulo» son inferencias por posición, repetición y coincidencia temporal con ASR.

## 3. Selector, edición y revisión

```bash
cp categorias.json "$OUT/categorias.json"
export CLIP_CATEGORIES="$(realpath "$OUT/categorias.json")"
VOD=/ruta/a/una/grabacion-autorizada.mp4
python referencias.py --modelo "$MODEL" --transcribir-vod "$VOD"
python clips.py --datos "$DB" analizar "$VOD" --contexto --cantidad 5
python clips.py --datos "$DB" revisar --puerto 3000
```

Si existe el JSON de conversación del VOD, reutilízalo y omite la transcripción. Abre http://127.0.0.1:3000. Comprueba las señales, categorías y motivo de selección de cada candidato. Modifica la configuración de categorías en tu copia del JSON. La cuota inicial de exploración es el 20 % del lote, redondeado al entero más próximo. Se eligen ventanas alternativas reproducibles que superen el umbral y no se solapen. Si no hay alternativas suficientes se conserva la selección base completa. Un lote de cinco puede aportar un candidato experimental. El porcentaje se aplica en la próxima selección, sin modificar decisiones previas.

En «Editar copia», ajusta los segundos de entrada y salida, el texto superior y los subtítulos (un intervalo por línea). Elige 720 × 1280 o 1080 × 1920 y encuadre de grupo, seguimiento o posición manual. La aplicación renderiza una versión pendiente; reprodúcela antes de aprobar y descargar. H.264 conserva audio AAC si la fuente tiene audio. Revisar una versión nueva vuelve al candidato fuente para evitar quemar dos títulos encima. Para ediciones anteriores sin receta conserva el mejor material disponible. El seguimiento interpola centros de caras frontales muestreadas; ante varias caras o una detección insuficiente conserva el plano entero. Valida en particular cámaras con invitados y cambios de hablante.

Prueba «Consultar referencias y estadísticas» y abre el historial después de aprobar o descartar con una nota. Para probar la pausa abre otra terminal con un VOD autorizado en la convención de entrada ya documentada:

```bash
python kick.py --datos biblioteca_originales --autorizados autorizados --solo-local
```

El panel y el worker deben apuntar a la misma biblioteca. La pausa es cooperativa en los puntos de control del worker, incluidos bloques de hasta cinco minutos de vídeo. Un render ya iniciado puede terminar antes de la pausa. El panel permite continuar y muestra progreso, resultados y errores del worker. El comando interactivo clips.py analizar y el análisis de referencias tienen su propio ciclo de ejecución.
