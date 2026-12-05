# Enterprise RAG v3.2 — Corrective RAG y evaluación comparativa

## Actualización v3.2: validación correctiva

Golden Set: `2026-12-01.eventhub.4`.
Empresa: EventHub. Top-K: 4. Reranking desactivado.

La v3.2 combina cuatro ejecuciones nuevas (eh-01, eh-05, eh-06 y eh-09) y once resultados historicos del CRAG corregido.
No constituye una reevaluacion integral de las 15 preguntas.

## Resultados por categoria

| Categoria | Sistema | Correctas sin error | Respondidas con fuente valida | Correctas con fuente | Abstenciones correctas | Errores fatales |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| interna | RAG basico | 3/6 | 6/6 (100.0 %) | 3/6 | 0/6 | 0 |
| interna | CRAG original | 1/6 | 1/6 (16.7 %) | 1/6 | 0/6 | 5 |
| interna | CRAG corregido historico | 2/6 | 3/6 (50.0 %) | 2/6 | 0/6 | 3 |
| interna | CRAG v3.2 parcial | 3/6 | 6/6 (100.0 %) | 3/6 | 0/6 | 0 |
| externa | RAG basico | 5/5 | 0/5 (0.0 %) | 0/5 | 5/5 | 0 |
| externa | CRAG original | 3/5 | 2/5 (40.0 %) | 2/5 | 0/5 | 2 |
| externa | CRAG corregido historico | 3/5 | 3/5 (60.0 %) | 3/5 | 0/5 | 1 |
| externa | CRAG v3.2 parcial | 4/5 | 4/5 (80.0 %) | 4/5 | 0/5 | 0 |
| ambigua | RAG basico | 2/4 | 2/4 (50.0 %) | 0/4 | 2/4 | 0 |
| ambigua | CRAG original | 0/4 | 1/4 (25.0 %) | 0/4 | 0/4 | 3 |
| ambigua | CRAG corregido historico | 3/4 | 1/4 (25.0 %) | 0/4 | 3/4 | 0 |
| ambigua | CRAG v3.2 parcial | 3/4 | 1/4 (25.0 %) | 0/4 | 3/4 | 0 |
| total | RAG basico | 10/15 | 8/15 (53.3 %) | 3/15 | 7/15 | 0 |
| total | CRAG original | 4/15 | 4/15 (26.7 %) | 3/15 | 0/15 | 10 |
| total | CRAG corregido historico | 8/15 | 7/15 (46.7 %) | 5/15 | 3/15 | 4 |
| total | CRAG v3.2 parcial | 10/15 | 11/15 (73.3 %) | 7/15 | 3/15 | 0 |

## Interpretacion

- Una respuesta con fuente valida puede ser parcial o incorrecta. No equivale a un acierto.
- Las abstenciones justificadas se separan de las terminaciones por error.
- Los contratos del RAG basico y CRAG difieren en las preguntas externas.
- Se mantienen los pendientes historicos de informacion inventada en eh-07 y eh-10.
- La revision semantica es asistida, no independiente.
- Las preguntas ambiguas no se han vuelto a ejecutar.

## Cuatro ejecuciones nuevas

| ID | Resultado | Fuentes internas | Fuentes externas | Gemini | Tavily | Tiempo (s) | Errores |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| eh-01 | Correcta | 3 | 0 | 3 | 0 | 52.644 | 0 |
| eh-05 | Parcial | 2 | 0 | 3 | 0 | 41.908 | 0 |
| eh-06 | Parcial | 1 | 0 | 3 | 0 | 45.432 | 0 |
| eh-09 | Correcta | 0 | 4 | 3 | 1 | 43.588 | 0 |

eh-05 no recupera la evidencia sobre la reemision del bono. eh-06 no recupera la evidencia sobre el cambio de fecha tras validar el torno.
Ambas respuestas se califican como incompletas.

Las tres consultas internas omiten la busqueda web. eh-09 responde con fuentes externas, incluida la pagina oficial de accesibilidad del Teatro Real.

## Reproduccion

```bash
python scripts/comparar_v32.py
```

Este script no llama a Gemini, Tavily ni PostgreSQL.
Las trazas nuevas se conservan en `trazas_validacion_v32.json`.


### Mejoras implementadas

- Validación léxica con sinónimos controlados.
- Separación entre información interna y ambigüedad.
- Recuperación ante reescrituras textuales inválidas
  cuando existe evidencia interna.
