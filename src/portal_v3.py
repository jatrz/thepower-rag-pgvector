"""Contratos públicos de Enterprise RAG v3.

Traduce el grafo compilado y el Golden Set a datos de interfaz. No llama a
Gemini, Tavily ni PostgreSQL. La comparativa real solo se ejecuta si el
llamador inyecta los dos sistemas y confirma la operación.
"""

from __future__ import annotations

import copy
import json
import os
import threading
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.crag.validacion import url_externa_valida
from src.evaluacion import RUTA_GOLDEN, RUTA_RESULTADOS
from src.rag import SIN_INFORMACION, TOP_K_REFERENCIA

MOTORES = ("legado", "basico", "crag")
RUTA_COMPARATIVA = RUTA_RESULTADOS / "comparativa"
_CANDADO = threading.Lock()
_EN_CURSO: set[int] = set()
_BLOQUEO_RECIENTE_S = 900
_REVISION_VALORES = {
    "respuesta_correcta": frozenset({"si", "no", "pendiente"}),
    "citacion_valida": frozenset({"si", "no", "no_aplicable", "pendiente"}),
    "informacion_inventada": frozenset({"si", "no", "pendiente"}),
}


def grafos_publicos() -> dict[str, Any]:
    """Estructuras del RAG básico y del StateGraph compilado."""
    from src.crag.grafo import _dependencias_inertes, construir_grafo, diagrama_mermaid

    compilado = construir_grafo(_dependencias_inertes())
    dibujo = compilado.get_graph()
    nodos = [nodo for nodo in dibujo.nodes if nodo not in {"__start__", "__end__"}]
    aristas = [
        {
            "origen": arista.source,
            "destino": arista.target,
            "condicional": bool(arista.conditional),
            "decision": arista.data,
        }
        for arista in dibujo.edges
    ]
    return {
        "basico": {
            "sistema": "basico",
            "nodos": ["recuperar", "generar"],
            "aristas": [
                {
                    "origen": "recuperar",
                    "destino": "generar",
                    "condicional": False,
                    "decision": None,
                }
            ],
            "top_k": TOP_K_REFERENCIA,
            "evaluacion_relevancia": "no_aplicable",
            "busqueda_web": "no_aplicable",
            "descripcion": (
                "Recupera cuatro fragmentos y genera con el mismo modelo. "
                "No evalúa relevancia, no reescribe y no busca en Internet."
            ),
        },
        "crag": {
            "sistema": "crag",
            "nodos": nodos,
            "aristas": aristas,
            "top_k": TOP_K_REFERENCIA,
            "candidatos_reranking": 10,
            "reranking_predeterminado": False,
            "mermaid": diagrama_mermaid(),
            "descripcion": (
                "Grafo compilado. El nodo reranking solo se ejecuta si se solicita. "
                "La ruta directa o correctiva sale de la evaluación individual, "
                "no de un umbral de similitud ni de la puntuación del CrossEncoder."
            ),
        },
    }


def traza_basica(pipeline: Any) -> dict[str, Any]:
    """Duraciones reales del básico. Relevancia y web no se fingen en cero."""
    duraciones = {}
    if pipeline is not None:
        for etapa in pipeline.etapas:
            if etapa.ejecutada and etapa.duracion_s is not None:
                duraciones[etapa.nombre] = round(float(etapa.duracion_s), 6)
    nodos = []
    if "recuperacion_postgresql" in duraciones:
        nodos.append({
            "nombre": "recuperar",
            "orden": 1,
            "duracion_s": duraciones["recuperacion_postgresql"],
        })
    if "generacion_gemini" in duraciones:
        nodos.append({
            "nombre": "generar",
            "orden": len(nodos) + 1,
            "duracion_s": duraciones["generacion_gemini"],
        })
    return {
        "sistema": "basico",
        "ruta": "basica",
        "decision": "recuperar y generar, sin evaluación ni búsqueda",
        "nodos": nodos,
        "evaluacion_relevancia": "no_aplicable",
        "busqueda_web": "no_aplicable",
        "reescritura": {"estado": "no_aplicable", "consulta": None},
        "busqueda": {"estado": "no_aplicable", "resultados": []},
        "evaluaciones": [],
        "llamadas_gemini": 1 if "generacion_gemini" in duraciones else None,
        "busquedas_externas": None,
        "abstencion": None,
        "errores": [],
    }


