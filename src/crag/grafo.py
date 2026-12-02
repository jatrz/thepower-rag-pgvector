"""Grafo LangGraph de Corrective RAG.

La ruta directa solo se toma cuando todos los fragmentos recuperados han sido
clasificados como relevantes y hay al menos uno. Cualquier irrelevante, o una
recuperación vacía, sigue la ruta correctiva. La similitud no decide la ruta.
"""

from __future__ import annotations

import os
import time
from collections.abc import Mapping
from contextlib import contextmanager

from langgraph.graph import END, START, StateGraph

from src.config import ConfiguracionError, rol_de_empresa
from src.crag.busqueda import resolver_proveedor_produccion
from src.crag.estado import (
    EstadoCrag,
    FuenteExterna,
    FuenteInterna,
    ResultadoCrag,
)
from src.crag.nodos import (
    Dependencias,
    buscar_web,
    evaluar_documentos,
    generar,
    recuperar,
    reescribir_consulta,
    reranking,
)
from src.instrumentacion import RegistroEtapas
from src.ingest import EMPRESAS_ESPERADAS
from src.rag import SIN_INFORMACION, TOP_K_REFERENCIA, RagError, configuracion_vertex
from src.retrieval import buscar

NODOS = (
    "recuperar",
    "reranking",
    "evaluar_documentos",
    "reescribir_consulta",
    "buscar_web",
    "generar",
)
_TELEMETRIA = ("LANGCHAIN_TRACING_V2", "LANGSMITH_TRACING")


class CragError(RuntimeError):
    """La ejecución no puede completarse sin inventar una respuesta."""


def construir_grafo(deps: Dependencias):
    """Compila el StateGraph real. Las dependencias quedan cerradas por ejecución."""
    grafo = StateGraph(EstadoCrag)
    grafo.add_node("recuperar", _medir("recuperar", lambda estado: recuperar(estado, deps)))
    grafo.add_node("reranking", _medir("reranking", lambda estado: reranking(estado, deps)))
    grafo.add_node(
        "evaluar_documentos",
        _medir("evaluar_documentos", lambda estado: evaluar_documentos(estado, deps)),
    )
    grafo.add_node(
        "reescribir_consulta",
        _medir("reescribir_consulta", lambda estado: reescribir_consulta(estado, deps)),
    )
    grafo.add_node("buscar_web", _medir("buscar_web", lambda estado: buscar_web(estado, deps)))
    grafo.add_node("generar", _medir("generar", lambda estado: generar(estado, deps)))
    grafo.add_edge(START, "recuperar")
    grafo.add_conditional_edges(
        "recuperar",
        decision_reranking,
        {"reranking": "reranking", "evaluar": "evaluar_documentos"},
    )
    grafo.add_edge("reranking", "evaluar_documentos")
    grafo.add_conditional_edges(
        "evaluar_documentos",
        decision_condicional,
        {
            "directa": "generar",
            "correctiva": "reescribir_consulta",
            "error": END,
        },
    )
    grafo.add_edge("reescribir_consulta", "buscar_web")
    grafo.add_edge("buscar_web", "generar")
    grafo.add_edge("generar", END)
    return grafo.compile()


def decision_condicional(state: EstadoCrag) -> str:
    """Traduce la evaluación ya validada. No consulta similitudes ni servicios."""
    if state.get("error_fatal"):
        return "error"
    if state.get("ruta") == "directa":
        return "directa"
    return "correctiva"


def decision_reranking(state: EstadoCrag) -> str:
    """Activa el nodo solo si la ejecución lo solicitó. Un error previo no lo finge."""
    if state.get("error_fatal") or state.get("reranking_solicitado") is not True:
        return "evaluar"
    return "reranking"


def diagrama_mermaid() -> str:
    """Representación del grafo compilado, no de un dibujo mantenido a mano."""
    return construir_grafo(_dependencias_inertes()).get_graph().draw_mermaid()


def ejecutar_crag(
    empresa_id: int,
    pregunta: str,
    *,
    dependencias: Dependencias | None = None,
    permitir_servicios_reales: bool = False,
    reranking: bool = False,
) -> ResultadoCrag:
    """Ejecuta una pregunta de una empresa. El estado no se reutiliza."""
    if type(empresa_id) is not int:
        raise CragError("empresa_id debe ser un entero conocido.")
    if not isinstance(pregunta, str) or not pregunta.strip():
        raise CragError("La pregunta debe ser una cadena no vacía.")
    try:
        rol_de_empresa(empresa_id)
    except ConfiguracionError as exc:
        raise CragError("La empresa no tiene un rol de consulta.") from exc
    if dependencias is None:
        if permitir_servicios_reales is not True:
            raise CragError("Los servicios reales requieren autorización explícita.")
        dependencias = dependencias_produccion(reranking=reranking)
    inicio = time.perf_counter()
    compilado = construir_grafo(dependencias)
    with _sin_telemetria_externa():
        final = compilado.invoke(
            _estado_inicial(empresa_id, pregunta.strip(), reranking=reranking),
            config={"recursion_limit": 12},
        )
    return _resultado(final, time.perf_counter() - inicio)


