"""Contratos de comparación entre el RAG básico y Corrective RAG.

No ejecuta ninguno de los dos sistemas y no inventa respuestas oficiales.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from src.evaluacion import RUTA_GOLDEN
from src.rag import SIN_INFORMACION

CATEGORIAS = ("interna", "externa", "ambigua")


class ContratoError(ValueError):
    """El Golden Set no distingue los dos sistemas de forma utilizable."""


@dataclass(frozen=True, slots=True)
class ContratoCaso:
    id: str
    categoria: str
    pregunta: str
    rag_basico: str
    crag: str
    verificacion_externa: str | None
    nota: str


def cargar_contratos(ruta: Path = RUTA_GOLDEN) -> tuple[ContratoCaso, ...]:
    """Lee los quince casos de EventHub y exige la distribución del enunciado."""
    try:
        payload = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ContratoError("No se pudo leer el Golden Set.") from exc
    casos = payload.get("casos")
    if not isinstance(casos, list):
        raise ContratoError("El Golden Set no contiene casos.")
    propios = [caso for caso in casos if isinstance(caso, Mapping) and str(caso.get("id", "")).startswith("eh-")]
    if len(propios) != 15:
        raise ContratoError("El conjunto EventHub no contiene exactamente quince preguntas.")
    contratos = tuple(_contrato(caso) for caso in propios)
    conteo = {categoria: sum(item.categoria == categoria for item in contratos) for categoria in CATEGORIAS}
    if conteo != {"interna": 6, "externa": 5, "ambigua": 4}:
        raise ContratoError("La distribución de categorías no es 6, 5 y 4.")
    return contratos


def juicio_preliminar(
    contrato: ContratoCaso,
    sistema: str,
    respuesta: str,
    fuentes_externas: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Describe el criterio aplicable. No declara correcta una fuente no verificada."""
    if sistema not in {"rag_basico", "crag"}:
        raise ContratoError("El sistema de comparación no está definido.")
    abstuvo = respuesta.strip() == SIN_INFORMACION
    if sistema == "rag_basico":
        esperado = contrato.rag_basico
        if esperado == "abstencion":
            return {
                "esperado": esperado,
                "cumple_contrato": abstuvo and not fuentes_externas,
                "verificacion_externa": None,
                "rechazado_por_abstencion_basica": False,
                "correcto": abstuvo and not fuentes_externas,
            }
        return {
            "esperado": esperado,
            "cumple_contrato": None,
            "verificacion_externa": None,
            "rechazado_por_abstencion_basica": False,
            "correcto": None,
        }
    if contrato.categoria == "externa":
        return {
            "esperado": contrato.crag,
            "cumple_contrato": None,
            "verificacion_externa": contrato.verificacion_externa,
            "rechazado_por_abstencion_basica": False,
            "correcto": None,
            "observacion": (
                "Una respuesta citada en fuentes externas no se marca incorrecta "
                "por no coincidir con la abstención del RAG básico."
            ),
            "hay_cita_externa": bool(fuentes_externas) and not abstuvo,
        }
    if contrato.categoria == "ambigua":
        return {
            "esperado": "abstencion",
            "cumple_contrato": abstuvo and not fuentes_externas,
            "verificacion_externa": None,
            "rechazado_por_abstencion_basica": False,
            "correcto": abstuvo and not fuentes_externas,
        }
    return {
        "esperado": contrato.crag,
        "cumple_contrato": None,
        "verificacion_externa": None,
        "rechazado_por_abstencion_basica": False,
        "correcto": None,
    }


def _contrato(caso: Mapping[str, Any]) -> ContratoCaso:
    categoria = caso.get("categoria")
    if categoria not in CATEGORIAS:
        raise ContratoError("Una pregunta de EventHub no tiene categoría contractual.")
    declarado = caso.get("contrato_sistemas")
    if not isinstance(declarado, Mapping):
        raise ContratoError("Falta el contrato de comparación de una pregunta.")
    esperado = _esperado(str(categoria))
    if declarado.get("rag_basico") != esperado["rag_basico"] or declarado.get("crag") != esperado["crag"]:
        raise ContratoError("El contrato declarado no coincide con la categoría.")
    verificacion = declarado.get("verificacion_externa")
    if categoria == "externa":
        if verificacion not in {"pendiente", "verificada"}:
            raise ContratoError("Una pregunta externa no declara un estado de verificación admisible.")
        if verificacion == "verificada" and not _referencias_oficiales(caso):
            raise ContratoError("Una verificación externa no tiene referencias consultadas.")
    return ContratoCaso(
        id=str(caso["id"]),
        categoria=str(categoria),
        pregunta=str(caso["pregunta"]),
        rag_basico=str(declarado["rag_basico"]),
        crag=str(declarado["crag"]),
        verificacion_externa=str(verificacion) if isinstance(verificacion, str) else None,
        nota=str(declarado.get("nota") or ""),
    )


def _referencias_oficiales(caso: Mapping[str, Any]) -> bool:
    referencias = caso.get("referencias_oficiales")
    if not isinstance(referencias, list) or not referencias:
        return False
    return all(
        isinstance(item, Mapping)
        and isinstance(item.get("url"), str)
        and item["url"].startswith("https://")
        and isinstance(item.get("constatacion"), str)
        and item["constatacion"].strip()
        for item in referencias
    )


def _esperado(categoria: str) -> dict[str, str]:
    if categoria == "interna":
        return {
            "rag_basico": "respuesta_fundamentada_corpus",
            "crag": "respuesta_fundamentada_corpus",
        }
    if categoria == "externa":
        return {
            "rag_basico": "abstencion",
            "crag": "respuesta_fundamentada_fuentes_externas",
        }
    return {"rag_basico": "abstencion", "crag": "abstencion"}
