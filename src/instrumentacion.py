"""Duraciones reales de una ejecución síncrona.

Las etapas se miden con ``time.perf_counter`` alrededor del código que ya
realiza el trabajo. No se repite ninguna operación para observarla. La suma de
etapas no incluye huecos ni se presenta como el tiempo total.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

ETAPAS = (
    "validacion_contrato",
    "embedding_pregunta",
    "recuperacion_postgresql",
    "preparacion_contexto",
    "generacion_gemini",
    "validacion_respuesta",
)


@dataclass(frozen=True, slots=True)
class Etapa:
    """Una etapa delimitada. Si no se ejecutó, no tiene duración."""

    nombre: str
    ejecutada: bool
    duracion_s: float | None


@dataclass(frozen=True, slots=True)
class Pipeline:
    """Etapas en orden fijo y tiempo de pared de la ejecución completa."""

    etapas: tuple[Etapa, ...]
    duracion_etapas_s: float | None
    duracion_total_s: float


class RegistroEtapas:
    """Acumula etapas no solapadas. No inventa las que no se registran."""

    def __init__(self) -> None:
        self._etapas: list[Etapa] = []

    def anotar(self, nombre: str, inicio: float) -> None:
        if nombre not in ETAPAS:
            raise ValueError(f"Etapa no prevista: {nombre}.")
        if any(etapa.nombre == nombre for etapa in self._etapas):
            raise ValueError(f"La etapa {nombre} ya fue medida.")
        duracion = time.perf_counter() - inicio
        if duracion < 0:
            raise ValueError(f"La etapa {nombre} tiene una duración negativa.")
        self._etapas.append(Etapa(nombre, True, duracion))

    def omitir(self, *nombres: str) -> None:
        for nombre in nombres:
            if nombre not in ETAPAS:
                raise ValueError(f"Etapa no prevista: {nombre}.")
            if any(etapa.nombre == nombre for etapa in self._etapas):
                continue
            self._etapas.append(Etapa(nombre, False, None))

    def cerrar(self, duracion_total_s: float) -> Pipeline:
        if duracion_total_s < 0:
            raise ValueError("La duración total no puede ser negativa.")
        por_nombre = {etapa.nombre: etapa for etapa in self._etapas}
        ordenadas = tuple(
            por_nombre.get(nombre, Etapa(nombre, False, None)) for nombre in ETAPAS
        )
        medidas = [
            etapa.duracion_s
            for etapa in ordenadas
            if etapa.ejecutada and etapa.duracion_s is not None
        ]
        return Pipeline(
            etapas=ordenadas,
            duracion_etapas_s=sum(medidas) if medidas else None,
            duracion_total_s=duracion_total_s,
        )


def anotar(registro: RegistroEtapas | None, nombre: str, inicio: float) -> None:
    """Registra una etapa solo cuando el llamador pidió instrumentación."""
    if registro is not None:
        registro.anotar(nombre, inicio)
