# Clip-VOD-AI

## Para qué existe

Encontrar, editar y revisar momentos de los directos de **Westcol** en Kick, incluyendo escenas protagonizadas únicamente por amigos o invitados. La máquina debe poder trabajar con el PC del operador apagado. La detección de material es independiente de la aprobación. Empezamos con revisión manual.

## Historia recuperada

Fuente histórica: conversación «Crear web para clips de streamers», 54 páginas. Los prototipos HTML descritos en las páginas 1–3 y 46 grababan en el navegador, con controles de calidad y FPS. La revisión añadía capas, encuadres, formatos y descarga. Las conexiones sociales eran simuladas. La aplicación Python mantiene un flujo independiente con FFmpeg.

La primera biblioteca contenía 24 ejemplos de 6–60 segundos, con mediana de 15,5 s. La segunda reunía 138 publicaciones tras excluir la carpeta de duplicados y cruzar entregas. Había 35 cuentas y pocos ejemplos en bandas intermedias de visitas. La revisión inicial fue visual y estadística. La tercera reunió 138 + 121 − 2 = **257 publicaciones**. Los nueve ZIP aportaron 124 archivos y 1.271 comentarios populares. Distribución por carpeta: Chanty 23, La Ganga 18, Lonche 11, Wilito 18, Sami 14, Westcol 14, Lonche y Wilito 5, Leandro 14, otros invitados con Westcol 7. Una carpeta es una pista y un vídeo puede tener varios protagonistas.

De esos 124 registros, 80 recorrieron la lista de comentarios, 15 eran parciales, 13 tenían cero comentarios y en 16 faltó la recuperación aunque el contador era positivo. Preservar esta distinción. El consolidado se llama ClipVOD-referencias.zip (451 MB según el PDF) y contiene ClipVOD-v3.json. El PDF enlaza la biblioteca personal y carece de adjuntos incrustados. El esquema y los bytes siguen pendientes de validación aquí. Mantener vídeos, comentarios originales, identificadores privados y credenciales fuera de Git.

## Qué aprender y cómo medirlo

Combinar referencias externas, conocimiento público de la comunidad, decisiones editoriales y métricas de futuras publicaciones. Comparar compartidos, guardados y respuestas por mil vistas entre cuentas y publicaciones de antigüedad semejante. Registrar cuándo se midieron y distinguir ausencia de datos de cero. Las vistas solas mezclan distribución y calidad. Conservar ejemplos de bajo rendimiento, ediciones distintas de una escena y espacio para propuestas experimentales. Reservar directos enteros para evaluación, evitando entrenar con otra edición de un momento de prueba.

Interesan el gancho, preparación, pausa, remate y reacción posterior, incluso en silencio. Analizar transcripción y turnos, entonación, risas, gestos y mensajes autorizados de chat con marcas de tiempo. Considerar memes reconocibles, anuncios, humor espontáneo, nostalgia y situaciones inesperadas. Incorporar jerga paisa y colombiana con naturalidad, evitando forzarla o atribuir una intención sin evidencia. Los perfiles de Westcol, Leandro, Sami/Samulx, Wilito/Willito, Lonche, Chanty y los invitados son hipótesis que se contrastan con escenas. W Reals podría aportar tendencias públicas con acceso autorizado.

Un único motor de edición debe admitir decisiones por escena. Si la reacción de los compañeros contiene el chiste, conservar el grupo. Combinar formato vertical, encuadres individuales, subtítulos y posibles textos meme sin cortar la preparación ni el desenlace. TikTok y YouTube Shorts son destinos previstos. Las estadísticas propias y la publicación están pendientes de integraciones autorizadas.

## Continuidad técnica