def traza_crag(resultado: Any) -> dict[str, Any]:
    """Traza serializable. No inventa la consulta rechazada ni duraciones."""
    relevantes = {
        (item["documento_id"], item["numero"]) for item in resultado.relevantes
    }
    irrelevantes = {
        (item["documento_id"], item["numero"]) for item in resultado.irrelevantes
    }
    evaluaciones = []
    for fragmento in resultado.fragmentos:
        clave = (fragmento["documento_id"], fragmento["numero"])
        if clave in relevantes:
            relevante: bool | None = True
        elif clave in irrelevantes:
            relevante = False
        else:
            relevante = None
        evaluaciones.append({
            "documento_id": fragmento["documento_id"],
            "numero": fragmento["numero"],
            "relevante": relevante,
        })
    externos = _resultados_externos_publicos(resultado)
    consulta = resultado.consulta_reescrita if isinstance(resultado.consulta_reescrita, str) else None
    rechazada = any("ValidacionCragError" in error for error in resultado.errores)
    if rechazada:
        consulta = None
    return {
        "sistema": "crag",
        "ruta": resultado.ruta,
        "decision": resultado.decision,
        "nodos": [
            {
                "nombre": nodo["nombre"],
                "orden": nodo["orden"],
                "duracion_s": round(float(nodo["duracion_s"]), 6),
            }
            for nodo in resultado.nodos
            if nodo.get("duracion_s") is not None
        ],
        "evaluaciones": evaluaciones,
        "reescritura": {
            "estado": (
                "rechazada" if rechazada
                else "aceptada" if consulta
                else "no_ejecutada"
            ),
            "consulta": consulta,
        },
        "busqueda": {
            "estado": resultado.busqueda_externa,
            "resultados": externos,
            "proveedor": resultado.proveedor_busqueda,
            "obtenidos": resultado.resultados_obtenidos,
            "aceptados": resultado.resultados_aceptados,
        },
        "citados_internos": [
            {"documento_id": fuente.documento_id, "numero": fuente.numero}
            for fuente in resultado.fuentes_internas
        ],
        "citados_externos": [item["url"] for item in externos if item.get("citada") is True],
        "llamadas_gemini": resultado.llamadas_gemini,
        "busquedas_externas": resultado.busquedas_externas,
        "abstencion": resultado.abstencion,
        "errores": list(resultado.errores),
        "duracion_total_s": round(float(resultado.duracion_total_s), 6),
        "reranking_solicitado": getattr(resultado, "reranking_solicitado", False) is True,
        "reranking": getattr(resultado, "informe_reranking", None),
        "tiempos_recuperacion": getattr(resultado, "tiempos_recuperacion", None),
    }


def vista_comparativa(
    empresa_id: int,
    destino: Path | None = None,
    comparativa_id: str | None = None,
) -> dict[str, Any]:
    """Quince filas de EventHub pendientes si no hay ejecución persistida."""
    casos = _casos_crudos(empresa_id)
    disponibles = _comparativas_completas(empresa_id, destino)
    if comparativa_id:
        completa = next((item for item in disponibles if item.get("id") == comparativa_id), None)
        if completa is None:
            raise KeyError("comparativa_desconocida")
    else:
        completa = disponibles[0] if disponibles else None
    incompleta = None if completa else _cargar_incompleta(empresa_id, destino)
    origen = completa or incompleta
    filas = []
    for caso in casos:
        juicio = _juicios_de(origen, caso["id"]) if origen else None
        filas.append(_fila_publica(caso, juicio))
    estado = "persistida" if completa else "incompleta" if incompleta else "pendiente"
    return {
        "id": None if origen is None else origen.get("id"),
        "empresa_id": empresa_id,
        "version_golden": _version_golden(),
        "top_k": TOP_K_REFERENCIA,
        "estado": estado,
        "ejecucion_real": origen is not None,
        "repetible": False,
        "progreso": _progreso(casos, origen),
        "distribucion": _distribucion(casos),
        "tarjetas": None if origen is None else _tarjetas(filas),
        "casos": filas,
        "disponibles": [
            {
                "id": item.get("id"),
                "completado_en": item.get("completado_en"),
                "procedencia": item.get("procedencia"),
            }
            for item in disponibles
        ],
        "procedencia": None if origen is None else origen.get("procedencia"),
        "modo_ejecucion": None if origen is None else origen.get("modo_ejecucion"),
        "aviso": _aviso_comparativa(estado),
    }


def iniciar_comparativa(empresa_id: int) -> None:
    """Impide dos ejecuciones simultáneas de la misma empresa."""
    with _CANDADO:
        if empresa_id in _EN_CURSO:
            raise RuntimeError("ya_en_curso")
        _EN_CURSO.add(empresa_id)


def cerrar_comparativa(empresa_id: int) -> None:
    with _CANDADO:
        _EN_CURSO.discard(empresa_id)