- Omisión de búsquedas web innecesarias.
- Tres nuevas pruebas de regresión.

### Validación automatizada

37 pruebas superadas en dos ejecuciones:
34 existentes y 3 nuevas, sin fallos.
No se ha repetido la suite offline completa.

### Evidencias

- [Comparativa v3.2](evidencias/tabla_comparativa_v32.md)
- [Resultados CSV](evidencias/resultados_individuales_v32.csv)
- [Trazas reales](evidencias/trazas_validacion_v32.json)
- [Script reproducible](scripts/comparar_v32.py)

### Limitaciones

La clasificación de consultas internas depende de Gemini.
No constituye una garantía determinista de privacidad.
Las otras once preguntas no se han vuelto a ejecutar.
No se demuestra una mejora adicional en preguntas ambiguas.

Las secciones siguientes conservan los resultados
históricos de v3.0 y v3.1 y sus limitaciones originales.

---


Rama `feat/corrective-rag-reranking`.

La versión anterior permanece disponible en la etiqueta `v3.1.0`. La entrega v3.0 permanece en `feat/corrective-rag`.

La versión v3.1 añadió un nodo opcional de reranking local al Corrective RAG. No repite las 15 preguntas, no modifica el corpus ni el Golden Set y no consume Gemini ni Tavily.

## Objetivo

Comparar, sobre la base de conocimiento de EventHub, un RAG básico de recuperación y generación con un Corrective RAG orquestado por LangGraph. La comparación usa el Golden Set `2026-12-01.eventhub.4`, Top-K 4, el mismo corpus y los mismos criterios de revisión.

Corrective RAG no sustituye la recuperación, los embeddings ni el SDK de Gemini. Añade una evaluación de relevancia y, solo cuando la cobertura interna no es completa, una reescritura controlada y una búsqueda web.

## Arquitectura y tecnologías

- Python 3.14.4, validado en WSL2.
- FastAPI y Uvicorn, solo en `127.0.0.1:8002`.
- PostgreSQL 16 con pgvector, en una instancia independiente de las versiones anteriores.
- Sentence Transformers en CPU para los embeddings.
- Gemini a través de Vertex AI y autenticación ADC. No hay clave de API en el repositorio.
- Tavily como proveedor de búsqueda web de Corrective RAG.
- LangGraph 1.2.24 solo para el StateGraph de Corrective RAG.
- CrossEncoder local `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`, revisión `1427fd652930e4ba29e8149678df786c240d8825`, solo CPU. Su puntuación no es la similitud coseno.

## Base de conocimiento EventHub

El manifiesto de [data/corpus/manifest.json](data/corpus/manifest.json) distingue el origen de cada documento. La evaluación comparativa usa exclusivamente EventHub, empresa 1.

Documentos reutilizados (`origen: existente`):

- [data/corpus/eventhub/01_politicas.md](data/corpus/eventhub/01_politicas.md), políticas de EventHub.
- [data/corpus/eventhub/02_catalogo.md](data/corpus/eventhub/02_catalogo.md), catálogo de eventos.

Documentos simulados de esta versión (`origen: nuevo`):

- Preguntas frecuentes.
- Guías de Marina EventHub, Palau EventHub y Ribera EventHub.
- Condiciones de Electro Beach Festival y Jazz del Atardecer.
- Acceso nominativo.
- Bonos simulados.

Clínica Sonrisa y Ruta Norte permanecen como inquilinos de aislamiento. No intervienen en la comparativa de las 15 preguntas.

## Chunking contextual, embeddings y PostgreSQL

`src/contextual_chunking.py` fragmenta con el esquema `contextual-v1`: máximo 110 tokens, solapamiento de 15 y presupuesto medido con el tokenizador real, sin truncar. El identificador de cada fragmento es un SHA-256 del bloque canónico, de modo que cambian la empresa, el documento, la versión, la posición y la configuración.

