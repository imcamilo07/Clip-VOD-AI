# Orden de trabajo

1. **Conservar el proyecto.** Mantener los commits pequeños en GitHub; versiones de datos, grabaciones y secretos se almacenan aparte.
2. **Validar el primer lote en VM.** Seguir GOOGLE_CLOUD.md, hacer una prueba local sin Kick, reiniciar a mitad de un trabajo y comprobar progreso, consumo de disco y decisiones conservadas.
3. **Conectar el canal real.** Validar el token con Westcol en línea y fuera de línea. Confirmar una entrega autorizada de segmentos o VOD y documentar su cobertura. Medir huecos de sondeo y de segmentos. Un fallo HTTP no es evidencia de ausencia de grabaciones.
4. **Evaluar los avisos reales.** Dot confirmó la cobertura de 257/257 para ambas bibliotecas. Anotar las nueve referencias completas, explicar las cinco detecciones y buscar cortes omitidos. Aplicar VALIDACION.md a una muestra nueva de desarrollo y a una reserva ciega. Conservar las etiquetas, el método de partición y la revisión de versiones del mismo momento.
5. **Evaluar el selector.** Anotar manualmente los momentos del VOD. Medir cobertura y precisión temporal, revisar aciertos sin sonido fuerte, cortes prematuros y candidatos redundantes. Incorporar transcripción en español, pistas de hablantes, energía vocal y chat autorizado con tiempos.
6. **Editor contextual.** Comparar plano grupal con recorte individual, revisar subtítulos, textos superiores y duración del remate. Validar con el operador antes de activar reglas automáticas.
7. **Aprendizaje y publicación.** Usar decisiones históricas y métricas por cuenta y antigüedad. Calibrar el umbral en directos separados y añadir publicación mediante cuentas autorizadas, con reintentos idempotentes y registros por plataforma.

8. **Validar el flujo editorial.** Medir cobertura de métricas sociales y OCR por cuenta, comprobar casos ausentes, revisar seguimiento de cara única frente a plano grupal y comparar aceptación y ajustes de candidatos experimentales antes de recalibrar la cuota.
