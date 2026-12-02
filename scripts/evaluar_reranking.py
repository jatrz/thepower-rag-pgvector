"""Compara recuperación coseno y CrossEncoder local. No llama a Gemini ni a Tavily.

Los juicios se leen de data/evaluacion/referencias_recuperacion_v31.json.
No se reescriben después de ver puntuaciones. La ejecución es secuencial.
"""

from __future__ import annotations

import csv
import json
import statistics
import time
from pathlib import Path

from src.config import RAIZ_PROYECTO
from src.crag.grafo import diagrama_mermaid
from src.documentos import identificar_fragmentos
from src.instrumentacion import RegistroEtapas
from src.metricas_recuperacion import media, mediana, mrr_en_k, ndcg_en_k, precision_en_k, recall_en_k
from src.reranking import MODELO_RERANKER, REVISION_RERANKER, cargar_modelo, reordenar
from src.retrieval import buscar

EMPRESA = 1
REPETICIONES = 3
K = 4
CANDIDATOS = 10
REFERENCIA = RAIZ_PROYECTO / "data" / "evaluacion" / "referencias_recuperacion_v31.json"
SALIDA = RAIZ_PROYECTO / "evidencias"
HISTORICAS = (
    RAIZ_PROYECTO / "data" / "evaluacion" / "resultados" / "comparativa" / "comparativa-1209cf51180a.json",
    RAIZ_PROYECTO / "data" / "evaluacion" / "resultados" / "comparativa" / "comparativa-6061a09b1788.json",
)


def main() -> None:
    referencia = json.loads(REFERENCIA.read_text(encoding="utf-8"))
    _verificar_juicios(referencia)
    cargar_modelo()
    _calentar(referencia["casos"][0]["pregunta"])
    casos = [_evaluar_caso(caso) for caso in referencia["casos"]]
    resumen = _resumen(casos)
    latencias = _latencias(casos)
    historico = _historico()
    payload = {
        "estado": "persistida",
        "version_referencia": referencia["version"],
        "empresa_id": EMPRESA,
        "modo_ejecucion": "secuencial",
        "repeticiones_calientes": REPETICIONES,
        "modelo": MODELO_RERANKER,
        "revision": REVISION_RERANKER,
        "dispositivo": "cpu",
        "llamadas_gemini": 0,
        "llamadas_tavily": 0,
        "revision_semantica": "asistida_no_independiente",
        "aviso": referencia["limitacion"],
        "resumen": resumen,
        "casos": casos,
        "latencias": latencias,
        "historico_no_comparable_directamente": historico,
    }
    SALIDA.mkdir(exist_ok=True)
    _escribir_json(SALIDA / "resultados_reranking.json", payload)
    _escribir_csv(SALIDA / "resultados_reranking.csv", casos)
    _escribir_markdown(SALIDA / "evaluacion_recuperacion_reranking.md", payload)
    _escribir_latencias(SALIDA / "analisis_latencias.md", payload)
    (SALIDA / "stategraph_v31.mmd").write_text(diagrama_mermaid(), encoding="utf-8")
    print(json.dumps(resumen, ensure_ascii=False, indent=2))


def _verificar_juicios(referencia: dict) -> None:
    ids = [item["chunk_id"] for caso in referencia["casos"] for item in caso["relevantes"]]
    encontrados = identificar_fragmentos(EMPRESA, ids)
    for caso in referencia["casos"]:
        for item in caso["relevantes"]:
            if encontrados.get(item["chunk_id"]) != (item["documento_id"], item["numero"]):
                raise SystemExit(f"Juicio no resoluble: {caso['id']} {item['chunk_id']}")


def _calentar(pregunta: str) -> None:
    registro = RegistroEtapas()
    encontrados = buscar(EMPRESA, pregunta, CANDIDATOS, registro=registro)
    reordenar(pregunta, [_fila(item) for item in encontrados])


