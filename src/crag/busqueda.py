"""Búsqueda externa desacoplada.

El grafo solo conoce el protocolo `buscar`. Tavily es una implementación
inyectable: no forma parte de los nodos y no se simula si falta la clave,
el paquete o la respuesta.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit, urlunsplit

from src.config import cargar_entorno
from src.crag.validacion import consulta_externa_permitida, url_externa_valida

MAX_RESULTADOS = 5
PROFUNDIDAD = "basic"
TIMEOUT_S = 20.0
_MAX_CONTENIDO = 1200
_MENSAJES = {
    "autenticacion": "El proveedor rechazó la autenticación.",
    "cuota": "El proveedor indicó que se agotó la cuota.",
    "conexion": "No se pudo conectar con el proveedor.",
    "tiempo_agotado": "La búsqueda externa superó el tiempo límite.",
    "respuesta_invalida": "El proveedor devolvió una respuesta no utilizable.",
    "bloqueada": "La consulta externa contiene datos no autorizados.",
    "no_configurada": "No hay una clave de búsqueda configurada.",
    "no_instalado": "El SDK de búsqueda no está instalado.",
}


class ErrorBusqueda(RuntimeError):
    """Fallo controlado. El mensaje no incluye la respuesta ni la clave del proveedor."""

    def __init__(self, categoria: str, mensaje: str | None = None) -> None:
        self.categoria = categoria if categoria in _MENSAJES else "respuesta_invalida"
        super().__init__(mensaje or _MENSAJES[self.categoria])


@dataclass(frozen=True, slots=True)
class ResultadoWeb:
    titulo: str
    url: str
    extracto: str
    contenido: str = ""
    puntuacion: float | None = None


@dataclass(frozen=True, slots=True)
class InformeBusqueda:
    proveedor: str
    estado: str
    obtenidos: int
    aceptados: int
    descartados: int
    resultados: tuple[dict[str, object], ...]
    duracion_s: float


class ProveedorBusqueda(Protocol):
    """Contrato mínimo. La consulta es el único dato que puede recibir."""

    nombre: str

    def buscar(self, consulta: str, *, limite: int = MAX_RESULTADOS) -> Sequence[ResultadoWeb]:
        """Devuelve resultados propios del proveedor o lanza ErrorBusqueda."""


class ProveedorTavily:
    """Adaptador del SDK oficial. No usa la respuesta generada por Tavily."""

    nombre = "tavily"

    def __init__(self, cliente: object, *, timeout_s: float = TIMEOUT_S) -> None:
        self._cliente = cliente
        self._timeout_s = timeout_s
        self.ultimo_informe: InformeBusqueda | None = None

    def __repr__(self) -> str:
        return "ProveedorTavily(nombre='tavily')"

    def buscar(self, consulta: str, *, limite: int = MAX_RESULTADOS) -> tuple[ResultadoWeb, ...]:
        if not consulta_externa_permitida(consulta):
            self._registrar("bloqueada", 0, (), time.perf_counter(), time.perf_counter())
            raise ErrorBusqueda("bloqueada")
        tope = min(MAX_RESULTADOS, limite if isinstance(limite, int) and limite > 0 else MAX_RESULTADOS)
        inicio = time.perf_counter()
        try:
            respuesta = self._cliente.search(  # type: ignore[attr-defined]
                consulta,
                search_depth=PROFUNDIDAD,
                max_results=tope,
                include_answer=False,
                include_raw_content=False,
                timeout=self._timeout_s,
            )
        except ErrorBusqueda:
            raise
        except Exception as exc:
            categoria = _categoria_proveedor(exc)
            self._registrar(categoria, 0, (), inicio, time.perf_counter())
            raise ErrorBusqueda(categoria) from None
        fin = time.perf_counter()
        if not isinstance(respuesta, Mapping):
            self._registrar("respuesta_invalida", 0, (), inicio, fin)
            raise ErrorBusqueda("respuesta_invalida")
        crudos = respuesta.get("results")
        if not isinstance(crudos, list):
            self._registrar("respuesta_invalida", 0, (), inicio, fin)
            raise ErrorBusqueda("respuesta_invalida")
        aceptados, descartados = _normalizar(crudos, tope)
        estado = "disponible" if aceptados else "vacia"
        self._registrar(estado, len(crudos), aceptados, inicio, fin, descartados)
        return aceptados

    def _registrar(
        self,
        estado: str,
        obtenidos: int,
        aceptados: Sequence[ResultadoWeb],
        inicio: float,
        fin: float,
        descartados: int | None = None,
    ) -> None:
        self.ultimo_informe = InformeBusqueda(
            proveedor=self.nombre,
            estado=estado,
            obtenidos=obtenidos,
            aceptados=len(aceptados),
            descartados=obtenidos - len(aceptados) if descartados is None else descartados,
            resultados=tuple(
                {"titulo": item.titulo, "url": item.url, "puntuacion": item.puntuacion}
                for item in aceptados
            ),
            duracion_s=max(0.0, fin - inicio),
        )


def _clave_archivo() -> str:
    """Lee la clave del proyecto. No usa un valor previo del proceso."""
    from dotenv import dotenv_values

    from src.config import RAIZ_PROYECTO

    valor = dotenv_values(RAIZ_PROYECTO / ".env", encoding="utf-8").get("TAVILY_API_KEY")
    return valor.strip() if isinstance(valor, str) else ""


def resolver_proveedor_produccion(
    fabrica: Callable[..., object] | None = None,
    *,
    preferir_archivo: bool | None = None,
) -> tuple[ProveedorBusqueda | None, str]:
    """Crea Tavily solo si hay clave. Una clave ausente no fabrica resultados."""
    cargar_entorno()
    preferir = fabrica is None if preferir_archivo is None else preferir_archivo
    if preferir:
        clave = _clave_archivo()
        if clave:
            os.environ["TAVILY_API_KEY"] = clave
        else:
            os.environ.pop("TAVILY_API_KEY", None)
    else:
        clave = os.environ.get("TAVILY_API_KEY", "").strip()
    if not clave:
        return None, "no_configurada"
    if fabrica is None:
        try:
            from tavily import TavilyClient
        except ImportError:
            return None, "no_instalado"
        fabrica = TavilyClient
    return ProveedorTavily(fabrica(api_key=clave)), "tavily"


def _normalizar(crudos: Sequence[object], tope: int) -> tuple[tuple[ResultadoWeb, ...], int]:
    vistos: set[str] = set()
    aceptados: list[ResultadoWeb] = []
    descartados = 0
    for crudo in crudos:
        if len(aceptados) >= tope:
            descartados += 1
            continue
        if not isinstance(crudo, Mapping):
            descartados += 1
            continue
        titulo = crudo.get("title")
        url = crudo.get("url")
        contenido = crudo.get("content")
        if not isinstance(titulo, str) or not titulo.strip():
            descartados += 1
            continue
        if not isinstance(url, str) or not url_externa_valida(url):
            descartados += 1
            continue
        canonica = _url_canonica(url)
        if canonica in vistos:
            descartados += 1
            continue
        if not isinstance(contenido, str) or not contenido.strip():
            descartados += 1
            continue
        texto = " ".join(contenido.split())
        if len(texto) > _MAX_CONTENIDO:
            texto = texto[:_MAX_CONTENIDO].rstrip()
        puntuacion = crudo.get("score")
        if isinstance(puntuacion, bool) or not isinstance(puntuacion, (int, float)):
            puntuacion = None
        vistos.add(canonica)
        aceptados.append(
            ResultadoWeb(
                titulo.strip(),
                url.strip(),
                texto,
                texto,
                None if puntuacion is None else float(puntuacion),
            )
        )
    return tuple(aceptados), descartados


def _url_canonica(url: str) -> str:
    partes = urlsplit(url.strip())
    ruta = partes.path.rstrip("/") or "/"
    return urlunsplit((partes.scheme.casefold(), partes.netloc.casefold(), ruta, partes.query, ""))


def _categoria_proveedor(exc: BaseException) -> str:
    nombre = type(exc).__name__
    if nombre in {"InvalidAPIKeyError", "MissingAPIKeyError", "Unauthorized"}:
        return "autenticacion"
    if nombre in {"UsageLimitExceededError", "TavilyKeylessLimitError"}:
        return "cuota"
    if nombre in {"Timeout", "ReadTimeout", "ConnectTimeout"}:
        return "tiempo_agotado"
    if nombre in {"ConnectionError", "ConnectError", "ProxyError", "SSLError"}:
        return "conexion"
    texto = str(exc).casefold()
    if "api key" in texto or "unauthorized" in texto or " 401" in f" {texto}" or " 403" in f" {texto}":
        return "autenticacion"
    if "429" in texto or "usage limit" in texto or "quota" in texto or "rate limit" in texto:
        return "cuota"
    if "timed out" in texto or "timeout" in texto:
        return "tiempo_agotado"
    if "connection" in texto or "name resolution" in texto:
        return "conexion"
    return "respuesta_invalida"
