# Validación de metadatos, lotes y simulación en Linux

Ejecutar desde la raíz del repositorio en el entorno Python del proyecto. La prueba de lotes usa afinidad Linux y las exclusiones mutuas usan flock. En Codex se comprobó Debian GNU/Linux 13 x86_64 con tres CPU permitidas. No se necesita una VM para estos pasos.

## 1. Proteger la biblioteca y validar las 257 referencias sin decodificar vídeo

```bash
git switch main
git pull --ff-only origin main
DB=biblioteca_originales
OUT=private/validacion-metadata
mkdir -p "$OUT"
python respaldo.py --datos "$DB" --exportar "$OUT/antes.sqlite"
python informe.py --datos "$DB" --solo-metadatos --salida "$OUT"
python referencias.py --datos "$DB" --comunidad
python estudio.py --datos "$DB" --salida "$OUT"
python - "$OUT" <<'PY'
import json, sys
from pathlib import Path
p=Path(sys.argv[1])
rows=json.loads((p/"referencias.json").read_text())
print("Vídeos:",len(rows))
print("Con edad:",sum(r["edad_dias"] is not None for r in rows))
print("Con comparación relativa:",sum(r["vistas_sobre_mediana"] is not None for r in rows))
PY
```

La referencia experimental comunicada por el otro chat es 257 / 121 / 72. Si el recuento difiere, contrasta documento y registro de las filas con valor ausente antes de cambiar las cohortes. El código prioriza segundos/86.400, días explícitos, diferencia entre fechas compatibles y antigüedad textual con unidad reconocible. Una fecha local sin zona solo se resta de otra fecha local sin zona. Una tasa requiere denominador válido. Un porcentaje de interacción no se usa como si fuera un recuento.

referencias.json y referencias.csv contienen las filas por vídeo. estudio.json y estudio.csv contienen medianas con tamaño del grupo, valores válidos y ausentes por métrica. Comparan duración, cuenta, estado de recuperación de comentarios y rendimiento por encima/por debajo de la mediana de la misma cuenta y franja de antigüedad (mínimo tres observaciones). Vistas por hora representa una media acumulada desde la publicación; una trayectoria temporal requiere varias mediciones fechadas. Las diferencias son descriptivas.

conocimiento.json y conocimiento.csv reúnen términos, frases de dos/tres palabras presentes en al menos dos vídeos, apodos y menciones conjuntas. Conservan SHA de evidencia, estado y revisión. Para editar, guarda en revisiones.json una lista con solo las fichas que quieras modificar. Ejemplo de formato:
```json
[{"termino":"expresión de ejemplo","tipo":"posible broma interna","estado":"pendiente","nota":"Contrastar con dos escenas completas"}]
```
```bash
python estudio.py --datos "$DB" --salida "$OUT" --revisiones "$OUT/revisiones.json"
```
Una aparición verificada exige referencia existente y segundo observado. Los comentarios aportan menciones e hipótesis; la revisión de la escena la hace una persona.

## 2. Copiar y restaurar fuera de un entorno temporal

```bash
python respaldo.py --datos "$DB" --exportar "$OUT/despues.sqlite"
python respaldo.py --datos private/restaurada --restaurar "$OUT/despues.sqlite"
python informe.py --datos private/restaurada --solo-metadatos --salida private/control
cmp "$OUT/referencias.json" private/control/referencias.json
```

Los destinos deben ser nuevos. La copia usa la API de backup de SQLite, verifica integridad y conserva tablas, vínculos, análisis, revisiones, estado de lotes y decisiones. **Guarda el archivo SQLite en almacenamiento privado que sobreviva a la sesión.** Guardarlo dentro del mismo directorio temporal solo protege mientras exista ese directorio. Conserva también los doce ZIP o carpetas fuente y, si corresponden, candidatos MP4 y directorios entregas. La copia de SQLite por sí sola permite regenerar informes y conocimiento; decodificar vídeo requiere los originales.

Si al restaurar cambian las rutas, crea un JSON con las rutas absolutas anteriores como claves y las nuevas como valores, por ejemplo `{"/anterior/uno.zip":"/nueva/uno.zip"}`. Ejecuta `python respaldo.py --datos private/restaurada-nueva --restaurar "$OUT/despues.sqlite" --mapa "$OUT/rutas.json"`. La restauración actualiza atómicamente el origen en las tres tablas de referencias. La lectura posterior comprueba el hash del vídeo. Las rutas de entradas del worker y de modelos de ASR son independientes de ese mapa.

## 3. Medir antes de ejecutar las 257 referencias