def _evaluar_caso(caso: dict) -> dict:
    grados = {f"{item['documento_id']}:{item['numero']}": int(item["grado"]) for item in caso["relevantes"]}
    relevantes = {clave for clave, grado in grados.items() if grado >= 1}
    repeticiones = []
    for _ in range(REPETICIONES):
        registro = RegistroEtapas()
        inicio = time.perf_counter()
        encontrados = buscar(EMPRESA, caso["pregunta"], CANDIDATOS, registro=registro)
        duracion_busqueda = time.perf_counter() - inicio
        filas = [_fila(item) for item in encontrados]
        informe = reordenar(caso["pregunta"], filas, k=K)
        tiempos = {
            etapa.nombre: etapa.duracion_s
            for etapa in registro._etapas
            if etapa.ejecutada and etapa.duracion_s is not None
        }
        repeticiones.append({
            "embedding_s": tiempos.get("embedding_pregunta"),
            "postgresql_s": tiempos.get("recuperacion_postgresql"),
            "busqueda_total_s": duracion_busqueda,
            "inferencia_s": informe["duracion_inferencia_s"],
            "orden_coseno": [f"{item['documento_id']}:{item['numero']}" for item in filas],
            "orden_reranking": [
                f"{item['documento_id']}:{item['numero']}"
                for item in informe["fragmentos"]
            ],
            "informe": {
                clave: valor for clave, valor in informe.items() if clave != "seleccionados"
            },
        })
    base = repeticiones[0]
    if any(item["orden_reranking"] != base["orden_reranking"] for item in repeticiones):
        raise SystemExit(f"El orden de reranking no es estable en {caso['id']}.")
    coseno = base["orden_coseno"]
    rerank = base["orden_reranking"]
    return {
        "id": caso["id"],
        "pregunta": caso["pregunta"],
        "relevantes": caso["relevantes"],
        "metricas": {
            "coseno": _metricas(coseno, relevantes, grados),
            "reranking": _metricas(rerank, relevantes, grados),
        },
        "recall_10": recall_en_k(coseno, relevantes, CANDIDATOS),
        "repeticiones": [
            {clave: valor for clave, valor in item.items() if clave != "informe"}
            | {"inferencia_s": item["inferencia_s"]}
            for item in repeticiones
        ],
        "ranking": base["informe"],
    }


def _metricas(orden: list[str], relevantes: set[str], grados: dict[str, int]) -> dict[str, float]:
    return {
        "precision_4": precision_en_k(orden, relevantes, K),
        "recall_4": recall_en_k(orden, relevantes, K),
        "mrr_4": mrr_en_k(orden, relevantes, K),
        "ndcg_4": ndcg_en_k(orden, grados, K),
    }


def _resumen(casos: list[dict]) -> dict:
    salida = {}
    for sistema in ("coseno", "reranking"):
        salida[sistema] = {
            nombre: media([caso["metricas"][sistema][nombre] for caso in casos])
            for nombre in ("precision_4", "recall_4", "mrr_4", "ndcg_4")
        }
    salida["recall_10_medio"] = media([caso["recall_10"] for caso in casos])
    return salida


def _latencias(casos: list[dict]) -> dict:
    def valores(nombre: str) -> list[float]:
        return [
            float(rep[nombre])
            for caso in casos
            for rep in caso["repeticiones"]
            if isinstance(rep.get(nombre), (int, float))
        ]

    return {
        nombre: {"media_s": media(serie), "mediana_s": mediana(serie), "n": len(serie)}
        for nombre, serie in (
            ("embedding", valores("embedding_s")),
            ("postgresql", valores("postgresql_s")),
            ("inferencia_reranking", valores("inferencia_s")),
            ("busqueda_total", valores("busqueda_total_s")),
        )
    }


def _historico() -> list[dict]:
    salida = []
    for ruta in HISTORICAS:
        if not ruta.is_file():
            continue
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        nodos: dict[str, list[float]] = {}
        for caso in _casos_historicos(datos):
            crag = caso.get("crag") if isinstance(caso, dict) else None
            traza = ((crag or {}).get("instrumentacion") or {}).get("traza") if isinstance(crag, dict) else None
            if not isinstance(traza, dict):
                continue
            for nodo in traza.get("nodos") or []:
                if isinstance(nodo, dict) and isinstance(nodo.get("duracion_s"), (int, float)):
                    nodos.setdefault(str(nodo.get("nombre")), []).append(float(nodo["duracion_s"]))
        salida.append({
            "archivo": ruta.name,
            "nota": "Tiempos de experimentos anteriores. No se suman con la inferencia nueva ni se atribuyen al reranking.",
            "nodos": {
                nombre: {"media_s": statistics.fmean(serie), "n": len(serie)}
                for nombre, serie in nodos.items()
            },
        })
    return salida