def ejecutar_comparativa(
    empresa_id: int,
    basico: Callable[[int, str], Any],
    crag: Callable[[int, str], Any],
    destino: Path | None = None,
    repetir: bool = False,
) -> dict[str, Any]:
    """Recorre el Golden Set. Reanuda lo ya medido y no repite una ejecución completa."""
    if repetir is not False:
        raise RuntimeError("repeticion_no_autorizada")
    carpeta = RUTA_COMPARATIVA if destino is None else destino
    bloqueo = carpeta / f".bloqueo-{empresa_id}"
    if not _tomar_bloqueo(bloqueo):
        raise RuntimeError("ya_en_curso")
    try:
        if _ultima_comparativa(empresa_id, destino) is not None:
            return vista_comparativa(empresa_id, destino)
        casos = _casos_crudos(empresa_id)
        payload = _cargar_incompleta(empresa_id, destino) or _payload_nuevo(empresa_id)
        sistemas = (
            ("basico", basico, "rag_basico"),
            ("crag", crag, "crag"),
        )
        for caso in casos:
            fila = _fila_de(payload, caso["id"])
            for clave, sistema, contrato in sistemas:
                if _juicio_aprovechable(fila.get(clave)):
                    continue
                medida = _medir(sistema, empresa_id, caso["pregunta"], caso, contrato)
                medida["motor"] = clave
                medida["top_k"] = TOP_K_REFERENCIA
                fila[clave] = medida
                _upsert_fila(payload, fila)
                payload["estado"] = "incompleta"
                payload["actualizado_en"] = _ahora()
                _escribir(carpeta / f"en-curso-{empresa_id}.json", payload)
                _tocar(bloqueo)
        payload["estado"] = "completa"
        payload["completado_en"] = _ahora()
        _guardar(payload, destino)
        _descartar(carpeta / f"en-curso-{empresa_id}.json")
        return vista_comparativa(empresa_id, destino)
    finally:
        _liberar_bloqueo(bloqueo)


def ejecutar_correccion_crag(
    empresa_id: int,
    crag: Callable[[int, str], Any],
    destino: Path | None = None,
    repetir: bool = False,
) -> dict[str, Any]:
    """Reejecuta solo CRAG y reutiliza los juicios de RAG básico ya persistidos."""
    if repetir is not False:
        raise RuntimeError("repeticion_no_autorizada")
    carpeta = RUTA_COMPARATIVA if destino is None else destino
    bloqueo = carpeta / f".bloqueo-correccion-{empresa_id}"
    if not _tomar_bloqueo(bloqueo):
        raise RuntimeError("ya_en_curso")
    try:
        referencia = _referencia_original(empresa_id, destino)
        if referencia is None:
            raise RuntimeError("sin_referencia")
        referencia_id = str(referencia["id"])
        existente = _correccion_de(empresa_id, destino, referencia_id)
        if existente is not None:
            return vista_comparativa(empresa_id, destino, str(existente["id"]))
        casos = _casos_crudos(empresa_id)
        payload = _cargar_correccion_incompleta(empresa_id, destino) or _payload_correccion(referencia)
        for caso in casos:
            fila = _fila_de(payload, caso["id"])
            if not _juicio_aprovechable(fila.get("basico")):
                original = (_juicios_de(referencia, caso["id"]) or {}).get("basico")
                if not _juicio_aprovechable(original):
                    raise RuntimeError("basico_no_reutilizable")
                fila["basico"] = copy.deepcopy(original)
                fila["basico"]["reutilizado"] = True
                fila["basico"]["procedencia_id"] = referencia_id
            if not _juicio_aprovechable(fila.get("crag")):
                gemini, tavily = _consumo_crag(payload)
                if gemini >= 45 or tavily >= 15:
                    raise RuntimeError("limite_consumo")
                medida = _medir(crag, empresa_id, caso["pregunta"], caso, "crag")
                medida["motor"] = "crag"
                medida["top_k"] = TOP_K_REFERENCIA
                medida["reutilizado"] = False
                fila["crag"] = medida
            _upsert_fila(payload, fila)
            payload["estado"] = "incompleta"
            payload["actualizado_en"] = _ahora()
            payload["consumo"] = _consumo_publico(payload)
            _escribir(carpeta / f"en-curso-correccion-{empresa_id}.json", payload)
            _tocar(bloqueo)
        payload["estado"] = "completa"
        payload["completado_en"] = _ahora()
        payload["consumo"] = _consumo_publico(payload)
        _guardar(payload, destino)
        _descartar(carpeta / f"en-curso-correccion-{empresa_id}.json")
        return vista_comparativa(empresa_id, destino, str(payload["id"]))
    finally:
        _liberar_bloqueo(bloqueo)