875575a introdujo análisis audiovisual local, MP4, revisión persistente y marcado manual. 7cd2699 añadió consulta de Westcol, identificación de enlaces visibles, importación transaccional y deduplicación de copias autorizadas. La página pública de VOD devolvió HTTP 403 en Codex. Un token de metadatos no entrega el vídeo. Para evaluar calidad se necesita al menos un par VOD–referencia correspondiente, anotar los intervalos humanos y comparar hallazgos, omisiones, falsas alarmas y calidad de los extremos.

Codex desarrolla, GitHub conserva las versiones, ChatGPT apoya investigación y planificación. Google Cloud será el entorno de ejecución bajo demanda cuando el propietario autorice crearlo. Objetivo inicial: Ubuntu, 4 vCPU, 16 GB, 50 GB y CPU. Los USD 300 y los 90 días son condiciones propuestas por el operador, pendientes de comprobar en su cuenta. Los hitos siguientes están en ROADMAP.md y la operación de la VM en GOOGLE_CLOUD.md.

La instalación de Ubuntu 24.04 incluye servicios de panel, lote y monitor. El worker retoma rasgos por bloques de cinco minutos, acepta VOD completos o segmentos autorizados cerrados durante un directo, y permite elegir todos los candidatos que superan un mínimo. El panel permite tres modos, conserva cambios de decisión y crea versiones recortadas o verticales pendientes. Quedan por validar en un directo real el acceso al medio, la calidad de la selección, las transiciones entre segmentos y la calibración del modo semiautomático.

La sesión que tuvo acceso al corpus comunicó 257 vídeos en ambos formatos, un documento en el consolidado y 286 documentos en los doce ZIP originales. Esta sesión desarrolló el vínculo por registro, el análisis persistente por hash, OCR por zonas y ASR local opcional. El selector puede tomar la duración típica y evitar cortar frases. La validación del esquema, la cobertura de asociaciones y el significado editorial de los hallazgos requieren material real. Véase REFERENCIAS.md.

El operador verificó en otra sesión 257 vídeos únicos, 286 documentos y 536 registros vinculados en los doce ZIP originales. Quedaron cinco descargas_fallidas.txt e indice.csv como auxiliares. Nueve vídeos verticales dieron 33,8 s de media y cero cortes con el umbral fijo inicial. El consolidado usa un diccionario publicación → lista de registros y se vincula a partir de videos/<sha256>.mp4. La evaluación visual de cortes y la calidad de ASR, rótulos y propuestas siguen pendientes en la muestra real.

## Resultados reales comunicados por Dot y evaluación posterior

Con 96f7562 el otro chat comprobó 257/257 vídeos vinculados tanto en el consolidado (266 registros, cero pendientes) como en los originales (536 registros, seis documentos auxiliares). La reconstrucción desde SQLite coincidió para los 257 identificadores. Ambas bibliotecas produjeron 1.204 comentarios únicos y 1.743 términos. En nueve referencias reales, el detector fijo produjo cero avisos y el adaptativo cinco en cuatro vídeos. Se sospechan falsas alarmas por movimiento. Falta etiquetar la muestra completa para medir precisión y omisiones.

La revisión local permite comparar esas dos variantes con un filtro geométrico experimental y anotar escenas independientes de las sugerencias. Los informes editoriales exportan mediciones, cobertura y rendimiento relativo. El panel incorpora motivos de selección, exploración configurable, pausa cooperativa, historial y copias verticales con texto editable. Las pruebas realizadas aquí emplean material sintético. Los comandos para reproducir la evaluación privada están en VALIDACION.md.

Dot confirmó una detección filtrada como posible movimiento local y cuatro conservadas; siguen sin etiquetas humanas completas. El otro chat obtuvo experimentalmente 121 edades y 72 comparaciones válidas al interpretar antiguedad_segundos. SESION_LOCAL.md explica cómo verificarlo con los datos reales, preservar la base SQLite fuera del entorno temporal y reproducir las pruebas sintéticas de recepción progresiva y continuidad 48–68 s. La generación de conocimiento distingue hipótesis de comentarios y apariciones revisadas.
