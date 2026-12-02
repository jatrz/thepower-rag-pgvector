"""Reordenamiento local con CrossEncoder. No llama a Gemini ni a Tavily.

La puntuación del modelo no es la similitud coseno de pgvector y no modifica
los embeddings almacenados. Si el modelo no puede usarse, la función falla:
no devuelve el orden original como si hubiera reordenado.
"""

from __future__ import annotations

import math
import os
import threading
import time
from typing import Mapping, Sequence

os.environ["CUDA_VISIBLE_DEVICES"] = ""

MODELO_RERANKER = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
REVISION_RERANKER = "1427fd652930e4ba29e8149678df786c240d8825"
TOP_K_CANDIDATOS = 10
TOP_K_SELECCION = 4
_DISPOSITIVO = "cpu"
_TAMANO_LOTE = 8

_modelo = None
_bloqueo = threading.RLock()


class RerankingError(RuntimeError):
    """El reordenamiento no puede completarse sin fingir una ejecución."""


def reordenar(
    pregunta: str,
    fragmentos: Sequence[Mapping[str, object]],
    *,
    k: int = TOP_K_SELECCION,
) -> dict[str, object]:
    """Puntúa y selecciona. El empate respeta la posición original."""
    if not isinstance(pregunta, str) or not pregunta.strip():
        raise RerankingError("La pregunta de reranking está vacía.")
    if isinstance(k, bool) or not isinstance(k, int) or k < 1:
        raise RerankingError("El número de fragmentos seleccionados no es válido.")
    candidatos = [dict(item) for item in fragmentos]
    _exigir_misma_empresa(candidatos)
    inicio = time.perf_counter()
    puntuaciones = _puntuar(pregunta.strip(), candidatos)
    duracion = max(0.0, time.perf_counter() - inicio)
    orden = sorted(range(len(candidatos)), key=lambda indice: (-puntuaciones[indice], indice))
    seleccionados = []
    filas = []
    for puesto, indice in enumerate(orden, start=1):
        origen = candidatos[indice]
        fila = {
            "documento_id": origen["documento_id"],
            "numero": origen["numero"],
            "empresa_id": origen["empresa_id"],
            "posicion_original": indice + 1,
            "posicion_reranking": puesto,
            "similitud": float(origen["similitud"]),
            "puntuacion_reranking": puntuaciones[indice],
            "seleccionado": puesto <= k,
        }
        filas.append(fila)
        if puesto <= k:
            elegido = dict(origen)
            elegido["puntuacion_reranking"] = puntuaciones[indice]
            elegido["posicion_original"] = indice + 1
            elegido["posicion_reranking"] = puesto
            seleccionados.append(elegido)
    return {
        "solicitado": True,
        "ejecutado": True,
        "modelo": MODELO_RERANKER,
        "revision": REVISION_RERANKER,
        "candidatos": len(candidatos),
        "seleccionados_n": len(seleccionados),
        "duracion_inferencia_s": duracion,
        "fragmentos": filas,
        "seleccionados": seleccionados,
    }


def cargar_modelo() -> None:
    """Descarga o reutiliza el modelo una sola vez. No infiere."""
    _obtener_modelo()


def _puntuar(pregunta: str, candidatos: list[dict[str, object]]) -> list[float]:
    if not candidatos:
        return []
    pares = [(pregunta, str(item["texto"])) for item in candidatos]
    modelo = _obtener_modelo()
    try:
        crudas = modelo.predict(pares, batch_size=_TAMANO_LOTE, show_progress_bar=False)
    except Exception as exc:
        raise RerankingError(f"El CrossEncoder no pudo puntuar ({type(exc).__name__}).") from None
    valores = [float(item) for item in crudas]
    if len(valores) != len(candidatos) or any(not math.isfinite(item) for item in valores):
        raise RerankingError("El CrossEncoder devolvió puntuaciones no utilizables.")
    return valores


def _obtener_modelo():
    global _modelo
    with _bloqueo:
        if _modelo is None:
            try:
                from sentence_transformers import CrossEncoder

                _modelo = CrossEncoder(
                    MODELO_RERANKER,
                    revision=REVISION_RERANKER,
                    device=_DISPOSITIVO,
                )
            except Exception as exc:
                raise RerankingError(
                    f"El modelo de reranking no está disponible ({type(exc).__name__})."
                ) from None
        return _modelo


def _exigir_misma_empresa(candidatos: list[dict[str, object]]) -> None:
    empresas = set()
    for item in candidatos:
        empresa = item.get("empresa_id")
        documento = item.get("documento_id")
        numero = item.get("numero")
        texto = item.get("texto")
        similitud = item.get("similitud")
        if type(empresa) is not int or not isinstance(documento, str) or not documento.strip():
            raise RerankingError("Un candidato no identifica su empresa y documento.")
        if type(numero) is not int or isinstance(numero, bool) or numero < 1:
            raise RerankingError("Un candidato no tiene un número de fragmento válido.")
        if not isinstance(texto, str) or not texto.strip():
            raise RerankingError("Un candidato no tiene texto.")
        if isinstance(similitud, bool) or not isinstance(similitud, (int, float)) or not math.isfinite(float(similitud)):
            raise RerankingError("Un candidato no tiene similitud coseno finita.")
        empresas.add(empresa)
    if len(empresas) > 1:
        raise RerankingError("Los candidatos mezclan fragmentos de empresas distintas.")