Los embeddings se calculan en local con `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, revisión `e8f8c211226b894fcb81acc59f3b34ba3efd5f42`, 384 dimensiones y normalización L2. No se usa una API de embeddings. La columna es `VECTOR(384)`.

La ingesta (`python -m src.ingest`) normaliza, fragmenta, calcula embeddings y persiste en una transacción. No abre la conexión de consulta de las empresas para escribir.

## RAG básico

El RAG básico recupera los 4 fragmentos más similares de la empresa activa y, si hay contexto, genera con Gemini. No evalúa relevancia, no reescribe la consulta y no busca en la web. Esas tres operaciones figuran como no aplicables en su instrumentación.

Su Top-K de referencia en la comparativa es 4 (`TOP_K_REFERENCIA`). El valor predeterminado de otras consultas de la API no se ha cambiado para forzar este ejercicio.

## Corrective RAG

El grafo compilado está en [src/crag/grafo.py](src/crag/grafo.py). La exportación v3.0, sin el nodo ejecutado, es [evidencias/stategraph.mmd](evidencias/stategraph.mmd). La exportación v3.1, generada con `diagrama_mermaid()` y no dibujada a mano, es [evidencias/stategraph_v31.mmd](evidencias/stategraph_v31.mmd).

```mermaid
graph TD
    START([START]) --> recuperar
    recuperar -->|reranking| reranking
    recuperar -->|evaluar| evaluar_documentos
    reranking --> evaluar_documentos
    evaluar_documentos -->|directa| generar
    evaluar_documentos -->|correctiva| reescribir_consulta
    evaluar_documentos -->|error| END([END])
    reescribir_consulta --> buscar_web
    buscar_web --> generar
    generar --> END
