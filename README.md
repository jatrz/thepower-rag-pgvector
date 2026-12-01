# Enterprise RAG v2

Asistente documental local para tres empresas ficticias. Recupera fragmentos propios con PostgreSQL y pgvector, redacta la respuesta con Gemini a partir de ese contexto y cita la fuente, o se abstiene si la evidencia no basta.

La interfaz de esta versión contiene exclusivamente el Chatbot RAG. El selector de empresa, el historial y los indicadores de la página son de demostración local: no autentican al usuario ni sustituyen el aislamiento de la base de datos.

![Python 3.14.4](https://img.shields.io/badge/Python-3.14.4-3776AB?style=flat-square)
![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-336791?style=flat-square)
![FastAPI 0.165.0](https://img.shields.io/badge/FastAPI-0.165.0-009688?style=flat-square)
![282 pruebas offline](https://img.shields.io/badge/pruebas%20offline-282%20superadas-1B7F4E?style=flat-square)

## Objetivos y funcionalidades

El sistema indexa un corpus interno ficticio, recupera entre 3 y 5 fragmentos por similitud y genera una respuesta condicionada a ese contexto. Una empresa no debe obtener documentos de otra aunque compartan base de datos, modelo de embeddings y modelo de lenguaje.

| Requisito | Realización en esta versión |
| --- | --- |
| Corpus de 5 a 20 documentos | 16 documentos en [data/corpus/](data/corpus/), descritos por [data/corpus/manifest.json](data/corpus/manifest.json). |
| Extracción y fragmentación | PDF, Markdown y TXT se normalizan y se fragmentan con el tokenizador real del modelo. |
| Embeddings en PostgreSQL | Vectores `VECTOR(384)` en `public.fragmentos`, extensión `vector`. |
| Recuperación de los 3 a 5 fragmentos más similares | `POST /api/consulta` solo admite `top_k` 3, 4 o 5. La distancia es el operador coseno `<=>`. |
| Generación con el contexto recuperado | Gemini recibe únicamente los fragmentos devueltos. Temperatura 0 y sin herramientas. |
| Citas documentales | La respuesta solo puede citar identificadores y números presentes en ese contexto. |
| Abstención | Si el contexto no permite responder, el texto exigido es «No tengo esa información.» y no hay fuentes. |
| Demostración | Cinco preguntas de Hornos Alba en la WEB: cuatro respondibles y una sin evidencia. |

La WEB ofrece el selector de empresa, las preguntas sugeridas de cada empresa, la conversación a la izquierda, las evidencias a la derecha, la previsualización de fragmentos y los modos claro y oscuro. El historial permanece en el navegador.

## Arquitectura

La aplicación escucha solo en `127.0.0.1:8000`. La ingesta usa el rol administrador. Una consulta de empresa no reutiliza esa conexión si falla la suya.

```mermaid
flowchart LR
    navegador["Navegador en 127.0.0.1:8000"] --> api["FastAPI src/api.py"]
    api --> rag["src/rag.py"]
    rag --> busqueda["src/retrieval.py"]
    busqueda --> embeddings["Embeddings locales en CPU"]
    busqueda --> postgres["PostgreSQL 16 + pgvector + RLS"]
    rag --> gemini["Gemini en Vertex AI mediante ADC"]
    corpus["data/corpus"] --> extraccion["src/extraction.py"]
    extraccion --> troceo["src/contextual_chunking.py"]
    troceo --> ingesta["src/ingest.py"]
    ingesta --> embeddings
    ingesta --> admin["Rol rag_admin"]
    admin --> postgres
```

La ingesta no llama a Gemini. Calcula los vectores antes de abrir la transacción administrativa.

```mermaid
flowchart TD
    manifiesto["data/corpus/manifest.json"] --> lectura["cargar_corpus()"]
    lectura --> formatos["Extracción PDF, Markdown y TXT"]
    formatos --> troceo["fragmentar_corpus(): 110 tokens y solapamiento 15"]
    troceo --> vectores["generate_embeddings(): float32 y norma L2"]
    vectores --> transaccion["Transacción de rag_admin"]
    transaccion --> tablas["empresas, documentos, fragmentos y contrato_vectorial"]
```

Una consulta válida no cambia de empresa si la recuperación o la generación fallan.

```mermaid
flowchart TD
    entrada["empresa_id 1, 2 o 3, pregunta y top_k 3, 4 o 5"] --> vector["Embedding local de la pregunta"]
    vector --> rol["Conexión del rol de esa empresa, solo lectura"]
    rol --> sql["Similitud coseno, RLS y filtro empresa_id"]
    sql --> propio{"¿Todos los fragmentos son propios?"}
    propio -->|Hay uno ajeno| rechazo["Error: no se llama a Gemini"]
    propio -->|No hay contexto útil| fija["No tengo esa información."]
    propio -->|Hay contexto propio| modelo["Gemini, temperatura 0, sin herramientas"]
    modelo --> cita["Solo se aceptan citas del contexto recuperado"]
```

Cada política nombra un único rol. No depende de una variable de sesión.

```mermaid
flowchart TB
    e1["rag_empresa_1"] --> p1["USING empresa_id = 1"]
    e2["rag_empresa_2"] --> p2["USING empresa_id = 2"]
    e3["rag_empresa_3"] --> p3["USING empresa_id = 3"]
    p1 --> tablas["documentos y fragmentos: ENABLE y FORCE ROW LEVEL SECURITY"]
    p2 --> tablas
    p3 --> tablas
    admin["rag_admin"] -.->|"omite RLS; solo ingesta y mantenimiento"| tablas
```

No hay índice HNSW ni IVFFlat. Con 121 fragmentos la búsqueda sigue siendo exacta: `ORDER BY embedding <=> %s, id`.

```mermaid
erDiagram
    EMPRESAS ||--o{ DOCUMENTOS : "empresa_id"
    DOCUMENTOS ||--o{ FRAGMENTOS : "empresa_id, documento_id"
    EMPRESAS {
        int id PK
        text nombre UK
        timestamptz created_at
    }
    DOCUMENTOS {
        int empresa_id PK
        text documento_id PK
        text titulo
        text formato
        text sha256
    }
    FRAGMENTOS {
        bigint id PK
        text chunk_id
        int empresa_id FK
        text documento_id FK
        int numero_fragmento
        text texto
        vector embedding
    }
    CONTRATO_VECTORIAL {
        smallint id PK
        text modelo
        text revision
        int dimensiones
    }
```

`contrato_vectorial` es un registro técnico global. No tiene RLS ni clave foránea desde `fragmentos`. Los roles de empresa solo reciben `SELECT` sobre esa tabla.

## Stack tecnológico

[requirements.txt](requirements.txt) registra la verificación con Python 3.14.4. La imagen de [docker-compose.yml](docker-compose.yml) es `pgvector/pgvector:pg16`; el repositorio no fija la versión menor de PostgreSQL ni la de pgvector. [sql/01_extensions.sql](sql/01_extensions.sql) consulta `extversion` al activar la extensión.

| Tecnología | Identificador verificable | Uso |
| --- | --- | --- |
| Python | 3.14.4, indicado en [requirements.txt](requirements.txt) | Aplicación y pruebas. |
| PostgreSQL | Imagen `pgvector/pgvector:pg16` | Base `rag_chatbot` en `127.0.0.1:5434`. |
| pgvector | Extensión `vector` de esa imagen | Tipo `VECTOR(384)` y operador `<=>`. |
| Docker Compose | Proyecto `thepower-rag-chatbot`, contenedor `rag-chatbot-db` | PostgreSQL local. |
| psycopg | `psycopg[binary]==3.3.9` | Conexiones y consultas parametrizadas. |
| pgvector para Python | `pgvector==0.5.1` | Adaptación del tipo `vector`. |
| Sentence Transformers | `sentence-transformers==6.3.0` | Embeddings locales. |
| PyTorch | `torch==2.15.0+cpu` | Inferencia solo en CPU. El índice extra evita wheels CUDA. |
| Modelo | `paraphrase-multilingual-MiniLM-L12-v2` | Contrato descrito más abajo. |
| NumPy | `numpy==2.4.2` | Matrices `float32`. |
| python-dotenv | `python-dotenv==1.2.4` | Carga de `.env` sin imprimirlo. |
| google-genai | `google-genai==3.6.1` | Cliente Vertex AI. El código no envía una clave. |
| Gemini | `VERTEX_MODEL` | Generación. [.env.example](.env.example) usa `gemini-3.1-flash-lite`. |
| FastAPI | `fastapi==0.165.0` | API local. |
| Uvicorn | `uvicorn==0.54.0` | Servidor ASGI en `127.0.0.1:8000`. |
| pypdf | `pypdf==7.2.0` | Extracción de PDF. |
| Frontend | HTML, CSS y JavaScript nativo | Sin frameworks ni CDN de la aplicación. |
| pytest | `pytest==9.2.0` | Suite offline. |
| httpx2 | `httpx2==2.16.2` | Cliente que Starlette 1.10 usa en `TestClient`. |

No se usan LangChain ni LlamaIndex.

## Estructura del repositorio

```text
thepower-rag-pgvector/
├── .env.example
├── .gitignore
├── docker-compose.yml
├── README.md
├── requirements.txt
├── data/
│   ├── clinica_sonrisa.json
│   ├── hornos_alba.json
│   ├── ruta_norte.json
│   └── corpus/
│       ├── manifest.json
│       ├── clinica_sonrisa/
│       ├── hornos_alba/
│       └── ruta_norte/
├── evidencias/
│   ├── 05_aislamiento_multiempresa.png
│   └── 06_chatbot_rag_conversacion_completa.png
├── frontend/
│   ├── index.html
│   ├── styles.css
│   ├── app.js
│   └── js/
│       ├── chat.js
│       ├── contratos.js
│       ├── fragmentos.js
│       └── nucleo.js
├── scripts/
│   └── build_corpus.py
├── sql/
│   ├── 01_extensions.sql
│   ├── 02_schema.sql
│   └── 03_security.sql
├── src/
│   ├── api.py
│   ├── chunking.py
│   ├── config.py
│   ├── contextual_chunking.py
│   ├── database.py
│   ├── demo_aislamiento.py
│   ├── documentos.py
│   ├── embeddings.py
│   ├── extraction.py
│   ├── ingest.py
│   ├── instrumentacion.py
│   ├── rag.py
│   └── retrieval.py
└── tests/
    ├── test_api.py
    ├── test_config.py
    ├── test_contextual_chunking.py
    ├── test_embeddings.py
    ├── test_extraction.py
    ├── test_frontend.py
    ├── test_ingest.py
    ├── test_rag.py
    ├── test_retrieval.py
    └── test_security.py
```

Los tres JSON de `data/` conservan los nueve documentos originales. [scripts/build_corpus.py](scripts/build_corpus.py) los lee para regenerar esa parte de `data/corpus/` y no ejecuta la ingesta. La recuperación y la ingesta operativas leen el corpus normalizado, no esos JSON. `src/chunking.py` fragmenta los JSON; el índice vectorial lo construye `src/contextual_chunking.py`.

## Corpus documental

Los documentos son ficticios y no contienen datos personales reales. El manifiesto define 16 ficheros: 10 Markdown, 4 PDF y 2 TXT.

| Empresa | Identificador | Documentos | Fragmentos ingeridos | Formatos |
| --- | ---: | ---: | ---: | --- |
| Hornos Alba | 1 | 10 | 91 | 4 PDF, 4 Markdown y 2 TXT |
| Clínica Sonrisa | 2 | 3 | 15 | 3 Markdown |
| Ruta Norte | 3 | 3 | 15 | 3 Markdown |
| Total |  | 16 | 121 | 10 Markdown, 4 PDF y 2 TXT |

Las cifras de fragmentos describen el corpus ingerido de esta entrega. No están fijadas como constantes de la aplicación: salen de la fragmentación contextual de esos ficheros.

| Empresa | Documento | Identificador | Formato |
| --- | --- | --- | --- |
| Hornos Alba | Política de vacaciones | `ha-vacaciones` | PDF |
| Hornos Alba | Turnos y horarios | `ha-turnos` | Markdown |
| Hornos Alba | Seguridad alimentaria | `ha-seguridad-alimentaria` | PDF |
| Hornos Alba | Permisos y licencias | `ha-permisos-licencias` | PDF |
| Hornos Alba | Incorporación de empleados | `ha-incorporacion` | Markdown |
| Hornos Alba | Formación y desarrollo profesional | `ha-formacion` | Markdown |
| Hornos Alba | Prevención de riesgos laborales | `ha-prevencion-riesgos` | PDF |
| Hornos Alba | Gastos y desplazamientos | `ha-gastos-desplazamientos` | TXT |
| Hornos Alba | Protección de datos | `ha-proteccion-datos` | Markdown |
| Hornos Alba | Gestión de incidencias | `ha-gestion-incidencias` | TXT |
| Clínica Sonrisa | Política de vacaciones | `cs-vacaciones` | Markdown |
| Clínica Sonrisa | Ayuda para la guardería | `cs-guarderia` | Markdown |
| Clínica Sonrisa | Formación de empleados | `cs-formacion` | Markdown |
| Ruta Norte | Política de vacaciones | `rn-vacaciones` | Markdown |
| Ruta Norte | Dietas y kilometraje | `rn-dietas` | Markdown |
| Ruta Norte | Teletrabajo | `rn-teletrabajo` | Markdown |

La ayuda de guardería aparece solo en Clínica Sonrisa. Hornos Alba y Ruta Norte no documentan esa prestación. Ningún documento de Hornos Alba describe un plan de pensiones.

## Extracción y chunking contextual

[src/extraction.py](src/extraction.py) recorre el manifiesto, comprueba que cada ruta permanece dentro de `data/corpus/` y extrae PDF con pypdf, Markdown por encabezados y TXT por sus secciones numeradas. El texto se normaliza antes de fragmentarlo.

[src/contextual_chunking.py](src/contextual_chunking.py) mide el presupuesto con el tokenizador real y `truncation=False`. El cómputo incluye el encabezado contextual, los separadores y los tokens especiales. Un fragmento que no cabe se rechaza; no se trunca para forzarlo dentro de la ventana.

| Parámetro | Valor en código |
| --- | --- |
| Presupuesto de chunking | 110 tokens (`MAX_TOKENS`) |
| Solapamiento objetivo | 15 tokens (`OVERLAP_TOKENS`) |
| Longitud máxima del modelo | 128 tokens, incluidos los especiales |
| Identificador | SHA-256 de un bloque canónico `contextual-v1` |

El identificador cambia si cambian la empresa, el documento, la versión, el contenido, la posición o la configuración de fragmentación.

## Modelo de embeddings y contrato vectorial

Definido en [src/embeddings.py](src/embeddings.py) y comprobado al cargar el modelo:

| Propiedad | Valor |
| --- | --- |
| Modelo | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` |
| Revisión | `e8f8c211226b894fcb81acc59f3b34ba3efd5f42` |
| Dimensiones | 384 |
| Tipo | `float32` |
| Normalización | L2, norma 1 |
| Longitud máxima efectiva | 128 tokens |
| Dispositivo | CPU |
| Truncamiento | Desactivado |

La carga usa `local_files_only=True` y la revisión fijada. No selecciona `refs/main` en el momento de la ejecución ni descarga otra revisión. La columna `fragmentos.embedding` es `VECTOR(384)`. La ingesta registra el contrato en `public.contrato_vectorial` y no lo reescribe si ya existe: un cambio de modelo o de revisión exige una migración explícita, no implementada en estos scripts.

## Recuperación

[src/retrieval.py](src/retrieval.py) abre la conexión del rol de la empresa solicitada, comprueba `current_user` y ejecuta una consulta parametrizada. La similitud publicada es `1 - (embedding <=> pregunta)`. El orden es la distancia coseno y, en empate, `id`. El límite procede de `top_k`.

La API solo acepta 3, 4 o 5. El valor predeterminado de la función de recuperación es 3. La pregunta, el vector, el identificador de empresa y el límite no se concatenan al SQL. Si un fragmento devuelto no pertenece a la empresa solicitada, la consulta se rechaza y no se envía a Gemini.

## Generación y validación de citas

[src/rag.py](src/rag.py) valida `VERTEX_PROJECT`, `VERTEX_LOCATION` y `VERTEX_MODEL` antes de llamar al modelo. El cliente se crea con `vertexai=True` y Application Default Credentials. No hay clave de API en el código ni en el contrato de configuración.

Gemini recibe las instrucciones fijas y los fragmentos recuperados. La temperatura es 0 y no se activan herramientas ni búsqueda web. Debe devolver JSON con `respuesta` y `fuentes`. Cada cita tiene que corresponder a un fragmento del contexto propio. Si la respuesta es exactamente «No tengo esa información.», las fuentes deben llegar vacías. Una cita ajena, inventada o no utilizada se rechaza.

[src/instrumentacion.py](src/instrumentacion.py) mide con `time.perf_counter` las etapas realmente ejecutadas: contrato, embedding, PostgreSQL, preparación, Gemini y validación. Esas duraciones no se estiman ni se repiten para observarlas. La WEB muestra la duración total de la consulta.

## Seguridad y aislamiento multiempresa

Cada empresa inicia sesión con un rol distinto: `rag_empresa_1`, `rag_empresa_2` y `rag_empresa_3`. Esos roles son `LOGIN`, no superusuario, sin `CREATEDB`, `CREATEROLE`, `REPLICATION` ni `BYPASSRLS`, y con `NOINHERIT`. No pueden adoptar otro rol mediante `SET ROLE`.

`ENABLE ROW LEVEL SECURITY` y `FORCE ROW LEVEL SECURITY` se aplican a `documentos` y `fragmentos`. Hay seis políticas `PERMISSIVE`, solo `FOR SELECT`, cada una dirigida a un único rol y con una condición constante: `empresa_id = 1`, `2` o `3`. No usan `current_setting()`.

RLS no protege frente a un superusuario ni frente a un rol con `BYPASSRLS`. En la imagen oficial, el usuario definido por `POSTGRES_USER` es superusuario. Por eso `rag_admin` puede ingerir todas las empresas y no debe usarse para responder consultas. La aplicación no abre la conexión administrativa como alternativa si falla la de una empresa.

Los roles de empresa tienen `CONNECT`, `USAGE` sobre `public` y `SELECT` sobre `documentos`, `fragmentos` y `contrato_vectorial`. No tienen `INSERT`, `UPDATE`, `DELETE` ni `TRUNCATE`. La comprobación de salud usa esos roles en una transacción de solo lectura y no llama a Gemini.

`POST /api/consulta` exige un entero estricto para `empresa_id` y `top_k`. Rechaza booleanos, decimales, cadenas, nulos, identificadores inexistentes, preguntas vacías y campos adicionales. La pregunta admite como máximo 240 caracteres.

El middleware HTTP admite solo `127.0.0.1`, `::1`, `localhost` y el cliente de pruebas `testclient`. No hay `CORSMiddleware`. Uvicorn se arranca en `127.0.0.1`, no en `0.0.0.0`. [src/config.py](src/config.py) solo acepta el host `127.0.0.1`, el puerto `5434` y la base `rag_chatbot`.

Las credenciales viven en `.env`, excluido por [.gitignore](.gitignore). [sql/03_security.sql](sql/03_security.sql) crea los roles sin contraseña. Las respuestas de error no devuelven trazas ni secretos.

## Instalación y configuración

Los comandos se ejecutan desde la raíz del repositorio. Sustituir los valores de [.env.example](.env.example) antes de arrancar servicios. No versionar `.env` ni incluir claves, contraseñas o identificadores reales de proyectos cloud.

```bash
python -m venv .venv
```

En un entorno Unix:

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
```

En Windows PowerShell, el activador es `.venv\Scripts\Activate.ps1`. [requirements.txt](requirements.txt) ya declara el índice de wheels CPU de PyTorch; no instalar el wheel CUDA de `torch`.

Copiar la plantilla y completar las contraseñas locales y la configuración propia de Vertex AI:

```bash
cp .env.example .env
```

En Windows puede usarse `copy .env.example .env`.

Variables que la aplicación lee y valida:

| Variable | Valor exigido o función |
| --- | --- |
| `POSTGRES_USER` | `rag_admin` |
| `POSTGRES_PASSWORD` | Contraseña local del administrador. No se documenta aquí. |
| `POSTGRES_DB` | `rag_chatbot` |
| `POSTGRES_HOST` | `127.0.0.1` |
| `POSTGRES_PORT` | `5434` |
| `APP_DB_NAME` | `rag_chatbot` |
| `APP_DB_HOST` | `127.0.0.1` |
| `APP_DB_PORT` | `5434` |
| `RAG_EMPRESA_N_USER` | `rag_empresa_1`, `rag_empresa_2` o `rag_empresa_3` |
| `RAG_EMPRESA_N_PASSWORD` | Contraseña local de ese rol. Debe coincidir con la configurada en PostgreSQL. |
| `RAG_EMPRESA_N_ID` | `1`, `2` o `3`, de forma coherente con el rol. |
| `RAG_EMPRESA_N_NAME` | `Hornos Alba`, `Clínica Sonrisa` o `Ruta Norte`. |
| `VERTEX_PROJECT` | Identificador del proyecto propio autorizado. |
| `VERTEX_LOCATION` | Región configurada para ese proyecto. El ejemplo usa `us`. |
| `VERTEX_MODEL` | Identificador de modelo. El ejemplo usa `gemini-3.1-flash-lite`. |

La autenticación de Gemini es ADC. No añadir una clave de API al archivo.

## PostgreSQL con Docker Compose

[docker-compose.yml](docker-compose.yml) fija la base `rag_chatbot`, el contenedor `rag-chatbot-db` y la publicación `127.0.0.1:5434:5432`. El nombre del proyecto Compose es `thepower-rag-chatbot`.

```bash
docker compose --env-file .env up -d
docker compose ps
```

Cuando el servicio esté sano, aplicar los scripts en orden con `psql`, conectado como `rag_admin` a `rag_chatbot`:

```bash
psql -h 127.0.0.1 -p 5434 -U rag_admin -d rag_chatbot -f sql/01_extensions.sql
psql -h 127.0.0.1 -p 5434 -U rag_admin -d rag_chatbot -f sql/02_schema.sql
psql -h 127.0.0.1 -p 5434 -U rag_admin -d rag_chatbot -f sql/03_security.sql
```

El primer script crea la extensión `vector` si no existe. El segundo crea o completa el esquema y aborta si la base contiene el esquema antiguo con filas. El tercero crea los roles, concede `SELECT` y configura RLS. No inserta documentos ni fragmentos.

Las contraseñas de los roles de empresa se configuran fuera de los archivos versionados, por ejemplo con `\password` dentro de `psql`. Deben coincidir con `RAG_EMPRESA_N_PASSWORD` y no deben copiarse al repositorio. Repetir [sql/03_security.sql](sql/03_security.sql) no restablece esas contraseñas ni borra datos.

## Preparación del modelo de embeddings

El código carga la revisión `e8f8c211226b894fcb81acc59f3b34ba3efd5f42` desde la caché local de Hugging Face. `local_files_only=True` impide descargarla durante la ingesta o una consulta. La revisión debe estar disponible antes de ejecutar el módulo.

La comprobación no abre PostgreSQL ni llama a Gemini:

```bash
python -m src.embeddings
```

Debe mostrar el modelo, la revisión fijada, el dispositivo CPU, 384 dimensiones, el tipo `float32` y una norma L2 de 1.

## Ingesta documental

La ingesta es idempotente. Genera los embeddings antes de abrir la transacción y solo confirma si el corpus, el contrato y los conteos cuadran. No llama a Gemini y no debe apuntar a otra base.

```bash
python -m src.ingest
```

El resumen impreso incluye empresas, documentos, fragmentos, dimensiones, modelo, revisión y el resultado de la transacción. Para el corpus actual los totales esperados son 3 empresas, 16 documentos y 121 fragmentos: 91, 15 y 15.

[scripts/build_corpus.py](scripts/build_corpus.py) solo regenera ficheros de `data/corpus/`. No instala dependencias, no calcula embeddings y no sustituye a `python -m src.ingest`.

## FastAPI y acceso a la WEB

```bash
python -m src.api
```

Uvicorn arranca en `127.0.0.1:8000` sin recarga automática. Si existe `frontend/`, la aplicación monta ese directorio en `/`.

- Aplicación: <http://127.0.0.1:8000/>
- Documentación interactiva: <http://127.0.0.1:8000/docs>

La página muestra solo la sección Chatbot RAG, el selector de empresa y el aviso de que esa selección no autentica. El botón de aislamiento llama a `POST /api/aislamiento`; la pregunta de esa demostración está fijada en el servidor.

## Endpoints disponibles

| Método | Ruta | Función |
| --- | --- | --- |
| `GET` | `/api/health` | Comprueba PostgreSQL con los tres roles de empresa. No comprueba Gemini. |
| `GET` | `/api/empresas` | Devuelve los identificadores y nombres públicos, con el aviso de demostración. |
| `POST` | `/api/consulta` | Recupera, genera, valida citas y devuelve evidencias, fuentes y duración. |
| `POST` | `/api/aislamiento` | Ejecuta en el servidor la pregunta fija de guardería para Hornos Alba y Clínica Sonrisa. |

`POST /api/consulta` acepta exclusivamente este cuerpo, sin campos adicionales:

```json
{
  "empresa_id": 1,
  "pregunta": "¿Cuántos días laborables de vacaciones me corresponden por cada año trabajado?",
  "top_k": 3
}
```

`empresa_id` es el entero 1, 2 o 3. `top_k` es el entero 3, 4 o 5. La raíz `/` sirve la WEB y `/docs` sirve la documentación generada por FastAPI. No hay endpoints de catálogo, estadísticas, recuperación independiente ni evaluación.

## Pruebas y resultados reales

### Suite offline de esta versión

Ejecución de la versión definitiva, sin la suite de integración de seguridad y sin llamadas reales a Gemini:

```bash
python -m pytest -q --ignore=tests/test_security.py
python -m pip check
git diff --check
```

Resultado registrado: **282 pruebas superadas en 178,85 segundos**. `pip check` no encontró dependencias rotas. `git diff --check` terminó sin errores de formato; solo aparecieron avisos previos de finales de línea en archivos que ya tenían esa diferencia.

### Suite de seguridad anterior

Una ejecución anterior de [tests/test_security.py](tests/test_security.py) superó **155 pruebas en 74 segundos**. Esa suite no se ha repetido sobre esta versión con el corpus poblado. No debe sumarse a las 282 pruebas offline ni presentarse como una verificación conjunta de la entrega actual.

### Cinco consultas desde la WEB

Las cinco preguntas se realizaron en una misma conversación de la WEB definitiva, con Hornos Alba seleccionada y Top-K 3. Son una demostración funcional de esa conversación, no una evaluación estadística de precisión, recall, fidelidad o ausencia de alucinaciones.

| Pregunta | Respuesta obtenida | Fuente citada | Similitud | Duración |
| --- | --- | --- | --- | ---: |
| ¿Cuántos días laborables de vacaciones me corresponden por cada año trabajado? | 23 días laborables por año natural completo | Política de vacaciones, fragmento 3 | 0,7375 | 30,046 s |
| ¿Cuáles son los horarios de los tres turnos de trabajo? | Mañana 06:00–14:00, tarde 14:00–22:00, noche 22:00–06:00 | Turnos y horarios, fragmento 1 | 0,6989 | 22,899 s |
| ¿Cuánto dura el permiso por matrimonio? | 15 días naturales consecutivos, no fraccionables ni compensables económicamente | Permisos y licencias, fragmento 2 | 0,8294 | 21,928 s |
| ¿Cuántas horas de formación anual me corresponden? | 10 horas para obrador y expedición, 8 para oficinas | Formación y desarrollo profesional, fragmento 2 | 0,6677 | 23,013 s |
| ¿Qué plan de pensiones ofrece la empresa? | No tengo esa información. | Ninguna | No aplica | 20,475 s |

Resultados observados en esa conversación:

- 5 consultas con el comportamiento esperado.
- 4 respuestas documentadas.
- 1 abstención correcta.
- 15 fragmentos recuperados acumulados.
- 0 fragmentos ajenos.
- 4 citas documentales acumuladas.
- Tiempo medio: 23,6722 segundos.

Esos tiempos incluyen la llamada a Gemini en el entorno utilizado. No son un límite del índice ni un objetivo de latencia.

### Correspondencia con el corpus

Las cuatro respuestas positivas condensan pasajes que sí están en los documentos citados:

- [data/corpus/hornos_alba/01_vacaciones.pdf](data/corpus/hornos_alba/01_vacaciones.pdf), sección «2. Saldo anual»: «El saldo ordinario es de veintitrés días laborables por cada año natural completo.»
- [data/corpus/hornos_alba/02_turnos.md](data/corpus/hornos_alba/02_turnos.md), sección «Turnos y pausa»: el turno de mañana va de las seis a las catorce, el de tarde de las catorce a las veintidós y el de noche de las veintidós a las seis.
- [data/corpus/hornos_alba/04_permisos_licencias.pdf](data/corpus/hornos_alba/04_permisos_licencias.pdf), sección «2. Matrimonio y pareja de hecho»: «quince días naturales consecutivos y no puede partirse ni cambiarse por dinero.»
- [data/corpus/hornos_alba/06_formacion.md](data/corpus/hornos_alba/06_formacion.md), sección «Mínimos y compensación»: «diez horas anuales para obrador y expedición, y de ocho horas para oficinas.»

La quinta pregunta no tiene respaldo: el corpus de Hornos Alba no describe un plan de pensiones. La abstención es la respuesta prevista. La captura muestra, además, que la recuperación de esa pregunta devolvió fragmentos de otros documentos propios; el sistema no los citó.

La captura visible formula las respuestas con más detalle que el resumen de la tabla. Por ejemplo, la primera respuesta en pantalla dice «Te corresponden veintitrés días laborables de vacaciones por cada año natural completo trabajado.» El hecho citado coincide con el PDF; el añadido «trabajado» es una formulación de la respuesta, no una frase literal del documento.

## Evidencias visuales

![Conversación completa del Chatbot RAG](evidencias/06_chatbot_rag_conversacion_completa.png)

Conversación de Hornos Alba con Top-K 3: cuatro respuestas citadas y la abstención sobre el plan de pensiones. El panel derecho corresponde a la quinta respuesta, con 3 fragmentos recuperados, 0 fuentes citadas, 0 fragmentos ajenos y 20,475 s.

![Demostración de aislamiento multiempresa](evidencias/05_aislamiento_multiempresa.png)

Demostración servida por `POST /api/aislamiento` para la pregunta fija de guardería. Hornos Alba se abstiene y Clínica Sonrisa responde con su propio documento. La captura registra 10 de 10 comprobaciones y ningún fragmento ajeno. Es una evidencia de aislamiento, independiente de las cinco consultas de la tabla anterior.

No hay otras imágenes en [evidencias/](evidencias/).

## Limitaciones actuales

- El selector de empresa es una demostración local. No autentica al usuario ni debe usarse como mecanismo de autorización. En un despliegue real, el servidor tendría que determinar la empresa mediante autenticación y autorización propias.
- El aislamiento documental aplicado por el sistema se apoya en roles PostgreSQL, Row-Level Security y el filtro explícito de la consulta. No depende del texto de la pregunta ni de la respuesta del modelo.
- El historial de conversación se guarda en el navegador para la empresa seleccionada. No se envía como memoria conversacional al modelo: cada generación recibe la pregunta actual y los fragmentos recuperados para ella.
- La recuperación semántica ordena por similitud y puede devolver fragmentos propios pero irrelevantes, como se observa en la abstención de la captura.
- La abstención depende de la evidencia recuperada y de la validación posterior de la respuesta. No demuestra por sí sola que el corpus completo carezca de la información ni que el modelo no pueda equivocarse en otra pregunta.
- Los tiempos observados corresponden al entorno de ejecución utilizado, con generación remota incluida. No caracterizan otro hardware, otra región ni otro modelo.
- La suite de seguridad no se ha vuelto a ejecutar contra la base poblada de esta versión.
- La búsqueda es exacta y suficiente para 121 fragmentos. No hay índice aproximado ni se ha medido su comportamiento con un corpus mayor.
