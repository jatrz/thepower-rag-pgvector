"""Métricas de recuperación. No juzgan respuestas ni llaman a un modelo generativo."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence


def precision_en_k(recuperados: Sequence[str], relevantes: set[str], k: int) -> float:
    """Proporción de relevantes entre las k primeras posiciones. El denominador es k."""
    if k < 1:
        raise ValueError("k debe ser positivo.")
    aciertos = sum(1 for clave in list(recuperados)[:k] if clave in relevantes)
    return aciertos / k


def recall_en_k(recuperados: Sequence[str], relevantes: set[str], k: int) -> float:
    """Relevantes recuperados hasta k, divididos por todos los relevantes binarios."""
    if k < 1:
        raise ValueError("k debe ser positivo.")
    if not relevantes:
        return 0.0
    aciertos = sum(1 for clave in list(recuperados)[:k] if clave in relevantes)
    return aciertos / len(relevantes)


def mrr_en_k(recuperados: Sequence[str], relevantes: set[str], k: int) -> float:
    """Inverso de la primera posición relevante dentro de k. Cero si no aparece."""
    if k < 1:
        raise ValueError("k debe ser positivo.")
    for posicion, clave in enumerate(list(recuperados)[:k], start=1):
        if clave in relevantes:
            return 1.0 / posicion
    return 0.0


def ndcg_en_k(recuperados: Sequence[str], grados: Mapping[str, int], k: int) -> float:
    """nDCG@k con ganancia 2^rel - 1. Un grado ausente vale cero."""
    if k < 1:
        raise ValueError("k debe ser positivo.")
    ideal = sorted(grados.values(), reverse=True)[:k]
    idcg = _dcg(ideal)
    if idcg == 0.0:
        return 0.0
    ganancias = [int(grados.get(clave, 0)) for clave in list(recuperados)[:k]]
    return _dcg(ganancias) / idcg


def media(valores: Sequence[float]) -> float | None:
    if not valores:
        return None
    return sum(valores) / len(valores)


def mediana(valores: Sequence[float]) -> float | None:
    if not valores:
        return None
    ordenados = sorted(valores)
    centro = len(ordenados) // 2
    if len(ordenados) % 2:
        return ordenados[centro]
    return (ordenados[centro - 1] + ordenados[centro]) / 2


def _dcg(ganancias: Sequence[int]) -> float:
    total = 0.0
    for indice, grado in enumerate(ganancias, start=1):
        total += (2 ** grado - 1) / math.log2(indice + 1)
    return total