def instrumentacion_publica(resultado: Any) -> dict[str, Any] | None:
    """Traza y fragmentos reales para abrir el pipeline sin relanzar servicios."""
    if hasattr(resultado, "nodos") and hasattr(resultado, "busqueda_externa"):
        return {
            "traza": traza_crag(resultado),
            "fragmentos": _fragmentos_instrumentados(resultado),
            "duracion_total_s": round(float(getattr(resultado, "duracion_total_s", 0) or 0), 6),
        }
    pipeline = getattr(resultado, "pipeline", None)
    if pipeline is None:
        return None
    duracion = getattr(resultado, "duracion_s", None)
    return {
        "traza": traza_basica(pipeline),
        "fragmentos": _fragmentos_instrumentados(resultado),
        "duracion_total_s": None if duracion is None else round(float(duracion), 6),
    }


def _fragmentos_instrumentados(resultado: Any) -> list[dict[str, Any]]:
    empresa = getattr(resultado, "empresa_id", None)
    salida = []
    for item in getattr(resultado, "fragmentos", ()) or ():
        if isinstance(item, dict):
            documento = item.get("documento_id")
            numero = item.get("numero")
            titulo = item.get("titulo")
            similitud = item.get("similitud")
            texto_fragmento = item.get("texto")
            empresa_item = item.get("empresa_id", empresa)
        else:
            documento = getattr(item, "documento_id", None)
            numero = getattr(item, "numero", None)
            titulo = getattr(item, "titulo", None)
            similitud = getattr(item, "similitud", None)
            texto_fragmento = getattr(item, "texto", None)
            empresa_item = getattr(item, "empresa_id", empresa)
        if not isinstance(documento, str) or type(numero) is not int:
            continue
        fila: dict[str, Any] = {
            "empresa_id": empresa_item,
            "documento_id": documento,
            "titulo": titulo if isinstance(titulo, str) else documento,
            "numero": numero,
            "texto": texto_fragmento if isinstance(texto_fragmento, str) else "",
        }
        if isinstance(similitud, (int, float)) and not isinstance(similitud, bool):
            fila["similitud"] = float(similitud)
        salida.append(fila)
    return salida


def _resultados_externos_publicos(resultado: Any) -> list[dict[str, Any]]:
    citados = set()
    for fuente in getattr(resultado, "fuentes_externas", ()) or ():
        url = getattr(fuente, "url", None)
        if isinstance(url, str):
            citados.add(url)
    candidatos: list[object] = []
    informe = getattr(resultado, "informe_busqueda", None)
    if isinstance(informe, dict):
        candidatos.extend(informe.get("resultados") or [])
    candidatos.extend(getattr(resultado, "resultados_externos", ()) or ())
    for fuente in getattr(resultado, "fuentes_externas", ()) or ():
        candidatos.append({
            "titulo": getattr(fuente, "titulo", ""),
            "url": getattr(fuente, "url", None),
        })
    vistos: set[str] = set()
    salida = []
    for item in candidatos:
        if isinstance(item, dict):
            url = item.get("url")
            titulo = item.get("titulo")
            puntuacion = item.get("puntuacion")
        else:
            url = getattr(item, "url", None)
            titulo = getattr(item, "titulo", None)
            puntuacion = getattr(item, "puntuacion", None)
        if not isinstance(url, str) or not url_externa_valida(url) or url in vistos:
            continue
        vistos.add(url)
        fila = {
            "titulo": titulo if isinstance(titulo, str) and titulo else url,
            "url": url,
            "citada": url in citados,
        }
        if isinstance(puntuacion, (int, float)) and not isinstance(puntuacion, bool):
            fila["puntuacion"] = float(puntuacion)
        salida.append(fila)
    return salida


def _medir(
    sistema: Callable[[int, str], Any],
    empresa_id: int,
    pregunta: str,
    caso: dict[str, Any],
    clave_contrato: str,
) -> dict[str, Any]:
    import time

    inicio = time.perf_counter()
    try:
        resultado = sistema(empresa_id, pregunta)
    except Exception as exc:
        return {
            "respuesta": None,
            "abstencion": None,
            "respuesta_correcta": "pendiente",
            "citacion_valida": "pendiente",
            "informacion_inventada": "pendiente",
            "tiempo_s": round(time.perf_counter() - inicio, 6),
            "juicio": "error",
            "error": type(exc).__name__,
            "fuentes": [],
        }
    duracion = round(time.perf_counter() - inicio, 6)
    respuesta = getattr(resultado, "respuesta", None)
    fuentes = _fuentes_de(resultado)
    contrato = (caso.get("contrato_sistemas") or {}).get(clave_contrato)
    juicio = _juzgar(contrato, respuesta, fuentes, duracion)
    instrumentacion = instrumentacion_publica(resultado)
    if instrumentacion is not None:
        juicio["instrumentacion"] = instrumentacion
    return juicio