def dependencias_produccion(*, reranking: bool = False) -> Dependencias:
    """Recupera con el rol de empresa. No abre el administrador ni simula la web."""
    configuracion_vertex()
    proveedor, motivo = resolver_proveedor_produccion()
    limite = 10 if reranking else TOP_K_REFERENCIA

    def recuperar_empresa(empresa_id: int, pregunta: str):
        registro = RegistroEtapas()
        resultados = buscar(empresa_id, pregunta, top_k=limite, registro=registro)
        recuperar_empresa.tiempos = {
            etapa.nombre: float(etapa.duracion_s)
            for etapa in registro._etapas
            if etapa.ejecutada and etapa.duracion_s is not None
        }
        return resultados

    recuperar_empresa.tiempos = None
    return Dependencias(
        recuperar=recuperar_empresa,
        completar=_completar_gemini,
        proveedor=proveedor,
        motivo_busqueda=motivo,
        limite_recuperacion=limite,
    )


def _estado_inicial(empresa_id: int, pregunta: str, *, reranking: bool = False) -> EstadoCrag:
    return {
        "empresa_id": empresa_id,
        "nombre_empresa": EMPRESAS_ESPERADAS.get(empresa_id, str(empresa_id)),
        "pregunta": pregunta,
        "consulta_reescrita": None,
        "fragmentos": [],
        "evaluaciones": [],
        "relevantes": [],
        "irrelevantes": [],
        "resultados_externos": [],
        "busqueda_externa": "no_ejecutada",
        "ruta": None,
        "decision": None,
        "respuesta": "",
        "fuentes_internas": [],
        "fuentes_externas": [],
        "nodos": [],
        "duraciones": {},
        "llamadas_gemini": 0,
        "busquedas_externas": 0,
        "proveedor_busqueda": None,
        "resultados_obtenidos": 0,
        "resultados_aceptados": 0,
        "informe_busqueda": None,
        "errores": [],
        "abstencion": False,
        "error_fatal": False,
        "reranking_solicitado": reranking is True,
        "candidatos": [],
        "informe_reranking": None,
        "tiempos_recuperacion": None,
    }


def _medir(nombre: str, funcion):
    def nodo(state: EstadoCrag) -> dict[str, object]:
        inicio = time.perf_counter()
        try:
            cambio = dict(funcion(state))
        except Exception:
            cambio = {
                "error_fatal": True,
                "abstencion": True,
                "respuesta": SIN_INFORMACION,
                "errores": list(state.get("errores") or []) + [f"{nombre}: ErrorInesperado"],
                "ruta": "error",
                "decision": f"error: {nombre}",
            }
        duracion = max(0.0, time.perf_counter() - inicio)
        nodos = [dict(item) for item in state.get("nodos") or []]
        nodos.append({"nombre": nombre, "orden": len(nodos) + 1, "duracion_s": duracion})
        cambio["nodos"] = nodos
        duraciones = dict(state.get("duraciones") or {})
        duraciones[nombre] = duracion
        cambio["duraciones"] = duraciones
        return cambio

    nodo.__name__ = nombre
    return nodo