```

Nodos:

- `recuperar`: con reranking desactivado busca Top-K 4. Si se solicita, recupera 10 candidatos y no adelanta los cuatro de mayor coseno. No usa la conexión administrativa.
- `reranking`: opcional y desactivado por defecto. Puntúa el lote en CPU y selecciona 4. Un empate conserva el índice original. Si el modelo falla, la ejecución termina en error; no se presenta el orden coseno como si hubiera sido reordenado.
- `evaluar_documentos`: pide a Gemini una clasificación de relevancia por fragmento. La similitud coseno no decide la ruta.
- `reescribir_consulta`: reformula la consulta para la búsqueda externa. Admite equivalencias, sinónimos y términos genéricos pertinentes. Rechaza entidades, cifras o hechos no justificados y no resuelve por su cuenta una pregunta ambigua.
- `buscar_web`: consulta Tavily con la reescritura aceptada. Si el proveedor no está configurado, no inventa resultados.
- `generar`: responde solo con fragmentos internos relevantes o resultados externos recuperados. Si no hay soporte, se abstiene.

Decisión condicional de `evaluar_documentos`:

- `directa`: todos los fragmentos recuperados están clasificados como relevantes y hay al menos uno. El grafo pasa a `generar`.
- `correctiva`: hay algún fragmento irrelevante o la recuperación no cubre la pregunta. El grafo pasa a `reescribir_consulta` y después a `buscar_web`.
- `error`: un fallo técnico fatal termina en `END`. Desde v3.2, una reescritura textual rechazada puede permitir la generación con evidencia interna, sin búsqueda web.

La ruta verde directa, la ámbar correctiva y la terminación discontinua roja de la interfaz corresponden a esas tres salidas. La interfaz resalta la ruta ejecutada, no todas las rutas posibles.

## Gemini y Tavily

Gemini se configura con `VERTEX_PROJECT`, `VERTEX_LOCATION` y `VERTEX_MODEL`. La autenticación es ADC. La plantilla de [.env.example](.env.example) usa `gemini-3.1-flash-lite`; el identificador concreto no está serializado en las evidencias publicadas. Los dos experimentos de CRAG y el RAG básico reutilizado usaron la misma configuración.

Tavily solo interviene en la ruta correctiva. La clave permanece en `.env`, que no se versiona. En las evidencias publicadas se ha omitido el identificador de la URL de conocimiento de la cuenta de Tavily. Las fuentes institucionales citadas, como la del caso `eh-08`, se conservan.

## Aislamiento multiempresa

La instancia, la base, el volumen y el puerto de esta versión no se comparten con S9 ni con S10. PostgreSQL publica solo `127.0.0.1:5435`, la base fija es `rag_corrective` y el proyecto Compose es `thepower-rag-corrective`. La aplicación rechaza `rag_multitenant`, `rag_chatbot`, el puerto 5433 y el puerto 5434.

Cada empresa consulta con su rol (`rag_empresa_1`, `rag_empresa_2`, `rag_empresa_3`) y las políticas de fila de PostgreSQL. El selector de la interfaz es una demostración local: no autentica al usuario. La evidencia visual ya disponible es [evidencias/05_aislamiento_multiempresa.png](evidencias/05_aislamiento_multiempresa.png).

## Interfaz

La aplicación tiene cuatro pestañas:

1. Chatbot RAG: consulta de la empresa seleccionada y acceso a la ejecución real mediante «Ver pipeline». El contador de fuentes citadas suma las internas y las externas realmente citadas, sin duplicados y sin contar todos los resultados de Tavily. Una casilla desactivada por defecto pide reranking solo en Corrective RAG.
2. Base de conocimiento: documentos y fragmentos de la empresa activa.
3. RAG Pipeline: un selector segmentado muestra un solo grafo, RAG básico o Corrective RAG. Corrective RAG es la selección inicial. Si la traza ejecutó reranking, el grafo amplio lo incluye y no resalta el atajo `recuperar → evaluar_documentos`. Cambiar de motor no lanza consultas nuevas.
4. Evaluación: carga la comparativa corregida y conserva seleccionable la comparativa original. Por defecto muestra la revisión asistida, no una validación humana independiente. Un selector compacto permite ver la evaluación automática original. Los pendientes, incluidos eh-07 y eh-10, se conservan. Una sección aparte lee la evaluación de recuperación persistida y no lanza el experimento.

Capturas pendientes de guardar manualmente, con estos nombres exactos:

- [evidencias/01_chatbot_rag.png](evidencias/01_chatbot_rag.png)
- [evidencias/02_base_conocimiento.png](evidencias/02_base_conocimiento.png)
- [evidencias/03_rag_pipeline.png](evidencias/03_rag_pipeline.png)
- [evidencias/04_evaluacion.png](evidencias/04_evaluacion.png)

Las instrucciones de captura están al final de este documento. Hasta que se guarden, esos cuatro enlaces no resuelven a un archivo.

## Instalación, configuración y arranque

El entorno validado es WSL2, con Python 3.14.4, Docker y Docker Compose. No se ha comprobado otra versión de Python. Los comandos siguientes se ejecutan desde la raíz del repositorio, dentro de WSL.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

Sustituir en `.env` las contraseñas locales y el proyecto de Vertex propio. No copiar `.env.chatbot`, `.env.multitenant` ni `.env.corrective`: la aplicación solo carga `.env`. No hace falta publicar credenciales ni usar las de la plantilla fuera del entorno local.

```bash
docker compose up -d
docker compose ps
docker compose exec -T postgres psql -U rag_admin -d rag_corrective -v ON_ERROR_STOP=1 -f - < sql/01_extensions.sql
docker compose exec -T postgres psql -U rag_admin -d rag_corrective -v ON_ERROR_STOP=1 -f - < sql/02_schema.sql
docker compose exec -T postgres psql -U rag_admin -d rag_corrective -v ON_ERROR_STOP=1 -f - < sql/03_security.sql
.venv/bin/python -m src.ingest
.venv/bin/python -m src.database
.venv/bin/python -m src.api
```

`docker-compose.yml` fija el contenedor `rag-corrective-db`, la base `rag_corrective` y el puerto `127.0.0.1:5435`. No interpola otra base ni otro puerto. La interfaz queda en `http://127.0.0.1:8002/`. No arrancar Uvicorn en `0.0.0.0`.

`python -m src.database` comprueba el administrador y los tres roles. No modifica datos. La primera consulta puede tardar más si el modelo de embeddings todavía no está en caché.

## Infraestructura independiente de S11

S9 y S10 no se modifican ni se reutilizan. Sus contenedores, volúmenes, bases y puertos permanecen separados:

| Versión | Contenedor | Base | Puerto del host |
| --- | --- | --- | --- |
| Anterior | `rag-pgvector-db` | `rag_multitenant` | 5433 |
| Anterior | `rag-chatbot-db` | `rag_chatbot` | 5434 |
| Esta entrega | `rag-corrective-db` | `rag_corrective` | 5435 |

## Comparativa real histórica de v3.0

Las cifras salen de las evidencias publicadas y de los resultados ignorados por Git. No se han repetido llamadas para redactar este documento.