def _juzgar(
    contrato: object,
    respuesta: object,
    fuentes: list[dict[str, Any]],
    duracion: float,
) -> dict[str, Any]:
    """Solo automatiza incumplimientos claros. Lo semántico queda pendiente."""
    abstencion = respuesta == SIN_INFORMACION and not fuentes
    espera_abstencion = contrato == "abstencion"
    if not isinstance(respuesta, str):
        correcta = "pendiente"
        citacion = "pendiente"
        inventada = "pendiente"
        juicio = "error"
    elif espera_abstencion and abstencion:
        correcta = "si"
        citacion = "no_aplicable"
        inventada = "no"
        juicio = "automatico"
    elif espera_abstencion and not abstencion:
        correcta = "no"
        citacion = "no" if not fuentes else "pendiente"
        inventada = "pendiente"
        juicio = "automatico"
    elif not espera_abstencion and abstencion:
        correcta = "no"
        citacion = "no_aplicable"
        inventada = "no"
        juicio = "automatico"
    else:
        correcta = "pendiente"
        citacion = "pendiente" if fuentes else "no"
        inventada = "pendiente"
        juicio = "pendiente"
    return {
        "respuesta": respuesta if isinstance(respuesta, str) else None,
        "abstencion": abstencion if isinstance(respuesta, str) else None,
        "respuesta_correcta": correcta,
        "citacion_valida": citacion,
        "informacion_inventada": inventada,
        "tiempo_s": duracion,
        "juicio": juicio,
        "fuentes": fuentes,
    }


def _fuentes_de(resultado: Any) -> list[dict[str, Any]]:
    internas = []
    for fuente in getattr(resultado, "fuentes", ()) or ():
        documento = getattr(fuente, "documento_id", None)
        numero = getattr(fuente, "numero", None)
        if isinstance(documento, str) and isinstance(numero, int):
            internas.append({"documento_id": documento, "numero": numero})
    for fuente in getattr(resultado, "fuentes_externas", ()) or ():
        url = getattr(fuente, "url", None)
        if isinstance(url, str) and url_externa_valida(url):
            internas.append({"url": url})
    return internas


def _casos_crudos(empresa_id: int) -> list[dict[str, Any]]:
    datos = json.loads(RUTA_GOLDEN.read_text(encoding="utf-8"))
    return [
        caso for caso in datos.get("casos", [])
        if isinstance(caso, dict) and caso.get("empresa_id") == empresa_id
    ]


def _version_golden() -> str:
    datos = json.loads(RUTA_GOLDEN.read_text(encoding="utf-8"))
    version = datos.get("version")
    return version if isinstance(version, str) else ""


def _distribucion(casos: list[dict[str, Any]]) -> dict[str, int]:
    conteo = {"interna": 0, "externa": 0, "ambigua": 0, "sin_categoria": 0}
    for caso in casos:
        categoria = caso.get("categoria")
        if categoria in {"interna", "externa", "ambigua"}:
            conteo[categoria] += 1
        else:
            conteo["sin_categoria"] += 1
    return conteo


def _fila_publica(caso: dict[str, Any], juicio: dict[str, Any] | None) -> dict[str, Any]:
    contrato = caso.get("contrato_sistemas") if isinstance(caso.get("contrato_sistemas"), dict) else {}
    referencias = []
    for ref in caso.get("referencias_oficiales") or []:
        if not isinstance(ref, dict):
            continue
        url = ref.get("url")
        if not isinstance(url, str) or not url_externa_valida(url):
            continue
        referencias.append({
            "url": url,
            "constatacion": ref.get("constatacion"),
            "consultada_en": ref.get("consultada_en"),
        })
    sistemas = juicio or {"basico": _pendiente(), "crag": _pendiente()}
    return {
        "id": caso.get("id"),
        "categoria": caso.get("categoria"),
        "tipo": caso.get("tipo"),
        "pregunta": caso.get("pregunta"),
        "respuesta_esperada": caso.get("respuesta_esperada"),
        "fuentes_esperadas": list(caso.get("fuentes_esperadas") or []),
        "criterios_alucinacion": list(caso.get("criterios_alucinacion") or []),
        "referencias_oficiales": referencias,
        "verificacion_externa": caso.get("verificacion_externa"),
        "contrato": {
            "rag_basico": contrato.get("rag_basico"),
            "crag": contrato.get("crag"),
            "nota": contrato.get("nota"),
        },
        "basico": sistemas["basico"],
        "crag": sistemas["crag"],
    }


def _pendiente() -> dict[str, Any]:
    return {
        "respuesta": None,
        "abstencion": None,
        "respuesta_correcta": "pendiente",
        "citacion_valida": "pendiente",
        "informacion_inventada": "pendiente",
        "tiempo_s": None,
        "juicio": "pendiente",
        "fuentes": [],
    }


