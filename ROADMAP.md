# Orden de trabajo

1. **Conservar el proyecto.** Mantener los commits pequeños en GitHub; versiones de datos, grabaciones y secretos se almacenan aparte.
2. **Validar el primer lote en VM.** Seguir GOOGLE_CLOUD.md, hacer una prueba local sin Kick, reiniciar a mitad de un trabajo y comprobar progreso, consumo de disco y decisiones conservadas.
3. **Conectar el canal real.** Validar el token con Westcol en línea y fuera de línea. Confirmar una entrega autorizada de segmentos o VOD y documentar su cobertura. Medir huecos de sondeo y de segmentos. Un fallo HTTP no es evidencia de ausencia de grabaciones.
4. **Validar v3.** Obtener el ZIP, comprobar 257 publicaciones frente al conteo por bytes, documentar el esquema, asociar comentarios y estadísticas por ID. Mantener originales y fechas de medición. Elegir un VOD coincidente.
5. **Evaluar el selector.** Anotar manualmente los momentos del VOD. Medir cobertura y precisión temporal, revisar aciertos sin sonido fuerte, cortes prematuros y candidatos redundantes. Incorporar transcripción en español, pistas de hablantes, energía vocal y chat autorizado con tiempos.
6. **Editor contextual.** Comparar plano grupal con recorte individual, revisar subtítulos, textos superiores y duración del remate. Validar con el operador antes de activar reglas automáticas.
7. **Aprendizaje y publicación.** Usar decisiones históricas y métricas por cuenta y antigüedad. Calibrar el umbral en directos separados y añadir publicación mediante cuentas autorizadas, con reintentos idempotentes y registros por plataforma.
