"""Evaluación académica del RAG a partir de un Golden Set versionado.

Las métricas son deterministas y no consultan PostgreSQL ni Gemini. La
recuperación y la generación se inyectan para poder probar el motor sin
conexiones reales y, en ejecución posterior, reutilizar los módulos existentes
sin alterar su ranking.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VERSION_ESQUEMA = 1
CONFIGURACIONES = (3, 4, 5)
GRADOS = (0, 1, 2)
RESPUESTA_AUSENCIA = "No tengo esa información."
ESTADOS_VALIDOS = frozenset({"propuesta_asistida_pendiente_revision"})
_RAIZ = Path(__file__).resolve().parent.parent
RUTA_GOLDEN = _RAIZ / "data" / "evaluacion" / "golden_set.json"
RUTA_RESULTADOS = _RAIZ / "data" / "evaluacion" / "resultados"
_CANDADO = threading.Lock()
_TOKEN = re.compile(r"[0-9]+(?:[.,][0-9]+)?|[a-záéíóúüñ]+", re.IGNORECASE)


class EvaluacionError(RuntimeError):
    """El Golden Set o una ejecución no pueden producir métricas válidas."""


@dataclass(frozen=True)
class Referencia:
    chunk_id: str
    documento_id: str
    numero: int
    relevancia: int

    def clave(self) -> tuple[str, int]:
        return (self.documento_id, self.numero)


@dataclass(frozen=True)
class Caso:
    id: str
    empresa_id: int
    pregunta: str
    tipo: str
    respuesta_esperada: str
    hechos: tuple[str, ...]
    referencias: tuple[Referencia, ...]
    criterio: str

    @property
    def respondible(self) -> bool:
        return self.tipo == "respondible"


@dataclass(frozen=True)
class GoldenSet:
    version: str
    estado: str
    criterio: str
    creado_en: str
    huella_corpus: str
    documentos: tuple[dict[str, Any], ...]
    casos: tuple[Caso, ...]

    def de_empresa(self, empresa_id: int) -> tuple[Caso, ...]:
        return tuple(caso for caso in self.casos if caso.empresa_id == empresa_id)


def huella_corpus(documentos: Sequence[Mapping[str, Any]]) -> str:
    """Huella estable de versión y SHA-256. No incluye el texto de los documentos."""
    lineas = [
        f"{int(documento['empresa_id'])}|{documento['documento_id']}|{documento['version']}|{documento['sha256']}"
        for documento in sorted(documentos, key=lambda item: (int(item["empresa_id"]), str(item["documento_id"])))
    ]
    return hashlib.sha256("\n".join(lineas).encode("utf-8")).hexdigest()


def cargar_golden(ruta: Path = RUTA_GOLDEN) -> GoldenSet:
    """Carga y valida la estructura del Golden Set, sin conectarse a nada."""
    try:
        payload = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EvaluacionError("No se pudo leer el Golden Set.") from exc
    return validar_estructura(payload)


def validar_estructura(payload: Mapping[str, Any]) -> GoldenSet:
    """Rechaza un Golden Set incompleto, duplicado o metodológicamente inválido."""
    if payload.get("version_esquema") != VERSION_ESQUEMA:
        raise EvaluacionError("La versión del esquema de evaluación no es compatible.")
    version = _texto(payload.get("version"), "version")
    estado = _texto(payload.get("estado"), "estado")
    if estado not in ESTADOS_VALIDOS:
        raise EvaluacionError("El estado del Golden Set no está reconocido.")
    documentos = payload.get("documentos")
    casos_crudos = payload.get("casos")
    if not isinstance(documentos, list) or not documentos:
        raise EvaluacionError("El Golden Set no declara su corpus.")
    if not isinstance(casos_crudos, list) or not casos_crudos:
        raise EvaluacionError("El Golden Set no contiene casos.")
    vistos_documentos: set[tuple[int, str]] = set()
    for documento in documentos:
        if not isinstance(documento, Mapping):
            raise EvaluacionError("Un documento del Golden Set es inválido.")
        clave = (_entero(documento.get("empresa_id"), "empresa_id"), _texto(documento.get("documento_id"), "documento_id"))
        if clave in vistos_documentos:
            raise EvaluacionError("Hay documentos duplicados en el Golden Set.")
        vistos_documentos.add(clave)
        _texto(documento.get("sha256"), "sha256")
        _texto(documento.get("version"), "version_documental")
    huella = _texto(payload.get("huella_corpus"), "huella_corpus")
    if huella != huella_corpus(documentos):
        raise EvaluacionError("La huella del corpus no coincide con los documentos declarados.")
    casos: list[Caso] = []
    vistos: set[str] = set()
    for crudo in casos_crudos:
        caso = _caso(crudo, vistos_documentos)
        if caso.id in vistos:
            raise EvaluacionError("Hay identificadores de caso duplicados.")
        vistos.add(caso.id)
        casos.append(caso)
    return GoldenSet(
        version=version,
        estado=estado,
        criterio=_texto(payload.get("criterio_relevancia"), "criterio_relevancia"),
        creado_en=_texto(payload.get("creado_en"), "creado_en"),
        huella_corpus=huella,
        documentos=tuple(dict(documento) for documento in documentos),
        casos=tuple(casos),
    )


def validar_contra_catalogo(
    golden: GoldenSet,
    catalogo: Mapping[tuple[int, str], Mapping[str, Any]],
) -> None:
    """Confirma hashes, cobertura y que cada referencia existe en el catálogo."""
    if set(catalogo) != {
        (int(documento["empresa_id"]), str(documento["documento_id"]))
        for documento in golden.documentos
    }:
        raise EvaluacionError("El catálogo no coincide con los documentos declarados.")
    for documento in golden.documentos:
        vivo = catalogo[(int(documento["empresa_id"]), str(documento["documento_id"]))]
        if vivo.get("sha256") != documento["sha256"] or vivo.get("version") != documento["version"]:
            raise EvaluacionError("La huella de un documento ya no coincide con el Golden Set.")
        fragmentos = vivo.get("fragmentos")
        if not isinstance(fragmentos, Mapping):
            raise EvaluacionError("El catálogo no identifica los fragmentos.")
    for caso in golden.casos:
        for referencia in caso.referencias:
            pieza = catalogo[(caso.empresa_id, referencia.documento_id)]["fragmentos"].get(referencia.chunk_id)
            if not isinstance(pieza, Mapping) or pieza.get("numero") != referencia.numero:
                raise EvaluacionError("Una referencia no existe en el catálogo local.")
    respondibles = [caso for caso in golden.casos if caso.respondible]
    cubiertos = {
        (caso.empresa_id, referencia.documento_id)
        for caso in respondibles
        for referencia in caso.referencias
        if referencia.relevancia > 0
    }
    if cubiertos != set(catalogo):
        raise EvaluacionError("Algún documento no tiene una referencia respondible.")


def validar_huellas_vivas(
    golden: GoldenSet,
    empresa_id: int,
    huellas: Mapping[str, tuple[str, str]],
) -> None:
    """Aborta si la base visible no conserva la versión y el hash declarados."""
    esperadas = {
        str(documento["documento_id"]): (str(documento["version"]), str(documento["sha256"]))
        for documento in golden.documentos
        if int(documento["empresa_id"]) == empresa_id
    }
    if dict(huellas) != esperadas:
        raise EvaluacionError("El corpus visible no coincide con el Golden Set.")


def precision_at_k(claves: Sequence[tuple[str, int]], relevantes: set[tuple[str, int]], k: int) -> float:
    """Proporción de resultados relevantes dentro de los K primeros. El divisor es K."""
    _k(k)
    return sum(clave in relevantes for clave in claves[:k]) / k


def recall_at_k(claves: Sequence[tuple[str, int]], relevantes: set[tuple[str, int]], k: int) -> float | None:
    """Cobertura de los relevantes dentro de K. None si el caso no tiene relevantes."""
    _k(k)
    if not relevantes:
        return None
    return sum(clave in relevantes for clave in claves[:k]) / len(relevantes)


def mrr_at_k(claves: Sequence[tuple[str, int]], relevantes: set[tuple[str, int]], k: int) -> float:
    """Inverso de la posición del primer relevante. Cero si no aparece en K."""
    _k(k)
    for posicion, clave in enumerate(claves[:k], start=1):
        if clave in relevantes:
            return 1.0 / posicion
    return 0.0


def ndcg_at_k(
    claves: Sequence[tuple[str, int]],
    grados: Mapping[tuple[str, int], int],
    k: int,
) -> float:
    """nDCG@K con ganancia 2^rel-1. Los no listados valen cero y no alteran el ideal."""
    _k(k)
    dcg = _dcg(claves[:k], grados)
    ideales = sorted((grado for grado in grados.values() if grado > 0), reverse=True)[:k]
    idcg = _dcg_grados(ideales)
    if idcg == 0.0:
        return 0.0
    return dcg / idcg


def metricas_de_caso(
    claves: Sequence[tuple[str, int]],
    caso: Caso,
    k: int,
) -> dict[str, float | None]:
    """Calcula las cuatro métricas de un caso. Recall es nulo si no es respondible."""
    grados = {referencia.clave(): referencia.relevancia for referencia in caso.referencias}
    relevantes = {clave for clave, grado in grados.items() if grado > 0}
    return {
        "precision": precision_at_k(claves, relevantes, k),
        "recall": recall_at_k(claves, relevantes, k),
        "mrr": mrr_at_k(claves, relevantes, k),
        "ndcg": ndcg_at_k(claves, grados, k),
    }


def evaluar_recuperacion(
    golden: GoldenSet,
    empresa_id: int,
    configuracion: int,
    recuperar: Callable[[str, int], Sequence[Mapping[str, Any]]],
    identificador: str,
    contrato: Mapping[str, Any],
) -> dict[str, Any]:
    """Evalúa solo recuperación. Un fallo de infraestructura anula toda la ejecución."""
    _configuracion(configuracion)
    casos = golden.de_empresa(empresa_id)
    if not casos:
        raise EvaluacionError("La empresa no tiene casos en el Golden Set.")
    detalles: list[dict[str, Any]] = []
    for caso in casos:
        try:
            recuperados = tuple(recuperar(caso.pregunta, configuracion))
            claves = _claves_recuperadas(recuperados, empresa_id)
        except EvaluacionError:
            raise
        except Exception as exc:
            raise EvaluacionError("La recuperación falló; no se asigna calidad cero.") from exc
        metricas = metricas_de_caso(claves, caso, configuracion)
        detalles.append(_detalle_recuperacion(caso, claves, recuperados, metricas, configuracion))
    return _ejecucion(
        golden,
        empresa_id,
        configuracion,
        "recuperacion",
        identificador,
        contrato,
        detalles,
        None,
    )


def plan_generacion(golden: GoldenSet, empresa_id: int, configuraciones: Sequence[int]) -> dict[str, Any]:
    """Informa el máximo real de llamadas antes de exigir confirmación."""
    casos = golden.de_empresa(empresa_id)
    if not casos:
        raise EvaluacionError("La empresa no tiene casos en el Golden Set.")
    valores = tuple(_configuracion(valor) for valor in configuraciones)
    return {
        "empresa_id": empresa_id,
        "casos": len(casos),
        "configuraciones": valores,
        "llamadas_maximas_por_configuracion": len(casos),
        "llamadas_maximas_totales": len(casos) * len(valores),
        "nota": (
            "El máximo cuenta una llamada por caso y configuración. "
            "Una recuperación vacía no llama a Gemini."
        ),
    }


def evaluar_generacion(
    golden: GoldenSet,
    empresa_id: int,
    configuracion: int,
    generar: Callable[[str, int], Mapping[str, Any]],
    identificador: str,
    contrato: Mapping[str, Any],
    modelo: str,
    confirmado: bool,
) -> dict[str, Any]:
    """Evalúa generación solo tras confirmación explícita. No llama nada por sí mismo."""
    if confirmado is not True:
        raise EvaluacionError("La generación exige confirmación explícita.")
    _configuracion(configuracion)
    casos = golden.de_empresa(empresa_id)
    if not casos:
        raise EvaluacionError("La empresa no tiene casos en el Golden Set.")
    detalles: list[dict[str, Any]] = []
    llamadas = 0
    for caso in casos:
        try:
            resultado = generar(caso.pregunta, configuracion)
        except EvaluacionError:
            raise
        except Exception as exc:
            raise EvaluacionError("La generación falló; no se asigna calidad cero.") from exc
        if not isinstance(resultado, Mapping):
            raise EvaluacionError("La generación devolvió un resultado inválido.")
        llamadas += int(resultado.get("gemini_llamado") is True)
        detalles.append(_detalle_generacion(caso, resultado, empresa_id, configuracion))
    ejecucion = _ejecucion(
        golden,
        empresa_id,
        configuracion,
        "generacion",
        identificador,
        contrato,
        detalles,
        {"modelo": modelo, "llamadas": llamadas, "maximo": len(casos)},
    )
    return ejecucion


def guardar_resultado(resultado: Mapping[str, Any], destino: Path | None = None) -> Path:
    """Guarda una ejecución local redactada. No publica textos documentales."""
    destino = RUTA_RESULTADOS if destino is None else destino
    with _CANDADO:
        destino.mkdir(parents=True, exist_ok=True)
        nombre = f"{resultado['id']}.json"
        ruta = destino / nombre
        temporal = ruta.with_suffix(".tmp")
        temporal.write_text(json.dumps(resultado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporal.replace(ruta)
        return ruta


def listar_resultados(
    empresa_id: int | None = None,
    destino: Path | None = None,
) -> tuple[dict[str, Any], ...]:
    """Lista ejecuciones locales. Una empresa nunca ve resultados de otra."""
    destino = RUTA_RESULTADOS if destino is None else destino
    if not destino.exists():
        return ()
    salida: list[dict[str, Any]] = []
    for ruta in sorted(destino.glob("*.json")):
        try:
            payload = json.loads(ruta.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        if empresa_id is not None and payload.get("empresa_id") != empresa_id:
            continue
        salida.append(payload)
    return tuple(salida)


def obtener_resultado(identificador: str, empresa_id: int, destino: Path | None = None) -> dict[str, Any]:
    """Lee un resultado propio. Uno ajeno o ausente produce el mismo error."""
    destino = RUTA_RESULTADOS if destino is None else destino
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{7,80}", identificador):
        raise EvaluacionError("Resultado no disponible.")
    ruta = destino / f"{identificador}.json"
    try:
        payload = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EvaluacionError("Resultado no disponible.") from exc
    if not isinstance(payload, dict) or payload.get("empresa_id") != empresa_id or payload.get("id") != identificador:
        raise EvaluacionError("Resultado no disponible.")
    return payload


def cobertura_lexica(respuesta: str, hechos: Sequence[str]) -> dict[str, Any]:
    """Proxy léxico explícito. No es una puntuación de fidelidad semántica."""
    if not hechos:
        return {"metodo": "cobertura_lexica", "valor": None, "hechos": 0, "cubiertos": 0}
    cubiertos = sum(_contiene_hecho(respuesta, hecho) for hecho in hechos)
    return {
        "metodo": "cobertura_lexica",
        "valor": cubiertos / len(hechos),
        "hechos": len(hechos),
        "cubiertos": cubiertos,
        "limitacion": "La coincidencia léxica no demuestra fidelidad semántica.",
    }


def _caso(crudo: Any, documentos: set[tuple[int, str]]) -> Caso:
    if not isinstance(crudo, Mapping):
        raise EvaluacionError("Un caso del Golden Set es inválido.")
    empresa_id = _entero(crudo.get("empresa_id"), "empresa_id")
    tipo = _texto(crudo.get("tipo"), "tipo")
    if tipo not in {"respondible", "no_respondible"}:
        raise EvaluacionError("El tipo de un caso no es válido.")
    referencias_crudas = crudo.get("referencias")
    if not isinstance(referencias_crudas, list):
        raise EvaluacionError("Las referencias de un caso son inválidas.")
    referencias = tuple(_referencia(pieza, empresa_id, documentos) for pieza in referencias_crudas)
    relevantes = [referencia for referencia in referencias if referencia.relevancia > 0]
    if tipo == "respondible" and not relevantes:
        raise EvaluacionError("Un caso respondible no tiene fragmentos relevantes.")
    if tipo == "no_respondible" and relevantes:
        raise EvaluacionError("Un caso no respondible no puede tener relevantes.")
    if tipo == "no_respondible" and crudo.get("respuesta_esperada") != RESPUESTA_AUSENCIA:
        raise EvaluacionError("La abstención esperada no coincide con el contrato RAG.")
    hechos = crudo.get("hechos")
    if not isinstance(hechos, list) or any(not isinstance(hecho, str) or not hecho.strip() for hecho in hechos):
        raise EvaluacionError("Los hechos esperados son inválidos.")
    if tipo == "respondible" and not hechos:
        raise EvaluacionError("Un caso respondible debe declarar sus hechos.")
    return Caso(
        id=_texto(crudo.get("id"), "id"),
        empresa_id=empresa_id,
        pregunta=_texto(crudo.get("pregunta"), "pregunta"),
        tipo=tipo,
        respuesta_esperada=_texto(crudo.get("respuesta_esperada"), "respuesta_esperada"),
        hechos=tuple(hechos),
        referencias=referencias,
        criterio=_texto(crudo.get("criterio"), "criterio"),
    )


def _referencia(crudo: Any, empresa_id: int, documentos: set[tuple[int, str]]) -> Referencia:
    if not isinstance(crudo, Mapping):
        raise EvaluacionError("Una referencia es inválida.")
    documento_id = _texto(crudo.get("documento_id"), "documento_id")
    if (empresa_id, documento_id) not in documentos:
        raise EvaluacionError("Una referencia apunta a un documento no declarado.")
    relevancia = _entero(crudo.get("relevancia"), "relevancia")
    if relevancia not in GRADOS:
        raise EvaluacionError("La relevancia graduada debe ser 0, 1 o 2.")
    return Referencia(
        chunk_id=_texto(crudo.get("chunk_id"), "chunk_id"),
        documento_id=documento_id,
        numero=_entero(crudo.get("numero"), "numero"),
        relevancia=relevancia,
    )


def _detalle_recuperacion(
    caso: Caso,
    claves: Sequence[tuple[str, int]],
    recuperados: Sequence[Mapping[str, Any]],
    metricas: Mapping[str, float | None],
    k: int,
) -> dict[str, Any]:
    grados = {referencia.clave(): referencia.relevancia for referencia in caso.referencias}
    return {
        "caso_id": caso.id,
        "tipo": caso.tipo,
        "pregunta": caso.pregunta,
        "metricas": _redondear(metricas),
        "recuperados": [
            {
                "posicion": indice,
                "documento_id": clave[0],
                "numero": clave[1],
                "similitud": _similitud(recuperados[indice - 1]),
                "relevancia": grados.get(clave, 0),
                "relevante": grados.get(clave, 0) > 0,
            }
            for indice, clave in enumerate(claves[:k], start=1)
        ],
        "referencias": [
            {
                "chunk_id": referencia.chunk_id,
                "documento_id": referencia.documento_id,
                "numero": referencia.numero,
                "relevancia": referencia.relevancia,
                "recuperado": referencia.clave() in claves[:k],
            }
            for referencia in caso.referencias
        ],
    }


def _detalle_generacion(
    caso: Caso,
    resultado: Mapping[str, Any],
    empresa_id: int,
    k: int,
) -> dict[str, Any]:
    fragmentos = resultado.get("fragmentos")
    if not isinstance(fragmentos, Sequence) or isinstance(fragmentos, (str, bytes)):
        raise EvaluacionError("La generación no devolvió fragmentos.")
    claves = _claves_recuperadas(fragmentos, empresa_id)
    metricas = metricas_de_caso(claves, caso, k)
    respuesta = resultado.get("respuesta")
    if not isinstance(respuesta, str):
        raise EvaluacionError("La generación no devolvió una respuesta.")
    citadas = _citas(resultado.get("fuentes"), empresa_id)
    relevantes = {referencia.clave() for referencia in caso.referencias if referencia.relevancia > 0}
    abstencion = respuesta == RESPUESTA_AUSENCIA
    if caso.respondible:
        fidelidad: dict[str, Any] | None = None
        abstencion_correcta = None
        citas_validas = bool(citadas) and citadas <= set(claves[:k]) and bool(citadas & relevantes)
    else:
        fidelidad = None
        abstencion_correcta = abstencion and not citadas
        citas_validas = abstencion_correcta
    return {
        "caso_id": caso.id,
        "tipo": caso.tipo,
        "pregunta": caso.pregunta,
        "respuesta": respuesta,
        "abstencion": abstencion,
        "abstencion_correcta": abstencion_correcta,
        "citas_validas": citas_validas,
        "cobertura_lexica": cobertura_lexica(respuesta, caso.hechos) if caso.respondible else None,
        "fidelidad_semantica": fidelidad,
        "metricas": _redondear(metricas),
        "recuperados": [
            {"posicion": indice, "documento_id": clave[0], "numero": clave[1], "relevancia": _grado(caso, clave)}
            for indice, clave in enumerate(claves[:k], start=1)
        ],
    }


def _ejecucion(
    golden: GoldenSet,
    empresa_id: int,
    configuracion: int,
    modo: str,
    identificador: str,
    contrato: Mapping[str, Any],
    detalles: Sequence[Mapping[str, Any]],
    generacion: Mapping[str, Any] | None,
) -> dict[str, Any]:
    respondibles = [detalle for detalle in detalles if detalle["tipo"] == "respondible"]
    no_respondibles = [detalle for detalle in detalles if detalle["tipo"] == "no_respondible"]
    agregadas = _agregar(respondibles)
    abstencion = _agregar_abstencion(no_respondibles) if generacion is not None else None
    return {
        "id": identificador,
        "version_golden": golden.version,
        "estado_golden": golden.estado,
        "empresa_id": empresa_id,
        "modo": modo,
        "configuracion": configuracion,
        "creado_en": datetime.now(timezone.utc).isoformat(),
        "casos": len(detalles),
        "respondibles": len(respondibles),
        "no_respondibles": len(no_respondibles),
        "metricas": agregadas,
        "abstencion": abstencion,
        "fidelidad_semantica": {
            "estado": "pendiente",
            "motivo": "No hay un método semántico validado; no se publica una puntuación.",
        },
        "contrato": {
            "embeddings": dict(contrato),
            "generacion": None if generacion is None else {"modelo": generacion["modelo"]},
        },
        "llamadas_gemini": 0 if generacion is None else generacion["llamadas"],
        "llamadas_gemini_maximas": 0 if generacion is None else generacion["maximo"],
        "casos_detalle": list(detalles),
    }


def _agregar(detalles: Sequence[Mapping[str, Any]]) -> dict[str, float | None]:
    if not detalles:
        return {"precision": None, "recall": None, "mrr": None, "ndcg": None}
    return {
        nombre: _media(detalle["metricas"][nombre] for detalle in detalles)
        for nombre in ("precision", "recall", "mrr", "ndcg")
    }


def _agregar_abstencion(detalles: Sequence[Mapping[str, Any]]) -> dict[str, float | None]:
    if not detalles:
        return {"casos": 0, "correctas": 0, "tasa": None}
    correctas = sum(detalle.get("abstencion_correcta") is True for detalle in detalles)
    return {"casos": len(detalles), "correctas": correctas, "tasa": correctas / len(detalles)}


def _claves_recuperadas(
    recuperados: Sequence[Mapping[str, Any]],
    empresa_id: int,
) -> tuple[tuple[str, int], ...]:
    claves: list[tuple[str, int]] = []
    for pieza in recuperados:
        if not isinstance(pieza, Mapping):
            raise EvaluacionError("Un resultado recuperado es inválido.")
        propietario = pieza.get("empresa_id", empresa_id)
        if propietario != empresa_id:
            raise EvaluacionError("Se recuperó contenido de otra empresa.")
        documento_id = pieza.get("documento_id")
        numero = pieza.get("numero")
        if not isinstance(documento_id, str) or not isinstance(numero, int) or isinstance(numero, bool):
            raise EvaluacionError("Un resultado recuperado no tiene clave documental.")
        claves.append((documento_id, numero))
    return tuple(claves)


def _citas(fuentes: Any, empresa_id: int) -> set[tuple[str, int]]:
    if fuentes is None:
        return set()
    if not isinstance(fuentes, Sequence) or isinstance(fuentes, (str, bytes)):
        raise EvaluacionError("Las citas devueltas son inválidas.")
    return set(_claves_recuperadas(fuentes, empresa_id))


def _contiene_hecho(respuesta: str, hecho: str) -> bool:
    respuesta_normal = _normalizar(respuesta)
    piezas = [pieza.strip() for pieza in re.split(r"\s+o\s+|\|", hecho) if pieza.strip()]
    return any(_normalizar(pieza) in respuesta_normal for pieza in piezas)


def _normalizar(texto: str) -> str:
    piezas = [pieza.replace(",", ".") for pieza in _TOKEN.findall(texto.casefold())]
    return " ".join(piezas)


def _dcg(claves: Sequence[tuple[str, int]], grados: Mapping[tuple[str, int], int]) -> float:
    return _dcg_grados([grados.get(clave, 0) for clave in claves])


def _dcg_grados(grados: Sequence[int]) -> float:
    return sum((2**grado - 1) / math.log2(posicion + 1) for posicion, grado in enumerate(grados, start=1))


def _media(valores: Any) -> float | None:
    utiles = [valor for valor in valores if valor is not None]
    if not utiles:
        return None
    return round(sum(utiles) / len(utiles), 6)


def _redondear(metricas: Mapping[str, float | None]) -> dict[str, float | None]:
    return {nombre: None if valor is None else round(float(valor), 6) for nombre, valor in metricas.items()}


def _similitud(pieza: Mapping[str, Any]) -> float | None:
    valor = pieza.get("similitud")
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    return round(float(valor), 6)


def _grado(caso: Caso, clave: tuple[str, int]) -> int:
    for referencia in caso.referencias:
        if referencia.clave() == clave:
            return referencia.relevancia
    return 0


def _configuracion(valor: int) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int) or valor not in CONFIGURACIONES:
        raise EvaluacionError("La configuración debe ser 3, 4 o 5.")
    return valor


def _k(k: int) -> None:
    if isinstance(k, bool) or not isinstance(k, int) or k < 1:
        raise EvaluacionError("K debe ser un entero positivo.")


def _texto(valor: Any, campo: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise EvaluacionError(f"El campo {campo} es obligatorio.")
    return valor


def _entero(valor: Any, campo: str) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise EvaluacionError(f"El campo {campo} debe ser entero.")
    return valor