def _juicios_de(payload: dict[str, Any], caso_id: object) -> dict[str, Any] | None:
    for caso in payload.get("casos", []):
        if not isinstance(caso, dict) or caso.get("id") != caso_id:
            continue
        basico = caso.get("basico")
        crag = caso.get("crag")
        if not isinstance(basico, dict) and not isinstance(crag, dict):
            return None
        return {
            "basico": basico if isinstance(basico, dict) else _pendiente(),
            "crag": crag if isinstance(crag, dict) else _pendiente(),
        }
    return None


def _tarjetas(filas: list[dict[str, Any]]) -> dict[str, Any]:
    return {"basico": _resumen(filas, "basico"), "crag": _resumen(filas, "crag")}


def _resumen(filas: list[dict[str, Any]], sistema: str) -> dict[str, Any]:
    juicios = [fila[sistema] for fila in filas]
    tiempos = [item["tiempo_s"] for item in juicios if isinstance(item.get("tiempo_s"), (int, float))]
    return {
        "casos": len(juicios),
        "automaticos": sum(item.get("juicio") == "automatico" for item in juicios),
        "pendientes_revision": sum(item.get("juicio") == "pendiente" for item in juicios),
        "errores": sum(item.get("juicio") == "error" for item in juicios),
        "abstenciones_registradas": sum(item.get("abstencion") is True for item in juicios),
        "tiempo_medio_s": round(sum(tiempos) / len(tiempos), 6) if tiempos else None,
        "respuesta_correcta_semantica": None,
        "revisadas": sum(
            isinstance(item.get("revision"), dict) and item["revision"].get("estado") == "revisada"
            for item in juicios
        ),
        "correctas_revisadas": sum(
            isinstance(item.get("revision"), dict) and item["revision"].get("respuesta_correcta") == "si"
            for item in juicios
        ),
    }


def _comparativas_completas(empresa_id: int, destino: Path | None) -> list[dict[str, Any]]:
    carpeta = RUTA_COMPARATIVA if destino is None else destino
    if not carpeta.exists():
        return []
    version = _version_golden()
    candidatas = []
    for ruta in sorted(carpeta.glob("comparativa-*.json")):
        payload = _leer_payload(ruta)
        if (
            payload is not None
            and payload.get("empresa_id") == empresa_id
            and payload.get("version_golden") == version
            and payload.get("top_k") == TOP_K_REFERENCIA
            and payload.get("estado") != "incompleta"
            and _ejecucion_completa(payload)
        ):
            candidatas.append(payload)
    candidatas.sort(key=lambda item: str(item.get("completado_en") or item.get("creado_en") or ""), reverse=True)
    return candidatas


def _ultima_comparativa(empresa_id: int, destino: Path | None) -> dict[str, Any] | None:
    candidatas = _comparativas_completas(empresa_id, destino)
    return candidatas[0] if candidatas else None


def _es_correccion(payload: dict[str, Any]) -> bool:
    procedencia = payload.get("procedencia")
    return isinstance(procedencia, dict) and procedencia.get("tipo") == "correccion_crag"


def _referencia_original(empresa_id: int, destino: Path | None) -> dict[str, Any] | None:
    originales = [item for item in _comparativas_completas(empresa_id, destino) if not _es_correccion(item)]
    if not originales:
        return None
    return min(originales, key=lambda item: str(item.get("completado_en") or item.get("creado_en") or ""))


def _correccion_de(empresa_id: int, destino: Path | None, referencia_id: str) -> dict[str, Any] | None:
    for item in _comparativas_completas(empresa_id, destino):
        procedencia = item.get("procedencia")
        if _es_correccion(item) and isinstance(procedencia, dict) and procedencia.get("referencia_id") == referencia_id:
            return item
    return None


def _payload_correccion(referencia: dict[str, Any]) -> dict[str, Any]:
    payload = _payload_nuevo(int(referencia["empresa_id"]))
    payload["modo_ejecucion"] = "secuencial"
    payload["procedencia"] = {
        "tipo": "correccion_crag",
        "referencia_id": referencia["id"],
        "basico": "reutilizado_sin_reejecucion",
        "crag": "ejecucion_nueva",
        "motivo": "correccion_validador_reescritura",
    }
    return payload


def _consumo_crag(payload: dict[str, Any]) -> tuple[int, int]:
    gemini = 0
    tavily = 0
    for caso in payload.get("casos", []):
        if not isinstance(caso, dict):
            continue
        traza = ((caso.get("crag") or {}).get("instrumentacion") or {}).get("traza") or {}
        if isinstance(traza, dict):
            gemini += int(traza.get("llamadas_gemini") or 0)
            tavily += int(traza.get("busquedas_externas") or 0)
    return gemini, tavily


