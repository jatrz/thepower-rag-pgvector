"""API local de demostración del RAG multiempresa.

El selector de empresa no autentica a nadie. En producción, empresa_id debe
proceder de una identidad autenticada por el servidor, nunca de un formulario
ni de la pregunta. Esta aplicación solo debe escucharse en 127.0.0.1.

No usa la conexión administrativa, no abre CORS y no monta un frontend que
todavía no existe. Las operaciones síncronas del RAG se ejecutan fuera del
event loop.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from typing import Any, Literal

from starlette.exceptions import HTTPException as StarletteHTTPException

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.config import (
    BASE_DATOS_ESPERADA,
    BASES_DATOS_PROHIBIDAS,
    ConfiguracionError,
    ids_empresa,
    rol_de_empresa,
)
from src.database import ErrorConexion, conexion_empresa
from src.documentos import (
    AislamientoDocumental,
    DocumentoNoEncontrado,
    DocumentosError,
    estadisticas,
    listar_documentos,
    metadatos_de_fragmentos,
    obtener_documento,
)
from src.ingest import EMPRESAS_ESPERADAS
from src.instrumentacion import ETAPAS

HOST_LOCAL = "127.0.0.1"
PUERTO_LOCAL = 8002
# Por debajo de la ventana de 128 tokens del modelo de embeddings.
MAX_CARACTERES_PREGUNTA = 240
_CLIENTES_LOCALES = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})
RESULTADO_VERIFICADO = "AISLAMIENTO MULTIEMPRESA VERIFICADO"
RESULTADO_NO_VERIFICADO = "AISLAMIENTO NO VERIFICADO"
AVISO_DEMO = (
    "El selector de empresa es una función de demostración local. "
    "No autentica al usuario ni sustituye a una identidad de servidor."
)
TOP_K_PERMITIDOS = (3, 4, 5)
_PATRON_DOCUMENTO = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class ErrorAPI(Exception):
    """Error controlado que puede mostrarse sin trazas ni secretos."""

    def __init__(self, estado: int, detalle: str) -> None:
        self.estado = estado
        self.detalle = detalle
        super().__init__(detalle)


class EmpresaResumen(BaseModel):
    """Identidad pública de una empresa. No incluye roles ni credenciales."""

    model_config = ConfigDict(extra="forbid")

    id: int
    nombre: str


class EmpresasRespuesta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    empresas: list[EmpresaResumen]
    aviso: str


class SaludPostgreSQL(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conectado: bool
    modo: Literal["roles_de_empresa"]
    administrador: Literal[False]
    empresas_comprobadas: list[int]


class SaludRespuesta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    estado: Literal["ok", "no_disponible"]
    postgresql: SaludPostgreSQL
    tecnologias: list[str]
    gemini_comprobado: Literal[False]
    aviso: str


class ConsultaEntrada(BaseModel):
    """Petición estricta. Los campos extra y los tipos coercibles se rechazan."""

    model_config = ConfigDict(extra="forbid", strict=True)

    empresa_id: Literal[1, 2, 3]
    pregunta: str = Field(min_length=1, max_length=MAX_CARACTERES_PREGUNTA)
    top_k: Literal[3, 4, 5] = 3
    motor: Literal["legado", "basico", "crag"] = "legado"
    reranking: bool = False

    @field_validator("empresa_id", mode="before")
    @classmethod
    def _empresa_id_estricto(cls, valor: object) -> int:
        """Rechaza el tipo original antes de que Pydantic convierta bool o float."""
        if type(valor) is not int or valor not in (1, 2, 3):
            raise ValueError("empresa_id debe ser un entero válido: 1, 2 o 3.")
        return valor

    @field_validator("empresa_id")
    @classmethod
    def _empresa_conocida(cls, empresa_id: int) -> int:
        if empresa_id not in ids_empresa():
            raise ValueError("Identificador de empresa no admitido.")
        return empresa_id

    @field_validator("motor", mode="before")
    @classmethod
    def _motor_estricto(cls, valor: object) -> str:
        """Rechaza bool y otros tipos antes de la coerción de Literal."""
        if type(valor) is not str or valor not in ("legado", "basico", "crag"):
            raise ValueError("motor debe ser legado, basico o crag.")
        return valor

    @field_validator("top_k", mode="before")
    @classmethod
    def _top_k_estricto(cls, valor: object) -> int:
        """Rechaza bool, cadenas, flotantes, nulos y valores fuera de 3, 4 o 5."""
        if type(valor) is not int or valor not in TOP_K_PERMITIDOS:
            raise ValueError("top_k debe ser un entero: 3, 4 o 5.")
        return valor

    @field_validator("reranking", mode="before")
    @classmethod
    def _reranking_estricto(cls, valor: object) -> bool:
        if type(valor) is not bool:
            raise ValueError("reranking debe ser un booleano.")
        return valor

    @field_validator("pregunta")
    @classmethod
    def _pregunta_util(cls, pregunta: str) -> str:
        limpia = pregunta.strip()
        if not limpia:
            raise ValueError("La pregunta no puede estar vacía.")
        if len(limpia) > MAX_CARACTERES_PREGUNTA:
            raise ValueError("La pregunta es excesivamente larga.")
        if "\x00" in limpia:
            raise ValueError("La pregunta contiene caracteres no admitidos.")
        return limpia


class FragmentoConsulta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    empresa_id: int
    documento_id: str
    titulo: str
    numero: int
    similitud: float
    texto: str
    version: str | None = None
    categoria: str | None = None
    seccion: str | None = None
    formato: str | None = None
    numero_paginas: int | None = None
    pagina_inicio: int | None = None
    pagina_fin: int | None = None


class FuenteConsulta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    empresa_id: int
    documento_id: str
    titulo: str
    numero: int
    version: str | None = None
    categoria: str | None = None
    seccion: str | None = None
    formato: str | None = None
    numero_paginas: int | None = None
    pagina_inicio: int | None = None
    pagina_fin: int | None = None


class EtapaRespuesta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: str
    ejecutada: bool
    duracion_s: float | None


class PipelineRespuesta(BaseModel):
    """Etapas medidas y tiempo total. Las no ejecutadas no tienen duración."""

    model_config = ConfigDict(extra="forbid")

    etapas: list[EtapaRespuesta]
    duracion_etapas_s: float | None
    duracion_total_s: float


class ConsultaRespuesta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    empresa_id: int
    nombre_empresa: str
    pregunta: str
    respuesta: str
    documentos_recuperados: list[str]
    fragmentos_propios: int
    fragmentos_ajenos: int
    similitudes: list[float]
    fragmentos: list[FragmentoConsulta]
    fuentes: list[FuenteConsulta]
    duracion_s: float
    top_k: int
    pipeline: PipelineRespuesta
    motor: Literal["legado", "basico", "crag"] = "legado"
    traza: dict[str, Any] | None = None


class ComprobacionAislamiento(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: str
    correcta: bool


class ResultadoAislamientoEmpresa(BaseModel):
    model_config = ConfigDict(extra="forbid")

    empresa_id: int
    nombre_empresa: str
    respuesta: str
    documentos_recuperados: list[str]
    fragmentos_propios: int
    fragmentos_ajenos: int
    fuentes: list[FuenteConsulta]
    comprobaciones: list[ComprobacionAislamiento]
    duracion_s: float
    correcta: bool


class AislamientoRespuesta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pregunta: str
    empresas: list[ResultadoAislamientoEmpresa]
    duracion_s: float
    aislamiento_verificado: bool
    resultado_global: str


class DocumentoListado(BaseModel):
    model_config = ConfigDict(extra="forbid")

    empresa_id: int
    documento_id: str
    titulo: str
    version: str
    categoria: str
    formato: str
    origen: str
    numero_paginas: int | None
    fragmentos: int


class DocumentosRespuesta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    empresa_id: int
    nombre_empresa: str
    documentos: list[DocumentoListado]
    aviso: str


class FragmentoDetalleRespuesta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    empresa_id: int
    chunk_id: str
    numero: int
    seccion: str | None
    pagina_inicio: int | None
    pagina_fin: int | None
    texto: str
    texto_embedding: str
    tokens_texto: int
    tokens_embedding: int
    tokens_solapamiento: int


class DocumentoDetalleRespuesta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    empresa_id: int
    nombre_empresa: str
    documento_id: str
    titulo: str
    version: str
    categoria: str
    formato: str
    origen: str
    numero_paginas: int | None
    fragmentos: list[FragmentoDetalleRespuesta]
    aviso: str


class RangoTokensRespuesta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    minimo: int | None
    maximo: int | None
    media: float | None


class DistribucionRespuesta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clave: str
    documentos: int


class ContratoRespuesta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    modelo: str
    revision: str
    longitud_maxima: int
    tipo_datos: str
    normalizacion: str


class EstadisticasRespuesta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    empresa_id: int
    nombre_empresa: str
    documentos: int
    fragmentos: int
    por_formato: list[DistribucionRespuesta]
    por_categoria: list[DistribucionRespuesta]
    tokens_texto: RangoTokensRespuesta
    tokens_embedding: RangoTokensRespuesta
    tokens_solapamiento: RangoTokensRespuesta
    dimensiones_embedding: int
    contrato_vectorial: ContratoRespuesta
    aviso: str


class FragmentoRecuperado(BaseModel):
    model_config = ConfigDict(extra="forbid")

    posicion: int
    empresa_id: int
    documento_id: str
    titulo: str
    numero: int
    similitud: float
    texto: str
    version: str | None = None
    categoria: str | None = None
    seccion: str | None = None
    formato: str | None = None
    numero_paginas: int | None = None
    pagina_inicio: int | None = None
    pagina_fin: int | None = None


class RecuperacionRespuesta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    empresa_id: int
    nombre_empresa: str
    pregunta: str
    top_k: int
    fragmentos: list[FragmentoRecuperado]
    duracion_s: float
    pipeline: PipelineRespuesta


class EvaluacionConfiguracionEntrada(BaseModel):
    """Evaluación de recuperación. No admite campos ni tipos coercibles."""

    model_config = ConfigDict(extra="forbid", strict=True)

    empresa_id: Literal[1, 2, 3]
    configuracion: Literal[3, 4, 5] = 3

    @field_validator("empresa_id", mode="before")
    @classmethod
    def _empresa_id_estricto(cls, valor: object) -> int:
        if type(valor) is not int or valor not in (1, 2, 3):
            raise ValueError("empresa_id debe ser un entero válido: 1, 2 o 3.")
        return valor

    @field_validator("configuracion", mode="before")
    @classmethod
    def _configuracion_estricta(cls, valor: object) -> int:
        if type(valor) is not int or valor not in TOP_K_PERMITIDOS:
            raise ValueError("configuracion debe ser un entero: 3, 4 o 5.")
        return valor


class ComparativaEntrada(BaseModel):
    """La comparativa de 30 llamadas solo arranca con el booleano true."""

    model_config = ConfigDict(extra="forbid", strict=True)

    empresa_id: Literal[1, 2, 3]
    confirmar: bool

    @field_validator("empresa_id", mode="before")
    @classmethod
    def _empresa_id_estricto(cls, valor: object) -> int:
        if type(valor) is not int or valor not in (1, 2, 3):
            raise ValueError("empresa_id debe ser un entero válido: 1, 2 o 3.")
        return valor

    @field_validator("confirmar", mode="before")
    @classmethod
    def _confirmacion_estricta(cls, valor: object) -> bool:
        if type(valor) is not bool:
            raise ValueError("confirmar debe ser un booleano.")
        return valor


class EvaluacionGeneracionEntrada(EvaluacionConfiguracionEntrada):
    """La generación solo arranca si confirmar es el booleano true."""

    confirmar: bool

    @field_validator("confirmar", mode="before")
    @classmethod
    def _confirmacion_estricta(cls, valor: object) -> bool:
        if type(valor) is not bool:
            raise ValueError("confirmar debe ser un booleano.")
        return valor


def crear_aplicacion() -> FastAPI:
    """Construye la API sin montar directorios de frontend inexistentes."""
    aplicacion = FastAPI(
        title="thepower-rag-pgvector",
        version="1.0.0",
        description=(
            "Demostración local del aislamiento multiempresa. "
            "Elegir una empresa en la interfaz no constituye autenticación. "
            "El servidor debe permanecer en 127.0.0.1."
        ),
    )
    aplicacion.middleware("http")(_solo_clientes_locales)
    aplicacion.add_exception_handler(ErrorAPI, _gestionar_error_api)
    aplicacion.add_exception_handler(RequestValidationError, _gestionar_validacion)
    aplicacion.add_exception_handler(Exception, _gestionar_error_inesperado)
    aplicacion.add_api_route("/api/health", salud, methods=["GET"], response_model=SaludRespuesta)
    aplicacion.add_api_route(
        "/api/empresas",
        listar_empresas,
        methods=["GET"],
        response_model=EmpresasRespuesta,
    )
    aplicacion.add_api_route(
        "/api/consulta",
        consultar,
        methods=["POST"],
        response_model=ConsultaRespuesta,
    )
    aplicacion.add_api_route("/api/pipeline/grafos", grafos_pipeline, methods=["GET"])
    aplicacion.add_api_route("/api/evaluacion/comparativa", comparativa_empresa, methods=["GET"])
    aplicacion.add_api_route("/api/evaluacion/reranking", evaluacion_reranking_persistida, methods=["GET"])
    aplicacion.add_api_route("/api/evaluacion/comparativa", ejecutar_comparativa_api, methods=["POST"])
    aplicacion.add_api_route(
        "/api/aislamiento",
        demostrar_aislamiento,
        methods=["POST"],
        response_model=AislamientoRespuesta,
    )
    aplicacion.add_api_route(
        "/api/documentos",
        listar_catalogo,
        methods=["GET"],
        response_model=DocumentosRespuesta,
    )
    aplicacion.add_api_route(
        "/api/documentos/{documento_id}",
        detallar_documento,
        methods=["GET"],
        response_model=DocumentoDetalleRespuesta,
    )
    aplicacion.add_api_route(
        "/api/estadisticas",
        resumir_estadisticas,
        methods=["GET"],
        response_model=EstadisticasRespuesta,
    )
    aplicacion.add_api_route(
        "/api/recuperacion",
        recuperar,
        methods=["POST"],
        response_model=RecuperacionRespuesta,
    )
    aplicacion.add_api_route("/api/evaluacion/golden", golden_empresa, methods=["GET"])
    aplicacion.add_api_route("/api/evaluacion/plan", plan_evaluacion, methods=["GET"])
    aplicacion.add_api_route("/api/evaluacion/resultados", resultados_evaluacion, methods=["GET"])
    aplicacion.add_api_route(
        "/api/evaluacion/resultados/{identificador}",
        resultado_evaluacion,
        methods=["GET"],
    )
    aplicacion.add_api_route("/api/evaluacion/recuperacion", evaluar_recuperacion_api, methods=["POST"])
    aplicacion.add_api_route("/api/evaluacion/generacion", evaluar_generacion_api, methods=["POST"])
    # El HTML se añadirá en frontend/ y se montará aquí. Ahora el directorio
    # no existe y no debe crearse ni montarse.
    _montar_frontend_si_existe(aplicacion)
    return aplicacion


async def salud() -> SaludRespuesta | JSONResponse:
    """Comprueba PostgreSQL con roles de empresa. No llama a Gemini."""
    try:
        comprobadas = await run_in_threadpool(_comprobar_postgresql)
    except Exception:
        cuerpo = SaludRespuesta(
            estado="no_disponible",
            postgresql=SaludPostgreSQL(
                conectado=False,
                modo="roles_de_empresa",
                administrador=False,
                empresas_comprobadas=[],
            ),
            tecnologias=["PostgreSQL", "pgvector", "RLS", "Gemini"],
            gemini_comprobado=False,
            aviso=(
                "No se pudo comprobar PostgreSQL con los roles de empresa. "
                "Gemini no se ha comprobado."
            ),
        )
        return JSONResponse(status_code=503, content=cuerpo.model_dump())
    return SaludRespuesta(
        estado="ok",
        postgresql=SaludPostgreSQL(
            conectado=True,
            modo="roles_de_empresa",
            administrador=False,
            empresas_comprobadas=comprobadas,
        ),
        tecnologias=["PostgreSQL", "pgvector", "RLS", "Gemini"],
        gemini_comprobado=False,
        aviso="Gemini figura como tecnología del sistema, pero este endpoint no lo comprueba.",
    )


async def listar_empresas() -> EmpresasRespuesta:
    """Devuelve solo identificadores y nombres públicos."""
    return EmpresasRespuesta(
        empresas=[
            EmpresaResumen(id=empresa_id, nombre=EMPRESAS_ESPERADAS[empresa_id])
            for empresa_id in ids_empresa()
        ],
        aviso=AVISO_DEMO,
    )


async def consultar(entrada: ConsultaEntrada) -> ConsultaRespuesta:
    """Ejecuta el motor pedido fuera del event loop y oculta fragmentos ajenos."""
    if entrada.motor in {"basico", "crag"} and entrada.top_k != 4:
        raise ErrorAPI(422, "Los sistemas de referencia usan Top-K fijo 4.")
    if entrada.reranking and entrada.motor != "crag":
        raise ErrorAPI(422, "El reranking solo puede solicitarse con Corrective RAG.")
    try:
        resultado, metadatos, traza = await run_in_threadpool(
            _consultar,
            entrada.empresa_id,
            entrada.pregunta,
            entrada.top_k,
            entrada.motor,
            entrada.reranking,
        )
    except ErrorAPI:
        raise
    except Exception as exc:
        raise ErrorAPI(503, _detalle_seguro(exc)) from None
    respuesta = _respuesta_consulta(resultado, entrada.top_k, metadatos)
    return respuesta.model_copy(update={"motor": entrada.motor, "traza": traza})


async def evaluacion_reranking_persistida() -> dict[str, Any]:
    """Lee la evaluación ya escrita. No ejecuta PostgreSQL, Gemini ni Tavily."""
    from src.config import RAIZ_PROYECTO

    ruta = RAIZ_PROYECTO / "evidencias" / "resultados_reranking.json"
    if not ruta.is_file():
        return {
            "estado": "no_disponible",
            "aviso": "No hay una evaluación de reranking persistida. No se inventan métricas.",
        }
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ErrorAPI(503, "No se pudo leer la evaluación de reranking.") from exc
    if not isinstance(datos, dict):
        raise ErrorAPI(503, "La evaluación de reranking persistida no es válida.")
    return datos


async def grafos_pipeline() -> dict[str, Any]:
    """Devuelve el grafo compilado. No ejecuta nodos ni servicios."""
    from src.portal_v3 import grafos_publicos

    try:
        return await run_in_threadpool(grafos_publicos)
    except Exception as exc:
        raise ErrorAPI(503, "No se pudo leer el grafo compilado.") from exc


async def comparativa_empresa(
    empresa_id: str | None = None,
    comparativa_id: str | None = None,
) -> dict[str, Any]:
    """Muestra la comparativa persistida o quince filas pendientes."""
    from src.portal_v3 import vista_comparativa

    identificador = _empresa_de_consulta(empresa_id)
    if comparativa_id is not None and not comparativa_id.startswith("comparativa-"):
        raise ErrorAPI(422, "El identificador de comparativa no es válido.")

    def leer() -> dict[str, Any]:
        return vista_comparativa(identificador, None, comparativa_id)

    try:
        return await run_in_threadpool(leer)
    except KeyError as exc:
        raise ErrorAPI(404, "No existe esa comparativa.") from exc
    except Exception as exc:
        raise ErrorAPI(503, _detalle_evaluacion(exc)) from None


async def ejecutar_comparativa_api(entrada: ComparativaEntrada) -> dict[str, Any]:
    """Treinta consultas reales solo con confirmación. No se llama desde las pruebas."""
    if entrada.confirmar is not True:
        raise ErrorAPI(422, "La comparativa real exige confirmación explícita.")
    from src.portal_v3 import cerrar_comparativa, iniciar_comparativa

    try:
        iniciar_comparativa(entrada.empresa_id)
    except RuntimeError as exc:
        raise ErrorAPI(409, "Ya hay una comparativa en curso para esta empresa.") from exc
    try:
        return await run_in_threadpool(_comparativa_real, entrada.empresa_id)
    except ErrorAPI:
        raise
    except Exception as exc:
        raise ErrorAPI(503, "La comparativa no pudo completarse.") from exc
    finally:
        cerrar_comparativa(entrada.empresa_id)


async def listar_catalogo(empresa_id: str | None = None) -> DocumentosRespuesta:
    """Lista los documentos visibles para la empresa seleccionada."""
    identificador = _empresa_de_consulta(empresa_id)
    try:
        documentos = await run_in_threadpool(listar_documentos, identificador)
    except ErrorAPI:
        raise
    except Exception as exc:
        raise _error_documental(exc) from None
    if any(documento.empresa_id != identificador for documento in documentos):
        raise ErrorAPI(500, "Se detectó un documento de otra empresa. No se devuelve contenido.")
    return DocumentosRespuesta(
        empresa_id=identificador,
        nombre_empresa=EMPRESAS_ESPERADAS[identificador],
        documentos=[
            DocumentoListado(
                empresa_id=documento.empresa_id,
                documento_id=documento.documento_id,
                titulo=documento.titulo,
                version=documento.version,
                categoria=documento.categoria,
                formato=documento.formato,
                origen=documento.origen,
                numero_paginas=documento.numero_paginas,
                fragmentos=documento.fragmentos,
            )
            for documento in documentos
            if documento.empresa_id == identificador
        ],
        aviso=AVISO_DEMO,
    )


async def detallar_documento(
    documento_id: str,
    empresa_id: str | None = None,
) -> DocumentoDetalleRespuesta:
    """Devuelve un documento propio. Uno ajeno o inexistente responde 404."""
    identificador = _empresa_de_consulta(empresa_id)
    if not _documento_admitido(documento_id):
        raise ErrorAPI(404, "Documento no encontrado.")
    try:
        documento = await run_in_threadpool(obtener_documento, identificador, documento_id)
    except DocumentoNoEncontrado as exc:
        raise ErrorAPI(404, "Documento no encontrado.") from exc
    except ErrorAPI:
        raise
    except Exception as exc:
        raise _error_documental(exc) from None
    if documento.empresa_id != identificador or any(
        fragmento.empresa_id != identificador for fragmento in documento.fragmentos
    ):
        raise ErrorAPI(500, "Se detectó un documento de otra empresa. No se devuelve contenido.")
    return DocumentoDetalleRespuesta(
        empresa_id=documento.empresa_id,
        nombre_empresa=EMPRESAS_ESPERADAS[identificador],
        documento_id=documento.documento_id,
        titulo=documento.titulo,
        version=documento.version,
        categoria=documento.categoria,
        formato=documento.formato,
        origen=documento.origen,
        numero_paginas=documento.numero_paginas,
        fragmentos=[
            FragmentoDetalleRespuesta(
                empresa_id=fragmento.empresa_id,
                chunk_id=fragmento.chunk_id,
                numero=fragmento.numero,
                seccion=fragmento.seccion,
                pagina_inicio=fragmento.pagina_inicio,
                pagina_fin=fragmento.pagina_fin,
                texto=fragmento.texto,
                texto_embedding=fragmento.texto_embedding,
                tokens_texto=fragmento.tokens_texto,
                tokens_embedding=fragmento.tokens_embedding,
                tokens_solapamiento=fragmento.tokens_solapamiento,
            )
            for fragmento in documento.fragmentos
        ],
        aviso=AVISO_DEMO,
    )


async def resumir_estadisticas(empresa_id: str | None = None) -> EstadisticasRespuesta:
    """Agrega el catálogo visible. No consulta como administrador."""
    identificador = _empresa_de_consulta(empresa_id)
    try:
        resumen = await run_in_threadpool(estadisticas, identificador)
    except ErrorAPI:
        raise
    except Exception as exc:
        raise _error_documental(exc) from None
    if resumen.empresa_id != identificador:
        raise ErrorAPI(500, "Se detectó una estadística de otra empresa. No se devuelve contenido.")
    return EstadisticasRespuesta(
        empresa_id=resumen.empresa_id,
        nombre_empresa=EMPRESAS_ESPERADAS[identificador],
        documentos=resumen.documentos,
        fragmentos=resumen.fragmentos,
        por_formato=[
            DistribucionRespuesta(clave=item.clave, documentos=item.documentos)
            for item in resumen.por_formato
        ],
        por_categoria=[
            DistribucionRespuesta(clave=item.clave, documentos=item.documentos)
            for item in resumen.por_categoria
        ],
        tokens_texto=_rango(resumen.tokens_texto),
        tokens_embedding=_rango(resumen.tokens_embedding),
        tokens_solapamiento=_rango(resumen.tokens_solapamiento),
        dimensiones_embedding=resumen.contrato.dimensiones,
        contrato_vectorial=ContratoRespuesta(
            modelo=resumen.contrato.modelo,
            revision=resumen.contrato.revision,
            longitud_maxima=resumen.contrato.longitud_maxima,
            tipo_datos=resumen.contrato.tipo_datos,
            normalizacion=resumen.contrato.normalizacion,
        ),
        aviso=AVISO_DEMO,
    )


async def recuperar(entrada: ConsultaEntrada) -> RecuperacionRespuesta:
    """Recupera fragmentos sin llamar a Gemini."""
    try:
        cuerpo = await run_in_threadpool(
            _recuperar,
            entrada.empresa_id,
            entrada.pregunta,
            entrada.top_k,
        )
    except ErrorAPI:
        raise
    except Exception as exc:
        raise ErrorAPI(503, _detalle_seguro(exc)) from None
    return cuerpo


async def demostrar_aislamiento() -> AislamientoRespuesta:
    """Repite la demostración real de guardería sin lanzar procesos externos."""
    inicio = time.perf_counter()
    try:
        empresas = await run_in_threadpool(_ejecutar_aislamiento)
    except ErrorAPI:
        raise
    except Exception as exc:
        raise ErrorAPI(503, _detalle_seguro(exc)) from None
    verificado = all(empresa.correcta for empresa in empresas) and len(empresas) == 2
    return AislamientoRespuesta(
        pregunta=_pregunta_aislamiento(),
        empresas=empresas,
        duracion_s=round(time.perf_counter() - inicio, 3),
        aislamiento_verificado=verificado,
        resultado_global=RESULTADO_VERIFICADO if verificado else RESULTADO_NO_VERIFICADO,
    )


async def golden_empresa(empresa_id: str | None = None) -> dict[str, Any]:
    """Devuelve solo los casos de la empresa. No incluye otras empresas ni textos de fragmentos."""
    identificador = _empresa_de_consulta(empresa_id)
    try:
        return await run_in_threadpool(_golden_publico, identificador)
    except ErrorAPI:
        raise
    except Exception as exc:
        raise ErrorAPI(503, _detalle_evaluacion(exc)) from None


async def plan_evaluacion(empresa_id: str | None = None) -> dict[str, Any]:
    """Informa el máximo de llamadas a Gemini sin realizar ninguna."""
    identificador = _empresa_de_consulta(empresa_id)
    try:
        return await run_in_threadpool(_plan_publico, identificador)
    except ErrorAPI:
        raise
    except Exception as exc:
        raise ErrorAPI(503, _detalle_evaluacion(exc)) from None


async def evaluar_recuperacion_api(entrada: EvaluacionConfiguracionEntrada) -> dict[str, Any]:
    """Evalúa la recuperación real. Un fallo de infraestructura no produce calidad cero."""
    try:
        return await run_in_threadpool(_ejecutar_evaluacion_recuperacion, entrada.empresa_id, entrada.configuracion)
    except ErrorAPI:
        raise
    except Exception as exc:
        raise ErrorAPI(503, _detalle_evaluacion(exc)) from None


async def evaluar_generacion_api(entrada: EvaluacionGeneracionEntrada) -> dict[str, Any]:
    """Evalúa la generación solo con confirmación explícita."""
    try:
        return await run_in_threadpool(
            _ejecutar_evaluacion_generacion,
            entrada.empresa_id,
            entrada.configuracion,
            entrada.confirmar,
        )
    except ErrorAPI:
        raise
    except Exception as exc:
        raise ErrorAPI(503, _detalle_evaluacion(exc)) from None


async def resultados_evaluacion(empresa_id: str | None = None) -> dict[str, Any]:
    """Lista ejecuciones locales de la empresa solicitada."""
    identificador = _empresa_de_consulta(empresa_id)
    try:
        return await run_in_threadpool(_listar_resultados_publicos, identificador)
    except ErrorAPI:
        raise
    except Exception as exc:
        raise ErrorAPI(503, _detalle_evaluacion(exc)) from None


async def resultado_evaluacion(identificador: str, empresa_id: str | None = None) -> dict[str, Any]:
    """Lee un resultado propio. Uno ajeno o ausente es indistinguible."""
    empresa = _empresa_de_consulta(empresa_id)
    try:
        return await run_in_threadpool(_resultado_publico, identificador, empresa)
    except ErrorAPI:
        raise
    except Exception as exc:
        raise ErrorAPI(404, "Resultado no disponible.") from exc


def _golden_publico(empresa_id: int) -> dict[str, Any]:
    from src.evaluacion import cargar_golden

    golden = cargar_golden()
    casos = golden.de_empresa(empresa_id)
    documentos = [documento for documento in golden.documentos if int(documento["empresa_id"]) == empresa_id]
    return {
        "empresa_id": empresa_id,
        "nombre_empresa": EMPRESAS_ESPERADAS[empresa_id],
        "version": golden.version,
        "estado": golden.estado,
        "criterio_relevancia": golden.criterio,
        "huella_corpus": golden.huella_corpus,
        "documentos": [
            {
                "documento_id": documento["documento_id"],
                "titulo": documento["titulo"],
                "version": documento["version"],
                "categoria": documento["categoria"],
            }
            for documento in documentos
        ],
        "casos": [
            {
                "id": caso.id,
                "tipo": caso.tipo,
                "pregunta": caso.pregunta,
                "respuesta_esperada": caso.respuesta_esperada,
                "hechos": list(caso.hechos),
                "referencias": [
                    {
                        "chunk_id": referencia.chunk_id,
                        "documento_id": referencia.documento_id,
                        "numero": referencia.numero,
                        "relevancia": referencia.relevancia,
                    }
                    for referencia in caso.referencias
                ],
            }
            for caso in casos
        ],
        "respondibles": sum(caso.respondible for caso in casos),
        "no_respondibles": sum(not caso.respondible for caso in casos),
        "aviso": AVISO_DEMO + " El Golden Set es una propuesta asistida pendiente de revisión humana.",
    }


def _plan_publico(empresa_id: int) -> dict[str, Any]:
    from src.evaluacion import CONFIGURACIONES, cargar_golden, plan_generacion

    plan = plan_generacion(cargar_golden(), empresa_id, CONFIGURACIONES)
    plan["aviso"] = "Este plan no llama a Gemini."
    return plan


def _ejecutar_evaluacion_recuperacion(empresa_id: int, configuracion: int) -> dict[str, Any]:
    from src.embeddings import EMBEDDING_DIM, LONGITUD_MAXIMA_EFECTIVA, MODEL_NAME, MODEL_REVISION
    from src.evaluacion import (
        EvaluacionError,
        cargar_golden,
        evaluar_recuperacion,
        guardar_resultado,
        validar_huellas_vivas,
    )
    from src.documentos import huellas_documentales, identificar_fragmentos
    from src.retrieval import buscar

    golden = cargar_golden()
    _exigir_corpus(golden, empresa_id, huellas_documentales, identificar_fragmentos)
    def recuperar(pregunta: str, k: int) -> list[dict[str, Any]]:
        encontrados = buscar(empresa_id, pregunta, k)
        return [
            {
                "empresa_id": pieza.empresa_id,
                "documento_id": pieza.documento_id,
                "numero": pieza.numero,
                "similitud": pieza.similitud,
            }
            for pieza in encontrados
        ]
    try:
        resultado = evaluar_recuperacion(
            golden,
            empresa_id,
            configuracion,
            recuperar,
            _identificador_evaluacion(),
            _contrato_declarado(MODEL_NAME, MODEL_REVISION, EMBEDDING_DIM, LONGITUD_MAXIMA_EFECTIVA),
        )
    except EvaluacionError as exc:
        raise ErrorAPI(503, _detalle_evaluacion(exc)) from exc
    guardar_resultado(resultado)
    return resultado


def _ejecutar_evaluacion_generacion(empresa_id: int, configuracion: int, confirmar: bool) -> dict[str, Any]:
    from src.embeddings import EMBEDDING_DIM, LONGITUD_MAXIMA_EFECTIVA, MODEL_NAME, MODEL_REVISION
    from src.evaluacion import (
        EvaluacionError,
        cargar_golden,
        evaluar_generacion,
        guardar_resultado,
        plan_generacion,
    )
    from src.documentos import huellas_documentales, identificar_fragmentos
    from src.rag import responder

    golden = cargar_golden()
    if confirmar is not True:
        plan = plan_generacion(golden, empresa_id, (configuracion,))
        raise ErrorAPI(
            422,
            "La generación exige confirmación explícita. "
            f"Máximo de llamadas a Gemini: {plan['llamadas_maximas_totales']}.",
        )
    _exigir_corpus(golden, empresa_id, huellas_documentales, identificar_fragmentos)
    from src.rag import configuracion_vertex

    try:
        modelo = configuracion_vertex().modelo
    except Exception as exc:
        raise ErrorAPI(503, "No se pudo validar el modelo de generación. No se asigna calidad cero.") from exc

    def generar(pregunta: str, k: int) -> dict[str, Any]:
        resultado = responder(empresa_id, pregunta, k)
        if resultado.empresa_id != empresa_id:
            raise EvaluacionError("Se generó contenido de otra empresa.")
        llamado = bool(resultado.fragmentos)
        if resultado.pipeline is not None:
            llamado = any(
                etapa.nombre == "generacion_gemini" and etapa.ejecutada
                for etapa in resultado.pipeline.etapas
            )
        return {
            "respuesta": resultado.respuesta,
            "fragmentos": [
                {"empresa_id": pieza.empresa_id, "documento_id": pieza.documento_id, "numero": pieza.numero}
                for pieza in resultado.fragmentos
            ],
            "fuentes": [
                {"empresa_id": fuente.empresa_id, "documento_id": fuente.documento_id, "numero": fuente.numero}
                for fuente in resultado.fuentes
            ],
            "gemini_llamado": llamado,
        }

    try:
        resultado = evaluar_generacion(
            golden,
            empresa_id,
            configuracion,
            generar,
            _identificador_evaluacion(),
            _contrato_declarado(MODEL_NAME, MODEL_REVISION, EMBEDDING_DIM, LONGITUD_MAXIMA_EFECTIVA),
            modelo,
            True,
        )
    except EvaluacionError as exc:
        raise ErrorAPI(503, _detalle_evaluacion(exc)) from exc
    guardar_resultado(resultado)
    return resultado


def _exigir_corpus(golden: object, empresa_id: int, huellas_fn: object, identificar_fn: object) -> None:
    from src.evaluacion import EvaluacionError, validar_huellas_vivas

    try:
        huellas = huellas_fn(empresa_id)
        validar_huellas_vivas(golden, empresa_id, huellas)
        esperados = [
            referencia.chunk_id
            for caso in golden.de_empresa(empresa_id)
            for referencia in caso.referencias
        ]
        encontrados = identificar_fn(empresa_id, esperados)
    except EvaluacionError as exc:
        raise ErrorAPI(409, "El corpus visible no coincide con el Golden Set. No se calculan métricas.") from exc
    except Exception as exc:
        raise ErrorAPI(503, "No se pudo comprobar el corpus. No se asigna calidad cero.") from exc
    for caso in golden.de_empresa(empresa_id):
        for referencia in caso.referencias:
            if encontrados.get(referencia.chunk_id) != (referencia.documento_id, referencia.numero):
                raise ErrorAPI(409, "El corpus visible no coincide con el Golden Set. No se calculan métricas.")


def _listar_resultados_publicos(empresa_id: int) -> dict[str, Any]:
    from src.evaluacion import listar_resultados

    return {
        "empresa_id": empresa_id,
        "resultados": [
            {
                "id": item.get("id"),
                "modo": item.get("modo"),
                "configuracion": item.get("configuracion"),
                "creado_en": item.get("creado_en"),
                "metricas": item.get("metricas"),
                "abstencion": item.get("abstencion"),
                "fidelidad_semantica": item.get("fidelidad_semantica"),
                "llamadas_gemini": item.get("llamadas_gemini"),
            }
            for item in listar_resultados(empresa_id)
            if item.get("empresa_id") == empresa_id
        ],
    }


def _resultado_publico(identificador: str, empresa_id: int) -> dict[str, Any]:
    from src.evaluacion import EvaluacionError, obtener_resultado

    try:
        return obtener_resultado(identificador, empresa_id)
    except EvaluacionError as exc:
        raise ErrorAPI(404, "Resultado no disponible.") from exc


def _identificador_evaluacion() -> str:
    return "ev-" + uuid.uuid4().hex


def _contrato_declarado(modelo: str, revision: str, dimensiones: int, longitud: int) -> dict[str, Any]:
    return {
        "modelo": modelo,
        "revision": revision,
        "dimensiones": dimensiones,
        "longitud_maxima": longitud,
        "tipo_datos": "float32",
        "normalizacion": "l2",
        "verificado_por_busqueda": True,
    }


def _detalle_evaluacion(exc: Exception) -> str:
    if isinstance(exc, ErrorAPI):
        return exc.detalle
    texto = _detalle_seguro(exc)
    if "calidad cero" in str(exc):
        return "La evaluación no pudo completarse. No se asigna calidad cero."
    return texto


def main() -> None:
    """Arranca Uvicorn solo en el bucle local. No debe usarse con 0.0.0.0."""
    import uvicorn

    uvicorn.run(app, host=HOST_LOCAL, port=PUERTO_LOCAL, reload=False, access_log=False)


def _comprobar_postgresql() -> list[int]:
    """Abre una conexión de solo lectura por empresa. Nunca usa rag_admin."""
    comprobadas: list[int] = []
    for empresa_id in ids_empresa():
        rol_esperado = rol_de_empresa(empresa_id)
        try:
            with conexion_empresa(empresa_id) as conexion:
                conexion.rollback()
                with conexion.cursor() as cursor:
                    cursor.execute("SET TRANSACTION READ ONLY")
                    cursor.execute("SELECT current_user, current_database()")
                    fila = cursor.fetchone()
        except ErrorConexion as exc:
            raise ErrorAPI(503, "No se pudo conectar con PostgreSQL mediante un rol de empresa.") from exc
        if (
            fila is None
            or fila[0] != rol_esperado
            or fila[1] != BASE_DATOS_ESPERADA
            or fila[1] in BASES_DATOS_PROHIBIDAS
        ):
            raise ErrorAPI(503, "La comprobación de PostgreSQL no superó el aislamiento de roles.")
        comprobadas.append(empresa_id)
    if comprobadas != list(ids_empresa()):
        raise ErrorAPI(503, "No se comprobaron todas las empresas.")
    return comprobadas


def _comparativa_real(empresa_id: int) -> dict[str, Any]:
    """Treinta llamadas de EventHub. No repite una ejecución completa."""
    if empresa_id != 1:
        raise ErrorAPI(422, "La comparativa de 30 consultas solo está definida para EventHub.")
    from src.crag.grafo import ejecutar_crag
    from src.portal_v3 import ejecutar_comparativa
    from src.rag import responder_basico

    def crag(identificador: int, pregunta: str) -> object:
        return ejecutar_crag(
            identificador,
            pregunta,
            permitir_servicios_reales=True,
        )

    return ejecutar_comparativa(empresa_id, responder_basico, crag)


def _consultar(
    empresa_id: int,
    pregunta: str,
    top_k: int,
    motor: str = "legado",
    reranking: bool = False,
) -> tuple[object, dict[tuple[str, int], object], dict[str, Any] | None]:
    from src.portal_v3 import traza_basica, traza_crag
    from src.rag import responder, responder_basico

    try:
        if motor == "basico":
            resultado = responder_basico(empresa_id, pregunta)
            traza: dict[str, Any] | None = traza_basica(resultado.pipeline)
        elif motor == "crag":
            crudo = _ejecutar_crag_real(empresa_id, pregunta, reranking=reranking)
            traza = traza_crag(crudo)
            resultado = _vista_crag(crudo)
        else:
            resultado = responder(empresa_id, pregunta, top_k=top_k)
            traza = None
    except ValueError as exc:
        raise ErrorAPI(422, "La pregunta supera la longitud admitida por el modelo.") from exc
    except (ConfiguracionError, ErrorConexion) as exc:
        raise ErrorAPI(503, "No se pudo consultar la empresa solicitada.") from exc
    except Exception as exc:
        raise ErrorAPI(503, _detalle_seguro(exc)) from exc
    _rechazar_si_hay_ajenos(resultado)
    try:
        metadatos = metadatos_de_fragmentos(
            empresa_id,
            [(fragmento.documento_id, fragmento.numero) for fragmento in resultado.fragmentos],
        )
    except AislamientoDocumental as exc:
        raise ErrorAPI(500, "Se detectó un fragmento de otra empresa. No se devuelve contenido.") from exc
    except (DocumentosError, ConfiguracionError, ErrorConexion) as exc:
        raise ErrorAPI(503, "No se pudo consultar la empresa solicitada.") from exc
    return resultado, metadatos, traza


def _ejecutar_crag_real(empresa_id: int, pregunta: str, *, reranking: bool = False) -> object:
    from src.crag.grafo import CragError, ejecutar_crag

    try:
        return ejecutar_crag(
            empresa_id,
            pregunta,
            permitir_servicios_reales=True,
            reranking=reranking,
        )
    except CragError as exc:
        raise ErrorAPI(503, "No se pudo ejecutar Corrective RAG.") from exc


def _vista_crag(resultado: object) -> object:
    """Adapta CRAG al contrato de consulta sin ocultar errores de proveedor."""
    from types import SimpleNamespace

    fragmentos = tuple(
        SimpleNamespace(
            empresa_id=item["empresa_id"],
            documento_id=item["documento_id"],
            titulo=item["titulo"],
            numero=item["numero"],
            similitud=float(item["similitud"]),
            texto=item["texto"],
        )
        for item in resultado.fragmentos
    )
    fuentes = tuple(
        SimpleNamespace(
            empresa_id=fuente.empresa_id,
            documento_id=fuente.documento_id,
            titulo=fuente.titulo,
            numero=fuente.numero,
        )
        for fuente in resultado.fuentes_internas
    )
    return SimpleNamespace(
        empresa_id=resultado.empresa_id,
        nombre_empresa=resultado.nombre_empresa,
        pregunta=resultado.pregunta,
        respuesta=resultado.respuesta or "",
        fragmentos=fragmentos,
        fuentes=fuentes,
        duracion_s=resultado.duracion_total_s,
        pipeline=None,
        relevantes=resultado.relevantes,
        irrelevantes=resultado.irrelevantes,
        fuentes_externas=resultado.fuentes_externas,
        consulta_reescrita=resultado.consulta_reescrita,
        ruta=resultado.ruta,
        decision=resultado.decision,
        nodos=resultado.nodos,
        busqueda_externa=resultado.busqueda_externa,
        proveedor_busqueda=resultado.proveedor_busqueda,
        resultados_obtenidos=resultado.resultados_obtenidos,
        resultados_aceptados=resultado.resultados_aceptados,
        fuentes_internas=resultado.fuentes_internas,
        llamadas_gemini=resultado.llamadas_gemini,
        busquedas_externas=resultado.busquedas_externas,
        abstencion=resultado.abstencion,
        errores=resultado.errores,
        duracion_total_s=resultado.duracion_total_s,
    )


def _ejecutar_aislamiento() -> list[ResultadoAislamientoEmpresa]:
    from src.demo_aislamiento import PREGUNTA, _comprobar, _documentos, _recuento
    from src.rag import responder

    resultados: list[ResultadoAislamientoEmpresa] = []
    for empresa_id in (1, 2):
        try:
            resultado = responder(empresa_id, PREGUNTA)
        except Exception as exc:
            raise ErrorAPI(503, "No se pudo completar la demostración de aislamiento.") from exc
        _rechazar_si_hay_ajenos(resultado)
        propios, ajenos = _recuento(resultado)
        comprobaciones = [
            ComprobacionAislamiento(nombre=nombre, correcta=correcta)
            for nombre, correcta in _comprobar(resultado)
        ]
        resultados.append(
            ResultadoAislamientoEmpresa(
                empresa_id=resultado.empresa_id,
                nombre_empresa=resultado.nombre_empresa,
                respuesta=resultado.respuesta,
                documentos_recuperados=list(_documentos(resultado)),
                fragmentos_propios=propios,
                fragmentos_ajenos=ajenos,
                fuentes=_fuentes(resultado),
                comprobaciones=comprobaciones,
                duracion_s=round(resultado.duracion_s, 3),
                correcta=all(item.correcta for item in comprobaciones) and ajenos == 0,
            )
        )
    return resultados


def _respuesta_consulta(
    resultado: object,
    top_k: int,
    metadatos: dict[tuple[str, int], object],
) -> ConsultaRespuesta:
    _rechazar_si_hay_ajenos(resultado)
    from src.demo_aislamiento import _documentos, _recuento

    propios, ajenos = _recuento(resultado)
    fragmentos = _fragmentos_propios(resultado, metadatos)
    return ConsultaRespuesta(
        empresa_id=resultado.empresa_id,
        nombre_empresa=resultado.nombre_empresa,
        pregunta=resultado.pregunta,
        respuesta=resultado.respuesta,
        documentos_recuperados=list(_documentos(resultado)),
        fragmentos_propios=propios,
        fragmentos_ajenos=ajenos,
        similitudes=[fragmento.similitud for fragmento in fragmentos],
        fragmentos=fragmentos,
        fuentes=_fuentes(resultado, metadatos),
        duracion_s=round(resultado.duracion_s, 3),
        top_k=top_k,
        pipeline=_pipeline_publico(resultado),
    )


def _fragmentos_propios(
    resultado: object,
    metadatos: dict[tuple[str, int], object],
) -> list[FragmentoConsulta]:
    return [
        FragmentoConsulta(
            empresa_id=fragmento.empresa_id,
            documento_id=fragmento.documento_id,
            titulo=fragmento.titulo,
            numero=fragmento.numero,
            similitud=round(float(fragmento.similitud), 6),
            texto=fragmento.texto,
            **_campos_metadatos(metadatos.get((fragmento.documento_id, fragmento.numero))),
        )
        for fragmento in resultado.fragmentos
        if fragmento.empresa_id == resultado.empresa_id
    ]


def _fuentes(
    resultado: object,
    metadatos: dict[tuple[str, int], object] | None = None,
) -> list[FuenteConsulta]:
    mapa = {} if metadatos is None else metadatos
    return [
        FuenteConsulta(
            empresa_id=fuente.empresa_id,
            documento_id=fuente.documento_id,
            titulo=fuente.titulo,
            numero=fuente.numero,
            **_campos_metadatos(mapa.get((fuente.documento_id, fuente.numero))),
        )
        for fuente in resultado.fuentes
        if fuente.empresa_id == resultado.empresa_id
    ]


def _rechazar_si_hay_ajenos(resultado: object) -> None:
    """Impide serializar contenido de otra empresa, aunque la recuperación falle."""
    if any(fragmento.empresa_id != resultado.empresa_id for fragmento in resultado.fragmentos):
        raise ErrorAPI(500, "Se detectó un fragmento de otra empresa. No se devuelve contenido.")
    if any(fuente.empresa_id != resultado.empresa_id for fuente in resultado.fuentes):
        raise ErrorAPI(500, "Se detectó una fuente de otra empresa. No se devuelve contenido.")


def _pregunta_aislamiento() -> str:
    from src.demo_aislamiento import PREGUNTA

    return PREGUNTA


def _recuperar(empresa_id: int, pregunta: str, top_k: int) -> RecuperacionRespuesta:
    """Busca sin generación. El tiempo total incluye la lectura de metadatos."""
    from src.instrumentacion import RegistroEtapas
    from src.retrieval import RecuperacionError, buscar

    inicio = time.perf_counter()
    registro = RegistroEtapas()
    try:
        resultados = buscar(empresa_id, pregunta, top_k=top_k, registro=registro)
    except (RecuperacionError, ConfiguracionError, ErrorConexion) as exc:
        raise ErrorAPI(503, "No se pudo consultar la empresa solicitada.") from exc
    if any(fragmento.empresa_id != empresa_id for fragmento in resultados):
        raise ErrorAPI(500, "Se detectó un fragmento de otra empresa. No se devuelve contenido.")
    registro.omitir("preparacion_contexto", "generacion_gemini", "validacion_respuesta")
    try:
        metadatos = metadatos_de_fragmentos(
            empresa_id,
            [(fragmento.documento_id, fragmento.numero) for fragmento in resultados],
        )
    except AislamientoDocumental as exc:
        raise ErrorAPI(500, "Se detectó un fragmento de otra empresa. No se devuelve contenido.") from exc
    except (DocumentosError, ConfiguracionError, ErrorConexion) as exc:
        raise ErrorAPI(503, "No se pudo consultar la empresa solicitada.") from exc
    duracion = time.perf_counter() - inicio
    return RecuperacionRespuesta(
        empresa_id=empresa_id,
        nombre_empresa=EMPRESAS_ESPERADAS[empresa_id],
        pregunta=pregunta.strip(),
        top_k=top_k,
        fragmentos=[
            FragmentoRecuperado(
                posicion=posicion,
                empresa_id=fragmento.empresa_id,
                documento_id=fragmento.documento_id,
                titulo=fragmento.titulo,
                numero=fragmento.numero,
                similitud=round(float(fragmento.similitud), 6),
                texto=fragmento.texto,
                **_campos_metadatos(metadatos.get((fragmento.documento_id, fragmento.numero))),
            )
            for posicion, fragmento in enumerate(resultados, start=1)
        ],
        duracion_s=round(duracion, 6),
        pipeline=_pipeline_de_registro(registro.cerrar(duracion)),
    )


def _empresa_de_consulta(valor: str | None) -> int:
    if type(valor) is not str or valor not in {"1", "2", "3"}:
        raise ErrorAPI(422, "Los datos de entrada no son válidos.")
    identificador = int(valor)
    if identificador not in ids_empresa():
        raise ErrorAPI(422, "Los datos de entrada no son válidos.")
    return identificador


def _documento_admitido(documento_id: str) -> bool:
    return (
        isinstance(documento_id, str)
        and len(documento_id) <= 80
        and _PATRON_DOCUMENTO.fullmatch(documento_id) is not None
    )


def _campos_metadatos(meta: object | None) -> dict[str, object]:
    if meta is None:
        return {
            "version": None,
            "categoria": None,
            "seccion": None,
            "formato": None,
            "numero_paginas": None,
            "pagina_inicio": None,
            "pagina_fin": None,
        }
    return {
        "version": meta.version,
        "categoria": meta.categoria,
        "seccion": meta.seccion,
        "formato": meta.formato,
        "numero_paginas": meta.numero_paginas,
        "pagina_inicio": meta.pagina_inicio,
        "pagina_fin": meta.pagina_fin,
    }


def _rango(rango: object) -> RangoTokensRespuesta:
    return RangoTokensRespuesta(
        minimo=rango.minimo,
        maximo=rango.maximo,
        media=None if rango.media is None else round(rango.media, 6),
    )


def _pipeline_publico(resultado: object) -> PipelineRespuesta:
    pipeline = getattr(resultado, "pipeline", None)
    if pipeline is None:
        return PipelineRespuesta(
            etapas=[
                EtapaRespuesta(nombre=nombre, ejecutada=False, duracion_s=None)
                for nombre in ETAPAS
            ],
            duracion_etapas_s=None,
            duracion_total_s=round(float(resultado.duracion_s), 6),
        )
    return _pipeline_de_registro(pipeline)


def _pipeline_de_registro(pipeline: object) -> PipelineRespuesta:
    return PipelineRespuesta(
        etapas=[
            EtapaRespuesta(
                nombre=etapa.nombre,
                ejecutada=etapa.ejecutada,
                duracion_s=_redondear(etapa.duracion_s),
            )
            for etapa in pipeline.etapas
        ],
        duracion_etapas_s=_redondear(pipeline.duracion_etapas_s),
        duracion_total_s=_duracion_total(pipeline.duracion_total_s),
    )


def _redondear(valor: float | None) -> float | None:
    if valor is None:
        return None
    return round(valor, 6)


def _duracion_total(valor: float) -> float:
    medida = _redondear(valor)
    if medida is None:
        raise ErrorAPI(500, "No se pudo medir la duración de la consulta.")
    return medida


def _error_documental(exc: Exception) -> ErrorAPI:
    if isinstance(exc, ErrorAPI):
        return exc
    if isinstance(exc, AislamientoDocumental):
        return ErrorAPI(500, "Se detectó un documento de otra empresa. No se devuelve contenido.")
    return ErrorAPI(503, "No se pudo consultar la empresa solicitada.")


def _montar_frontend_si_existe(aplicacion: FastAPI) -> None:
    """Deja preparada la ruta estática, pero no crea ni monta un directorio ausente."""
    from src.config import RAIZ_PROYECTO

    directorio = RAIZ_PROYECTO / "frontend"
    if not directorio.is_dir():
        return
    from fastapi.staticfiles import StaticFiles

    aplicacion.mount("/", StaticFiles(directory=directorio, html=True), name="frontend")


async def _solo_clientes_locales(request: Request, call_next: object) -> object:
    cliente = request.client.host if request.client is not None else ""
    if cliente not in _CLIENTES_LOCALES:
        return JSONResponse(
            status_code=403,
            content={"detalle": "Esta demostración solo acepta conexiones locales."},
        )
    return await call_next(request)


async def _gestionar_error_api(_request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, ErrorAPI):
        return JSONResponse(status_code=500, content={"detalle": "Error interno."})
    return JSONResponse(status_code=exc.estado, content={"detalle": exc.detalle})


async def _gestionar_validacion(_request: Request, exc: Exception) -> JSONResponse:
    errores: list[dict[str, str]] = []
    if isinstance(exc, RequestValidationError):
        for error in exc.errors():
            campo = ".".join(str(parte) for parte in error.get("loc", ()) if parte != "body")
            errores.append({"campo": campo or "cuerpo", "mensaje": "Valor no admitido."})
    return JSONResponse(
        status_code=422,
        content={"detalle": "Los datos de entrada no son válidos.", "errores": errores},
    )


async def _gestionar_error_inesperado(_request: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, StarletteHTTPException):
        return JSONResponse(status_code=exc.status_code, content={"detalle": "Petición no admitida."})
    return JSONResponse(
        status_code=500,
        content={"detalle": "Error interno. No se muestran trazas ni configuración."},
    )


def _detalle_seguro(exc: Exception) -> str:
    if isinstance(exc, ErrorAPI):
        return exc.detalle
    if isinstance(exc, (ConfiguracionError, ErrorConexion)):
        return "No se pudo usar la configuración de la empresa."
    nombre = type(exc).__name__
    if nombre in {"RagError", "RecuperacionError", "ValueError"}:
        return "No se pudo completar la consulta con la empresa solicitada."
    return "Error interno. No se muestran trazas ni configuración."


# Una sola instancia, creada cuando ya existen middleware y manejadores.
app = crear_aplicacion()
aplicacion = app


if __name__ == "__main__":
    main()
