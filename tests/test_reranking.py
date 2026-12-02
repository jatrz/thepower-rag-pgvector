"""Reranking local y métricas. No descarga el modelo ni llama a Gemini."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.api import ConsultaEntrada
from src.crag.validacion import fragmento_desde_objeto
from src.crag.grafo import construir_grafo, decision_reranking
from src.crag.nodos import Dependencias
from src.metricas_recuperacion import media, mediana, mrr_en_k, ndcg_en_k, precision_en_k, recall_en_k
from src import reranking as modulo


def _fragmento(empresa: int, numero: int, texto: str = "texto suficiente") -> dict:
    return {
        "empresa_id": empresa,
        "documento_id": "doc",
        "titulo": "Documento",
        "numero": numero,
        "texto": texto,
        "similitud": 0.5,
    }


def test_contrato_rechaza_reranking_no_booleano() -> None:
    with pytest.raises(ValidationError):
        ConsultaEntrada(empresa_id=1, pregunta="¿Horario?", top_k=4, motor="crag", reranking="si")
    valido = ConsultaEntrada(empresa_id=1, pregunta="¿Horario?", top_k=4, motor="crag")
    assert valido.reranking is False


def test_empate_conserva_el_orden_original(monkeypatch) -> None:
    monkeypatch.setattr(modulo, "_puntuar", lambda _pregunta, candidatos: [1.0] * len(candidatos))
    informe = modulo.reordenar("pregunta válida", [_fragmento(1, 1), _fragmento(1, 2)])
    assert [fila["numero"] for fila in informe["seleccionados"]] == [1, 2]
    assert informe["ejecutado"] is True


def test_mezcla_de_empresas_falla() -> None:
    try:
        modulo.reordenar("pregunta válida", [_fragmento(1, 1), _fragmento(2, 2)])
    except modulo.RerankingError:
        return
    raise AssertionError("debía rechazar la mezcla")


def test_fallo_del_modelo_no_devuelve_el_orden_original(monkeypatch) -> None:
    def fallar(_pregunta, _candidatos):
        raise modulo.RerankingError("modelo")

    monkeypatch.setattr(modulo, "_puntuar", fallar)
    try:
        modulo.reordenar("pregunta válida", [_fragmento(1, 1)])
    except modulo.RerankingError:
        return
    raise AssertionError("el fallo no puede parecer un reranking")


def test_metricas_de_recuperacion() -> None:
    orden = ["a", "b", "c", "d"]
    relevantes = {"b", "d", "z"}
    assert precision_en_k(orden, relevantes, 4) == 0.5
    assert recall_en_k(orden, relevantes, 4) == 2 / 3
    assert mrr_en_k(orden, relevantes, 4) == 0.5
    assert ndcg_en_k(orden, {"b": 2, "d": 1}, 4) > 0
    assert media([]) is None
    assert mediana([3, 1, 2]) == 2


def test_grafo_omite_reranking_si_no_se_solicita() -> None:
    assert decision_reranking({"reranking_solicitado": False, "error_fatal": False}) == "evaluar"
    assert decision_reranking({"reranking_solicitado": True, "error_fatal": True}) == "evaluar"
    assert decision_reranking({"reranking_solicitado": True, "error_fatal": False}) == "reranking"
    grafo = construir_grafo(Dependencias(recuperar=lambda *_: [], completar=lambda **_: {}))
    nombres = set(grafo.get_graph().nodes)
    assert "reranking" in nombres
    assert "evaluar_documentos" in nombres


def test_nodo_selecciona_cuatro_y_registra_tiempo() -> None:
    from src.crag.nodos import recuperar, reranking

    def recuperar_fn(_empresa, _pregunta):
        return [fragmento_desde_objeto(_fragmento(1, indice, f"texto {indice}")) for indice in range(1, 6)]

    recuperar_fn.tiempos = {"embedding_pregunta": 0.01, "recuperacion_postgresql": 0.02}
    estado = {"empresa_id": 1, "pregunta": "pregunta válida", "reranking_solicitado": True, "errores": []}
    deps = Dependencias(
        recuperar=recuperar_fn,
        completar=lambda **_: {},
        reranker=lambda _pregunta, candidatos: {
            "seleccionados": candidatos[:4],
            "modelo": "doble",
            "candidatos": len(candidatos),
            "seleccionados_n": 4,
            "duracion_inferencia_s": 0.2,
            "fragmentos": [],
        },
    )
    cambio = recuperar(estado, deps)
    assert cambio["fragmentos"] == []
    assert cambio["tiempos_recuperacion"]["embedding_pregunta"] == 0.01
    seleccionado = reranking({**estado, **cambio}, deps)
    assert len(seleccionado["fragmentos"]) == 4
    assert "seleccionados" not in seleccionado["informe_reranking"]