def _consumo_publico(payload: dict[str, Any]) -> dict[str, int]:
    gemini, tavily = _consumo_crag(payload)
    return {"gemini": gemini, "tavily": tavily, "ejecuciones_crag_nuevas": sum(
        1 for caso in payload.get("casos", [])
        if isinstance(caso, dict) and _juicio_aprovechable((caso.get("crag")))
    )}


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _aviso_comparativa(estado: str) -> str:
    if estado == "persistida":
        return (
            "Ejecución completa persistida. No se repite para no consumir llamadas. "
            "La revisión semántica pendiente no es un cero."
        )
    if estado == "incompleta":
        return (
            "Ejecución incompleta persistida. Reanudar solo llama a los sistemas que faltan. "
            "Lo no medido permanece pendiente."
        )
    return "No hay ejecución comparativa. Los estados pendientes no equivalen a cero."


def _payload_nuevo(empresa_id: int) -> dict[str, Any]:
    return {
        "id": f"comparativa-{uuid.uuid4().hex[:12]}",
        "esquema": "comparativa_s11",
        "empresa_id": empresa_id,
        "version_golden": _version_golden(),
        "top_k": TOP_K_REFERENCIA,
        "estado": "incompleta",
        "creado_en": _ahora(),
        "casos": [],
    }


def _juicio_aprovechable(juicio: object) -> bool:
    if not isinstance(juicio, dict) or not isinstance(juicio.get("tiempo_s"), (int, float)):
        return False
    return isinstance(juicio.get("respuesta"), str) or juicio.get("juicio") == "error"


def _fila_de(payload: dict[str, Any], caso_id: object) -> dict[str, Any]:
    for caso in payload.get("casos", []):
        if isinstance(caso, dict) and caso.get("id") == caso_id:
            return caso
    return {"id": caso_id}


def _upsert_fila(payload: dict[str, Any], fila: dict[str, Any]) -> None:
    casos = payload.setdefault("casos", [])
    for indice, caso in enumerate(casos):
        if isinstance(caso, dict) and caso.get("id") == fila.get("id"):
            casos[indice] = fila
            return
    casos.append(fila)


def _progreso(casos: list[dict[str, Any]], origen: dict[str, Any] | None) -> dict[str, Any]:
    total = len(casos) * 2
    hechas = 0
    if origen:
        for caso in casos:
            juicio = _juicios_de(origen, caso.get("id")) or {}
            hechas += int(_juicio_aprovechable(juicio.get("basico")))
            hechas += int(_juicio_aprovechable(juicio.get("crag")))
    return {"hechas": hechas, "total": total, "completa": total > 0 and hechas == total}


