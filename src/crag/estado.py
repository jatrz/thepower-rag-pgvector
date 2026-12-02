"""Estado tipado de una ejecución Corrective RAG.

Cada invocación construye su propio estado. No hay memoria compartida entre
empresas ni entre preguntas.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import NotRequired, TypedDict


class FragmentoEstado(TypedDict):
    empresa_id: int
    documento_id: str
    titulo: str
    numero: int
    texto: str
    similitud: float


class EvaluacionFragmento(TypedDict):
    documento_id: str
    numero: int
    relevante: bool


class ResultadoExternoEstado(TypedDict):
    titulo: str
    url: str
    extracto: str
    contenido: NotRequired[str]
    puntuacion: NotRequired[float]


class TrazaNodo(TypedDict):
    nombre: str
    orden: int
    duracion_s: float


class EstadoCrag(TypedDict, total=False):
    """Campos acumulados por el grafo. Las listas se sustituyen completas."""

    empresa_id: int
    nombre_empresa: str
    pregunta: str
    consulta_reescrita: str | None
    fragmentos: list[FragmentoEstado]
    evaluaciones: list[EvaluacionFragmento]
    relevantes: list[FragmentoEstado]
    irrelevantes: list[FragmentoEstado]
    resultados_externos: list[ResultadoExternoEstado]
    busqueda_externa: str
    ruta: str | None
    decision: str | None
    respuesta: str
    fuentes_internas: list[dict[str, object]]
    fuentes_externas: list[dict[str, str]]
    nodos: list[TrazaNodo]
    duraciones: dict[str, float]
    llamadas_gemini: int
    busquedas_externas: int
    proveedor_busqueda: str | None
    resultados_obtenidos: int
    resultados_aceptados: int
    informe_busqueda: dict[str, object] | None
    errores: list[str]
    abstencion: bool
    abstencion_justificada: bool
    error_fatal: bool
    reranking_solicitado: bool
    candidatos: list[FragmentoEstado]
    informe_reranking: dict[str, object] | None
    tiempos_recuperacion: dict[str, float]


@dataclass(frozen=True, slots=True)
class FuenteInterna:
    empresa_id: int
    documento_id: str
    titulo: str
    numero: int


@dataclass(frozen=True, slots=True)
class FuenteExterna:
    titulo: str
    url: str


@dataclass(frozen=True, slots=True)
class ResultadoCrag:
    """Resultado aislado de una ejecución. No conserva el estado mutable."""

    empresa_id: int
    nombre_empresa: str
    pregunta: str
    consulta_reescrita: str | None
    respuesta: str
    ruta: str | None
    decision: str | None
    abstencion: bool
    fragmentos: tuple[FragmentoEstado, ...]
    relevantes: tuple[FragmentoEstado, ...]
    irrelevantes: tuple[FragmentoEstado, ...]
    resultados_externos: tuple[ResultadoExternoEstado, ...]
    fuentes_internas: tuple[FuenteInterna, ...]
    fuentes_externas: tuple[FuenteExterna, ...]
    nodos: tuple[TrazaNodo, ...]
    llamadas_gemini: int
    busquedas_externas: int
    busqueda_externa: str
    proveedor_busqueda: str | None
    resultados_obtenidos: int
    resultados_aceptados: int
    informe_busqueda: dict[str, object] | None
    errores: tuple[str, ...]
    duracion_total_s: float
    reranking_solicitado: bool = False
    informe_reranking: dict[str, object] | None = None
    tiempos_recuperacion: dict[str, float] | None = None

    def instrumentacion(self) -> dict[str, object]:
        """Traza serializable para la futura pestaña RAG Pipeline.

        No incluye el texto de los fragmentos ni credenciales.
        """
        return {
            "sistema": "crag",
            "empresa_id": self.empresa_id,
            "ruta": self.ruta,
            "decision": self.decision,
            "nodos": [dict(nodo) for nodo in self.nodos],
            "consulta_original": self.pregunta,
            "consulta_reescrita": self.consulta_reescrita,
            "documentos_recuperados": _referencias(self.fragmentos),
            "documentos_relevantes": _referencias(self.relevantes),
            "documentos_descartados": _referencias(self.irrelevantes),
            "documentos_citados": [
                {"documento_id": fuente.documento_id, "numero": fuente.numero}
                for fuente in self.fuentes_internas
            ],
            "fuentes_externas": [fuente.url for fuente in self.fuentes_externas],
            "llamadas_gemini": self.llamadas_gemini,
            "busquedas_externas": self.busquedas_externas,
            "busqueda_externa": self.busqueda_externa,
            "proveedor_busqueda": self.proveedor_busqueda,
            "resultados_obtenidos": self.resultados_obtenidos,
            "resultados_aceptados": self.resultados_aceptados,
            "resultados_externos": list((self.informe_busqueda or {}).get("resultados") or []),
            "duracion_busqueda_s": (self.informe_busqueda or {}).get("duracion_s"),
            "duracion_total_s": self.duracion_total_s,
            "abstencion": self.abstencion,
            "errores": list(self.errores),
            "reranking_solicitado": self.reranking_solicitado,
            "reranking": self.informe_reranking,
            "tiempos_recuperacion": self.tiempos_recuperacion,
        }


def _referencias(fragmentos: tuple[FragmentoEstado, ...]) -> list[dict[str, object]]:
    return [
        {"documento_id": fragmento["documento_id"], "numero": fragmento["numero"]}
        for fragmento in fragmentos
    ]