```bash
python lotes.py --datos "$DB" --etapas av --cpu 2 --procesos 2 --lote 3
python lotes.py --datos "$DB" --etapas av --cpu 2 --procesos 2 --estimar
python lotes.py --datos "$DB" --etapas ocr --lang spa --paso 2 --cpu 2 --procesos 1 --lote 3
# Sustituir por un modelo CTranslate2 multilingüe local
MODEL=/ruta/al/modelo
python lotes.py --datos "$DB" --etapas asr --modelo "$MODEL" --cpu 2 --procesos 1 --lote 3
```

Repite cada comando de lote para avanzar. Para cubrir todos los pendientes de la etapa en una invocación usa `--lote 257`. El límite se aplica a vídeos, la afinidad a todo el conjunto de procesos y sus hijos. Usa `--cpu 1 --procesos 1` si solo hay una CPU permitida. Se pueden combinar etapas con `--etapas av ocr asr`. Cada resultado se confirma por (hash, etapa, configuración). Un corte puede repetir la etapa en curso; las terminadas se reutilizan, también si proceden del analizador anterior. Un fallo se registra y deja el vídeo pendiente para reintento. Flock serializa los lanzamientos de lotes.py sobre la misma biblioteca.

batch_log conserva tiempos por tarea, bytes de fuente y resultado, error, CPU y número de procesos. La salida muestra el tamaño actual de clips.sqlite y estimaciones basadas en la media de éxitos de esa etapa con idéntica configuración y límites. El tiempo estimado suma segundos de trabajo; el tiempo de reloj depende de la concurrencia, la duración de los vídeos y el disco. El tamaño previsto de resultados excluye MP4, temporales, índices y copias. Si no hay mediciones aparece null. Para combinar OCR y ASR ya persistidos en etiquetas editoriales de subtítulos, ejecuta el flujo de roles de VALIDACION.md con el mismo modelo, idioma y paso.

## 4. Validar el remate en la frontera del segundo 60

```bash
python -m unittest -v test_sesion_local.SesionLocal.test_frontera_60_cli
python -m unittest -v test_sesion_local.SesionLocal.test_simulacion
```

La primera prueba crea localmente un vídeo de 72 segundos a 8 fps y una transcripción de prueba con planteamiento de 48 a 60 y remate de 60 a 68. Invoca el CLI con segmentos de 60, duración base de 12 y una sola entrega, reanuda con los mismos parámetros sin el límite y vuelve a ejecutarlo. Comprueba un candidato activo 48–60 al principio y uno solo 48–68 para esa escena al final, dos intervenciones, duración del MP4 y visibilidad en el panel. Los otros candidatos pertenecen a momentos anteriores. La versión parcial se archiva con un enlace a la nueva para conservar decisiones y ediciones previas.

La segunda prueba inyecta una interrupción tras preparar un candidato y antes de confirmar su registro, reintenta, comprueba la deduplicación y edita y aprueba una versión vertical mediante HTTP local. La aprobación automática del test se realiza exclusivamente en su biblioteca temporal de prueba.

Para simular con otro vídeo autorizado:
```bash
VOD=/ruta/al/video-autorizado.mp4
SIM=private/simulacion
# Opcional si aún no existe el JSON de conversación:
# python referencias.py --modelo "$MODEL" --transcribir-vod "$VOD"
python simular.py "$VOD" --datos "$SIM" --segmento 60 --duracion 12 --max-entregas 1
python simular.py "$VOD" --datos "$SIM" --segmento 60 --duracion 12
python clips.py --datos "$SIM" revisar
```

El simulador entrega fragmentos ya cerrados y analiza el actual junto con el anterior. Solo usa intervenciones terminadas dentro del tiempo entregado. Se permite completar una propuesta de frontera con habla contigua en el siguiente segmento, con una tolerancia de un segundo y una extensión máxima de la duración base; también se acepta una nueva propuesta que contiene y prolonga la parcial. Las propuestas que solo se solapan se siguen deduplicando. Esta regla protege la continuidad temporal. Validar el significado del remate, o reacciones silenciosas que no propone el selector audiovisual, requiere revisión humana. Es una simulación de llegada progresiva, sin conexión en vivo a Kick.

## Resultados de referencia

Dot verificó con datos reales 257 contenidos, 286 documentos, 536 vínculos, 1.204 comentarios únicos y 1.743 términos. En nueve vídeos reales los avisos fueron 0 fijo, 5 adaptativo y 4 con filtro geométrico. El aviso 00e7a4b3 a 0,10 s se descartó como posible movimiento local. La etiqueta verdadera y las métricas de acierto siguen pendientes de anotación humana. El detector predeterminado se conserva.