| Sistema | Correctas | Citación y soporte | Terminaciones por error | Gemini | Tavily | Latencia media |
| --- | --- | --- | --- | --- | --- | --- |
| RAG básico, reutilizado | 10/15 | 15 llamadas de generación; sin búsqueda web | 0 | 15 | 0 | 19,627 s |
| CRAG original | 7/15 | 34 llamadas y 4 búsquedas | 10 | 34 | 4 | 42,726 s |
| CRAG corregido | 8/15 | 38 llamadas y 8 búsquedas; ejecución secuencial | 4 | 38 | 8 | 41,462 s |

CRAG no supera globalmente al RAG básico. El RAG básico acierta 10 de 15 preguntas. El CRAG corregido acierta 8. Su ventaja observada es otra: las terminaciones técnicas pasan de 10 a 4, una reducción del 60 %, y puede contestar preguntas externas cuando la búsqueda aporta una fuente utilizable. Su coste es mayor latencia y más llamadas.

La comparativa original es `comparativa-1209cf51180a`, del 2026-12-02T08:46:42Z al 2026-12-02T09:02:18Z. No registra si las consultas se ejecutaron en secuencia o con concurrencia. La corregida es `comparativa-6061a09b1788`, del 2026-12-02T11:26:15Z al 2026-12-02T11:36:38Z, en modo secuencial. Reutiliza los 15 resultados del RAG básico y no los vuelve a ejecutar.

### Resultados por categoría

| Categoría | RAG básico | CRAG original | CRAG corregido |
| --- | --- | --- | --- |
| Interna | 3/6 | 1/6 | 2/6 |
| Externa | 5/5 | 3/5 | 3/5 |
| Ambigua | 2/4 | 3/4 | 3/4 |

Los 5 aciertos externos del RAG básico son abstenciones: no consultó la web. En el CRAG original, los aciertos ambiguos `eh-12`, `eh-13` y `eh-15` también son texto de abstención, pero la ruta fue una terminación por error. No deben leerse como abstenciones justificadas. En el CRAG corregido, esos tres casos sí son abstenciones de la ruta correctiva. `eh-14` sigue siendo incorrecto en la ruta directa de ambos CRAG.

### Abstención justificada y terminación por error

Una abstención justificada es la respuesta «No tengo esa información.» emitida por `generar` cuando el contexto disponible no soporta la respuesta. Conserva la ruta directa o correctiva y no cuenta como fallo técnico.

Una terminación por error corta el grafo antes de generar, en esta entrega por `ValidacionCragError` al reescribir. El texto puede coincidir con una abstención, pero la ruta es `error`, la citación es no aplicable y no se considera un acierto de la arquitectura correctiva. Los errores que permanecen después de la corrección son `eh-01`, `eh-05`, `eh-06` y `eh-09`.

`eh-07` del CRAG corregido es una respuesta incorrecta de la ruta correctiva, no una terminación por error. Su campo de información inventada sigue en `pendiente`, igual que el de `eh-10`, cuya dirección y citación institucional sí se revisaron como correctas. Esos pendientes no se han convertido en negativos.

La revisión semántica es asistida. No es una validación humana independiente ni una segunda llamada a un modelo.

## Evidencias

- [evidencias/tabla_comparativa.md](evidencias/tabla_comparativa.md): 15 preguntas completas y, para cada motor, respuesta correcta, citación válida e información inventada.
- [evidencias/resultados_individuales.csv](evidencias/resultados_individuales.csv)
- [evidencias/resultados_trazas.json](evidencias/resultados_trazas.json)
- [evidencias/stategraph.mmd](evidencias/stategraph.mmd)
- [evidencias/traza_correctiva_eh-08.json](evidencias/traza_correctiva_eh-08.json): consulta correctiva real, con reescritura y búsqueda web.
- [evidencias/resumen_comparativas.md](evidencias/resumen_comparativas.md): resumen de la comparativa original y de la corregida.
- [evidencias/evaluacion_recuperacion_reranking.md](evidencias/evaluacion_recuperacion_reranking.md)
- [evidencias/resultados_reranking.csv](evidencias/resultados_reranking.csv)
- [evidencias/resultados_reranking.json](evidencias/resultados_reranking.json)
- [evidencias/analisis_latencias.md](evidencias/analisis_latencias.md)
- [evidencias/stategraph_v31.mmd](evidencias/stategraph_v31.mmd)
- [data/evaluacion/referencias_recuperacion_v31.json](data/evaluacion/referencias_recuperacion_v31.json): juicios fijados antes de puntuar. No modifica el Golden Set.