def _tomar_bloqueo(ruta: Path) -> bool:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    if ruta.exists() and time.time() - ruta.stat().st_mtime < _BLOQUEO_RECIENTE_S:
        return False
    _descartar(ruta)
    try:
        descriptor = os.open(ruta, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    os.write(descriptor, b"comparativa\n")
    os.close(descriptor)
    return True


def _tocar(ruta: Path) -> None:
    try:
        os.utime(ruta, None)
    except OSError:
        return


def _liberar_bloqueo(ruta: Path) -> None:
    _descartar(ruta)


def _descartar(ruta: Path) -> None:
    try:
        ruta.unlink()
    except FileNotFoundError:
        return


def _escribir(ruta: Path, payload: dict[str, Any]) -> None:
    with _CANDADO:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = ruta.with_suffix(ruta.suffix + ".tmp")
        temporal.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporal.replace(ruta)


def _cargar_correccion_incompleta(empresa_id: int, destino: Path | None) -> dict[str, Any] | None:
    carpeta = RUTA_COMPARATIVA if destino is None else destino
    payload = _leer_payload(carpeta / f"en-curso-correccion-{empresa_id}.json")
    if (
        payload is None
        or payload.get("empresa_id") != empresa_id
        or payload.get("version_golden") != _version_golden()
        or payload.get("top_k") != TOP_K_REFERENCIA
        or payload.get("estado") == "completa"
        or not _es_correccion(payload)
    ):
        return None
    return payload


def _cargar_incompleta(empresa_id: int, destino: Path | None) -> dict[str, Any] | None:
    carpeta = RUTA_COMPARATIVA if destino is None else destino
    ruta = carpeta / f"en-curso-{empresa_id}.json"
    payload = _leer_payload(ruta)
    if (
        payload is None
        or payload.get("empresa_id") != empresa_id
        or payload.get("version_golden") != _version_golden()
        or payload.get("top_k") != TOP_K_REFERENCIA
        or payload.get("estado") == "completa"
    ):
        return None
    return payload


def _leer_payload(ruta: Path) -> dict[str, Any] | None:
    try:
        payload = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or payload.get("esquema") != "comparativa_s11":
        return None
    return payload


def aplicar_revision_semantica(
    empresa_id: int,
    revisiones: dict[str, dict[str, dict[str, str]]],
    destino: Path | None = None,
    comparativa_id: str | None = None,
) -> dict[str, Any]:
    """Anota una revisión asistida. No llama a Gemini ni a Tavily ni altera respuestas."""
    if comparativa_id:
        payload = next(
            (item for item in _comparativas_completas(empresa_id, destino) if item.get("id") == comparativa_id),
            None,
        )
    else:
        payload = _ultima_comparativa(empresa_id, destino)
    if payload is None:
        raise RuntimeError("sin_ejecucion")
    conocidos = {caso.get("id") for caso in payload.get("casos", []) if isinstance(caso, dict)}
    if set(revisiones) - conocidos:
        raise RuntimeError("caso_desconocido")
    for caso in payload.get("casos", []):
        if not isinstance(caso, dict) or caso.get("id") not in revisiones:
            continue
        for sistema in ("basico", "crag"):
            propuesta = (revisiones.get(caso["id"]) or {}).get(sistema)
            if propuesta is None:
                continue
            juicio = caso.get(sistema)
            if not isinstance(juicio, dict):
                raise RuntimeError("juicio_ausente")
            juicio["revision"] = _revision_valida(propuesta)
    payload["revision_en"] = _ahora()
    carpeta = RUTA_COMPARATIVA if destino is None else destino
    _escribir(carpeta / f"{payload['id']}.json", payload)
    return vista_comparativa(empresa_id, destino)


def _revision_valida(propuesta: object) -> dict[str, str]:
    if not isinstance(propuesta, dict):
        raise RuntimeError("revision_invalida")
    salida = {"estado": "revisada"}
    for campo, admitidos in _REVISION_VALORES.items():
        valor = propuesta.get(campo)
        if valor not in admitidos:
            raise RuntimeError("revision_invalida")
        salida[campo] = valor
    observacion = propuesta.get("observacion", "")
    if not isinstance(observacion, str) or len(observacion) > 500:
        raise RuntimeError("revision_invalida")
    salida["observacion"] = observacion
    return salida


def escribir_evidencia(empresa_id: int, destino: Path | None = None) -> dict[str, Any]:
    """Resumen comparable sin fragmentos ni secretos."""
    vista = vista_comparativa(empresa_id, destino)
    casos = []
    for caso in vista["casos"]:
        sistemas = {}
        for nombre in ("basico", "crag"):
            juicio = caso.get(nombre) or {}
            traza = ((juicio.get("instrumentacion") or {}).get("traza") or {}) if isinstance(juicio, dict) else {}
            sistemas[nombre] = {
                "respuesta": juicio.get("respuesta"),
                "abstencion": juicio.get("abstencion"),
                "tiempo_s": juicio.get("tiempo_s"),
                "juicio_automatico": juicio.get("juicio"),
                "respuesta_correcta_automatica": juicio.get("respuesta_correcta"),
                "revision": juicio.get("revision"),
                "ruta": traza.get("ruta") if isinstance(traza, dict) else None,
                "decision": traza.get("decision") if isinstance(traza, dict) else None,
                "llamadas_gemini": traza.get("llamadas_gemini") if isinstance(traza, dict) else None,
                "busquedas_externas": traza.get("busquedas_externas") if isinstance(traza, dict) else None,
                "fuentes": juicio.get("fuentes") or [],
            }
        casos.append({
            "id": caso.get("id"),
            "categoria": caso.get("categoria"),
            "pregunta": caso.get("pregunta"),
            "contrato": caso.get("contrato"),
            "sistemas": sistemas,
        })
    evidencia = {
        "esquema": "evidencia_comparativa_s11",
        "empresa_id": empresa_id,
        "version_golden": vista["version_golden"],
        "top_k": vista["top_k"],
        "estado": vista["estado"],
        "progreso": vista["progreso"],
        "tarjetas": vista["tarjetas"],
        "casos": casos,
        "generada_en": _ahora(),
    }
    carpeta = RUTA_RESULTADOS if destino is None else destino
    _escribir(carpeta / "evidencia_comparativa.json", evidencia)
    return evidencia


def _ejecucion_completa(payload: dict[str, Any]) -> bool:
    casos = _casos_crudos(int(payload["empresa_id"]))
    return _progreso(casos, payload)["completa"] is True


def _guardar(payload: dict[str, Any], destino: Path | None) -> None:
    carpeta = RUTA_COMPARATIVA if destino is None else destino
    with _CANDADO:
        carpeta.mkdir(parents=True, exist_ok=True)
        ruta = carpeta / f"{payload['id']}.json"
        temporal = ruta.with_suffix(".tmp")
        temporal.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporal.replace(ruta)