def _casos_historicos(datos: dict) -> list:
    for clave in ("casos", "resultados", "preguntas"):
        if isinstance(datos.get(clave), list):
            return datos[clave]
    return []


def _fila(item) -> dict:
    return {
        "empresa_id": item.empresa_id,
        "documento_id": item.documento_id,
        "numero": item.numero,
        "texto": item.texto,
        "similitud": item.similitud,
    }


def _escribir_json(ruta: Path, payload: dict) -> None:
    temporal = ruta.with_suffix(".json.tmp")
    temporal.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporal.replace(ruta)


def _escribir_csv(ruta: Path, casos: list[dict]) -> None:
    with ruta.open("w", encoding="utf-8", newline="") as archivo:
        writer = csv.DictWriter(
            archivo,
            fieldnames=["id", "sistema", "precision_4", "recall_4", "mrr_4", "ndcg_4", "recall_10"],
        )
        writer.writeheader()
        for caso in casos:
            for sistema in ("coseno", "reranking"):
                writer.writerow({"id": caso["id"], "sistema": sistema, "recall_10": caso["recall_10"], **caso["metricas"][sistema]})


def _escribir_markdown(ruta: Path, payload: dict) -> None:
    lineas = [
        "# Evaluación de recuperación con reranking",
        "",
        "Revisión asistida, no validación humana independiente. Cero llamadas a Gemini y Tavily.",
        f"Modelo: `{payload['modelo']}` revisión `{payload['revision']}`. Ejecución {payload['modo_ejecucion']}.",
        "",
        "| Sistema | Precision@4 | Recall@4 | MRR@4 | nDCG@4 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for sistema in ("coseno", "reranking"):
        metricas = payload["resumen"][sistema]
        lineas.append(
            f"| {sistema} | {_fmt(metricas['precision_4'])} | {_fmt(metricas['recall_4'])} | {_fmt(metricas['mrr_4'])} | {_fmt(metricas['ndcg_4'])} |"
        )
    lineas.append("")
    lineas.append(f"Recall@10 medio de los candidatos, común a ambos órdenes: {_fmt(payload['resumen']['recall_10_medio'])}.")
    lineas.append("")
    lineas.append("Una mejora de recuperación no demuestra mejores respuestas finales ni menos búsquedas web.")
    ruta.write_text("\n".join(lineas) + "\n", encoding="utf-8")


def _escribir_latencias(ruta: Path, payload: dict) -> None:
    lineas = [
        "# Análisis de latencias",
        "",
        "Las repeticiones calientes son secuenciales y locales. No incluyen generación ni búsqueda web.",
        "",
        "| Etapa | Media (s) | Mediana (s) | n |",
        "| --- | ---: | ---: | ---: |",
    ]
    for nombre, valores in payload["latencias"].items():
        lineas.append(f"| {nombre} | {_fmt(valores['media_s'])} | {_fmt(valores['mediana_s'])} | {valores['n']} |")
    lineas.extend(["", "## Experimentos anteriores", ""])
    for item in payload["historico_no_comparable_directamente"]:
        lineas.append(f"### {item['archivo']}")
        lineas.append("")
        lineas.append(item["nota"])
        lineas.append("")
        for nombre, valores in item["nodos"].items():
            lineas.append(f"- {nombre}: media {_fmt(valores['media_s'])} s (n={valores['n']})")
        lineas.append("")
    ruta.write_text("\n".join(lineas), encoding="utf-8")


def _fmt(valor) -> str:
    return "—" if valor is None else f"{valor:.4f}"


if __name__ == "__main__":
    main()