def _resultado(estado: Mapping[str, object], duracion_total_s: float) -> ResultadoCrag:
    empresa_id = estado.get("empresa_id")
    if type(empresa_id) is not int:
        raise CragError("El estado final no conserva la empresa.")
    fuentes_internas = tuple(
        FuenteInterna(
            empresa_id=int(fuente["empresa_id"]),
            documento_id=str(fuente["documento_id"]),
            titulo=str(fuente["titulo"]),
            numero=int(fuente["numero"]),
        )
        for fuente in estado.get("fuentes_internas") or []
        if isinstance(fuente, Mapping)
    )
    fuentes_externas = tuple(
        FuenteExterna(titulo=str(fuente["titulo"]), url=str(fuente["url"]))
        for fuente in estado.get("fuentes_externas") or []
        if isinstance(fuente, Mapping)
    )
    return ResultadoCrag(
        empresa_id=empresa_id,
        nombre_empresa=str(estado.get("nombre_empresa") or ""),
        pregunta=str(estado.get("pregunta") or ""),
        consulta_reescrita=estado.get("consulta_reescrita")
        if isinstance(estado.get("consulta_reescrita"), str)
        else None,
        respuesta=str(estado.get("respuesta") or SIN_INFORMACION),
        ruta=estado.get("ruta") if isinstance(estado.get("ruta"), str) else None,
        decision=estado.get("decision") if isinstance(estado.get("decision"), str) else None,
        abstencion=estado.get("abstencion") is True or estado.get("respuesta") == SIN_INFORMACION,
        fragmentos=tuple(estado.get("fragmentos") or []),
        relevantes=tuple(estado.get("relevantes") or []),
        irrelevantes=tuple(estado.get("irrelevantes") or []),
        resultados_externos=tuple(estado.get("resultados_externos") or []),
        fuentes_internas=fuentes_internas,
        fuentes_externas=fuentes_externas,
        nodos=tuple(estado.get("nodos") or []),
        llamadas_gemini=int(estado.get("llamadas_gemini") or 0),
        busquedas_externas=int(estado.get("busquedas_externas") or 0),
        busqueda_externa=str(estado.get("busqueda_externa") or "no_ejecutada"),
        proveedor_busqueda=(
            str(estado.get("proveedor_busqueda"))
            if isinstance(estado.get("proveedor_busqueda"), str)
            else None
        ),
        resultados_obtenidos=int(estado.get("resultados_obtenidos") or 0),
        resultados_aceptados=int(estado.get("resultados_aceptados") or 0),
        informe_busqueda=(
            dict(estado.get("informe_busqueda"))
            if isinstance(estado.get("informe_busqueda"), dict)
            else None
        ),
        errores=tuple(str(error) for error in estado.get("errores") or []),
        duracion_total_s=duracion_total_s,
        reranking_solicitado=estado.get("reranking_solicitado") is True,
        informe_reranking=(
            dict(estado.get("informe_reranking"))
            if isinstance(estado.get("informe_reranking"), dict)
            else None
        ),
        tiempos_recuperacion=(
            {
                str(clave): float(valor)
                for clave, valor in estado.get("tiempos_recuperacion").items()
            }
            if isinstance(estado.get("tiempos_recuperacion"), dict)
            else None
        ),
    )


def _completar_gemini(*, instrucciones: str, contenido: str, esquema: Mapping[str, object]) -> dict:
    """Llama a Gemini solo cuando la ejecución autoriza servicios reales."""
    import json
    import re

    from google import genai
    from google.genai import types

    configuracion = configuracion_vertex()
    try:
        cliente = genai.Client(
            vertexai=True,
            project=configuracion.proyecto,
            location=configuracion.region,
        )
        respuesta = cliente.models.generate_content(
            model=configuracion.modelo,
            contents=contenido,
            config=types.GenerateContentConfig(
                system_instruction=instrucciones,
                temperature=0.0,
                candidate_count=1,
                max_output_tokens=1024,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                response_mime_type="application/json",
                response_schema=dict(esquema),
            ),
        )
    except RagError:
        raise
    except Exception as exc:
        raise CragError(f"Gemini no pudo completar el nodo ({type(exc).__name__}).") from None
    texto = getattr(respuesta, "text", None)
    if not isinstance(texto, str) or not texto.strip():
        raise CragError("Gemini no devolvió una salida estructurada.")
    limpio = texto.strip()
    if limpio.startswith("```"):
        limpio = re.sub(r"^```(?:json)?\s*", "", limpio)
        limpio = re.sub(r"\s*```$", "", limpio)
    try:
        datos = json.loads(limpio)
    except json.JSONDecodeError as exc:
        raise CragError("Gemini no devolvió JSON válido.") from exc
    if not isinstance(datos, dict):
        raise CragError("La salida estructurada no es un objeto.")
    return datos


def _dependencias_inertes() -> Dependencias:
    def _prohibido(*_args: object, **_kwargs: object):
        raise CragError("El diagrama no ejecuta servicios.")

    return Dependencias(recuperar=_prohibido, completar=_prohibido, proveedor=None)


@contextmanager
def _sin_telemetria_externa():
    previos = {clave: os.environ.get(clave) for clave in _TELEMETRIA}
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    os.environ["LANGSMITH_TRACING"] = "false"
    try:
        yield
    finally:
        for clave, valor in previos.items():
            if valor is None:
                os.environ.pop(clave, None)
            else:
                os.environ[clave] = valor