No se publica `data/evaluacion/resultados/`. Contiene las ejecuciones locales completas y permanece ignorada por Git. Las copias de `evidencias/` omiten el identificador de cuenta aparecido en una URL de Tavily.

## Validación

La suite offline ya ejecutada, sin repetirla en esta preparación, fue:

```bash
.venv/bin/python -m pytest --ignore=tests/test_security.py -q --tb=no
```

Resultado registrado de v3.0: 360 pruebas superadas. La suite offline de v3.1, también sin `tests/test_security.py`, terminó con 367 pruebas superadas.

## Limitaciones históricas de v3.0 y v3.1

- CRAG no obtiene más respuestas correctas que el RAG básico: 8/15 frente a 10/15.
- Quedan cuatro terminaciones técnicas de reescritura.
- La revisión es asistida y deja dos valores de información inventada en `pendiente`.
- El RAG básico no puede recuperar hechos externos; sus aciertos externos son abstenciones.
- La búsqueda web depende de Tavily y de la calidad de las fuentes devueltas.
- El reranking local no mejora las métricas agregadas de recuperación en las seis preguntas internas. En Precision@4, Recall@4, MRR@4 y nDCG@4 el orden coseno queda por encima. Solo eh-05 mejora de forma clara. Una ganancia de recuperación, si existiera, tampoco demostraría mejores respuestas ni menos llamadas web.
- El selector de empresa sigue sin autenticación real.
- La comparativa original no registra su modo de concurrencia, así que sus latencias no se interpretan como una medición de capacidad.
- Las cuatro capturas de las pestañas todavía debe guardarlas quien publique la rama.

## Evaluación de recuperación v3.1

Seis preguntas internas de EventHub, referencia [data/evaluacion/referencias_recuperacion_v31.json](data/evaluacion/referencias_recuperacion_v31.json). Ejecución secuencial, tres repeticiones calientes tras un calentamiento descartado. Cero llamadas a Gemini y a Tavily.

| Sistema | Precision@4 | Recall@4 | MRR@4 | nDCG@4 |
| --- | ---: | ---: | ---: | ---: |
| Coseno Top-4 | 0,5417 | 0,7222 | 1,0000 | 0,7874 |
| CrossEncoder Top-4 | 0,5000 | 0,6167 | 0,9167 | 0,7050 |

Recall@10 medio de los diez candidatos: 0,8889. La inferencia caliente del CrossEncoder medió 0,5324 s; el embedding, 0,0606 s; PostgreSQL, 0,0103 s. Esos tiempos no se suman con la generación histórica de las comparativas v3.0.

## Respuesta a las recomendaciones del evaluador

El reranking era opcional en v3.0 y ahora está implementado como nodo real del StateGraph, desactivado por defecto. La evaluación mide recuperación, no calidad de la respuesta final. El resultado no favorece al CrossEncoder en el agregado, y se publica así. La revisión de relevancia sigue siendo asistida, no una validación humana independiente.

## Capturas manuales

Guardarlas en `evidencias/` con el nombre exacto, en escritorio y sin recortar nodos, métricas ni el selector. No incluir terminales, `.env`, claves ni notificaciones.

1. `01_chatbot_rag.png`. Pestaña Chatbot RAG, empresa EventHub, una respuesta real con sus citas y el botón «Ver pipeline» visible.
2. `02_base_conocimiento.png`. Pestaña Base de conocimiento, empresa EventHub, con documentos de su catálogo visibles.
3. `03_rag_pipeline.png`. Pestaña RAG Pipeline, motor Corrective RAG seleccionado y una sola ejecución visible, preferiblemente `eh-08`. No deben aparecer los dos grafos a la vez.
4. `04_evaluacion.png`. Pestaña Evaluación, con la comparativa `comparativa-6061a09b1788` cargada y la comparativa anterior todavía accesible en el selector.

La captura de aislamiento ya guardada no se sustituye: `05_aislamiento_multiempresa.png`.

Capturas adicionales de v3.1, también manuales:

5. `06_chatbot_reranking.png`. Chatbot RAG, EventHub, casilla Reranking visible y desactivada por defecto.
6. `07_pipeline_reranking.png`. RAG Pipeline con el nodo `reranking` en el único grafo visible.
7. `08_evaluacion_reranking.png`. Evaluación con la tabla persistida de coseno frente a CrossEncoder, sin métricas inventadas.
