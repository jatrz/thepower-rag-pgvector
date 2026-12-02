"""Evaluación académica offline. No abre PostgreSQL ni llama a Gemini."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_RAIZ = Path(__file__).resolve().parents[1]
if str(_RAIZ) not in sys.path:
    sys.path.insert(0, str(_RAIZ))

from src.evaluacion import (  # noqa: E402
    Caso,
    EvaluacionError,
    Referencia,
    cargar_golden,
    cobertura_lexica,
    evaluar_generacion,
    evaluar_recuperacion,
    mrr_at_k,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    validar_contra_catalogo,
    validar_huellas_vivas,
)
from src.api import app  # noqa: E402

AUSENCIA = "No tengo esa información."


def _caso(identificador: str, empresa: int, tipo: str, refs: tuple[tuple[str, int, int], ...]) -> Caso:
    return Caso(
        id=identificador,
        empresa_id=empresa,
        pregunta="pregunta de prueba",
        tipo=tipo,
        respuesta_esperada="hecho esperado" if tipo == "respondible" else AUSENCIA,
        hechos=("hecho",) if tipo == "respondible" else (),
        referencias=tuple(
            Referencia("c" * 64, documento, numero, grado) for documento, numero, grado in refs
        ),
        criterio="prueba",
    )


def test_metricas_calculadas_de_forma_independiente() -> None:
    claves = [("doc", 2), ("doc", 9), ("doc", 1)]
    relevantes = {("doc", 1), ("doc", 2)}
    grados = {("doc", 2): 2, ("doc", 1): 1}
    assert precision_at_k(claves, relevantes, 3) == pytest.approx(2 / 3)
    assert recall_at_k(claves, relevantes, 3) == pytest.approx(1)
    assert mrr_at_k(claves, relevantes, 3) == pytest.approx(1)
    dcg = (2**2 - 1) / math.log2(2) + 0 + (2**1 - 1) / math.log2(4)
    idcg = (2**2 - 1) / math.log2(2) + (2**1 - 1) / math.log2(3)
    assert ndcg_at_k(claves, grados, 3) == pytest.approx(dcg / idcg)
    assert precision_at_k([("doc", 1)], relevantes, 3) == pytest.approx(1 / 3)
    assert mrr_at_k([("doc", 9)], relevantes, 3) == 0
    assert recall_at_k(claves, set(), 3) is None


def test_agregacion_excluye_no_respondibles_y_no_oculta_fallos() -> None:
    golden = cargar_golden()
    empresa = 1
    propios = [caso for caso in golden.de_empresa(empresa) if caso.respondible][:1]
    ajenos = [caso for caso in golden.de_empresa(empresa) if not caso.respondible][:1]
    reducido = golden.__class__(
        version=golden.version,
        estado=golden.estado,
        criterio=golden.criterio,
        creado_en=golden.creado_en,
        huella_corpus=golden.huella_corpus,
        documentos=golden.documentos,
        casos=tuple(propios + ajenos),
    )
    relevante = propios[0].referencias[0]

    def recuperar(_pregunta: str, _k: int):
        return [{"empresa_id": empresa, "documento_id": relevante.documento_id, "numero": relevante.numero, "similitud": 0.5}]

    resultado = evaluar_recuperacion(reducido, empresa, 3, recuperar, "ev-prueba0001", {"modelo": "local"})
    assert resultado["metricas"]["precision"] == pytest.approx(1 / 3)
    assert resultado["no_respondibles"] == 1
    assert resultado["llamadas_gemini"] == 0

    def fallar(pregunta: str, k: int):
        if pregunta == ajenos[0].pregunta:
            raise RuntimeError("infraestructura")
        return recuperar(pregunta, k)

    with pytest.raises(EvaluacionError, match="calidad cero"):
        evaluar_recuperacion(reducido, empresa, 3, fallar, "ev-prueba0002", {"modelo": "local"})


def test_abstencion_citas_y_aislamiento() -> None:
    golden = cargar_golden()
    caso = next(caso for caso in golden.de_empresa(2) if not caso.respondible)
    respondible = next(caso for caso in golden.de_empresa(2) if caso.respondible)
    reducido = golden.__class__(**{**golden.__dict__, "casos": (caso, respondible)})
    referencia = respondible.referencias[-1]

    def generar(pregunta: str, _k: int):
        if pregunta == caso.pregunta:
            return {"respuesta": AUSENCIA, "fragmentos": [], "fuentes": [], "gemini_llamado": False}
        return {
            "respuesta": "La respuesta contiene " + respondible.hechos[0],
            "fragmentos": [
                {"empresa_id": 2, "documento_id": "otro", "numero": 1},
                {"empresa_id": 2, "documento_id": "otro", "numero": 2},
                {"empresa_id": 2, "documento_id": "otro", "numero": 3},
                {"empresa_id": 2, "documento_id": "otro", "numero": 4},
                {"empresa_id": 2, "documento_id": referencia.documento_id, "numero": referencia.numero},
            ],
            "fuentes": [{"empresa_id": 2, "documento_id": referencia.documento_id, "numero": referencia.numero}],
            "gemini_llamado": True,
        }

    with pytest.raises(EvaluacionError, match="confirmación"):
        evaluar_generacion(reducido, 2, 5, generar, "ev-prueba0003", {}, "modelo", False)
    resultado = evaluar_generacion(reducido, 2, 5, generar, "ev-prueba0004", {}, "modelo", True)
    detalle_ausencia = next(item for item in resultado["casos_detalle"] if item["caso_id"] == caso.id)
    detalle = next(item for item in resultado["casos_detalle"] if item["caso_id"] == respondible.id)
    assert detalle_ausencia["abstencion_correcta"] is True
    assert detalle["citas_validas"] is True
    assert detalle["fidelidad_semantica"] is None
    assert resultado["fidelidad_semantica"]["estado"] == "pendiente"
    assert resultado["llamadas_gemini"] == 1
    assert resultado["llamadas_gemini_maximas"] == 2
    assert "semántica" in cobertura_lexica("texto", ["hecho"])["limitacion"]

    def ajeno(_pregunta: str, _k: int):
        return [{"empresa_id": 1, "documento_id": "ha-vacaciones", "numero": 1}]

    with pytest.raises(EvaluacionError, match="otra empresa"):
        evaluar_recuperacion(reducido, 2, 3, ajeno, "ev-prueba0005", {})


def test_golden_set_integro_y_versionado() -> None:
    golden = cargar_golden()
    assert len(golden.casos) == 25
    assert golden.estado == "propuesta_asistida_pendiente_revision"
    conteo = {}
    for caso in golden.casos:
        conteo[(caso.empresa_id, caso.tipo)] = conteo.get((caso.empresa_id, caso.tipo), 0) + 1
        if caso.tipo == "no_respondible":
            assert caso.referencias == ()
            assert caso.respuesta_esperada == AUSENCIA
    assert conteo == {
        (1, "respondible"): 6,
        (1, "no_respondible"): 9,
        (2, "respondible"): 4,
        (2, "no_respondible"): 1,
        (3, "respondible"): 4,
        (3, "no_respondible"): 1,
    }
    crudo = json.loads((_RAIZ / "data" / "evaluacion" / "golden_set.json").read_text(encoding="utf-8"))
    categorias = {}
    for caso in crudo["casos"]:
        if caso["empresa_id"] != 1:
            continue
        categorias[caso["categoria"]] = categorias.get(caso["categoria"], 0) + 1
    assert categorias == {"interna": 6, "externa": 5, "ambigua": 4}
    cubiertos = {
        (caso.empresa_id, referencia.documento_id)
        for caso in golden.casos
        if caso.respondible
        for referencia in caso.referencias
        if referencia.relevancia > 0
    }
    declarados = {(int(doc["empresa_id"]), doc["documento_id"]) for doc in golden.documentos}
    assert cubiertos == declarados
    assert len(declarados) == 16
    catalogo = {
        (int(doc["empresa_id"]), doc["documento_id"]): {
            "sha256": doc["sha256"],
            "version": doc["version"],
            "fragmentos": {
                referencia.chunk_id: {"numero": referencia.numero}
                for caso in golden.casos
                if caso.empresa_id == int(doc["empresa_id"])
                for referencia in caso.referencias
                if referencia.documento_id == doc["documento_id"]
            },
        }
        for doc in golden.documentos
    }
    validar_contra_catalogo(golden, catalogo)
    with pytest.raises(EvaluacionError):
        validar_huellas_vivas(golden, 1, {})


def test_api_evaluacion_aislada_sin_conexiones(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src import evaluacion

    monkeypatch.setattr(evaluacion, "RUTA_RESULTADOS", tmp_path)
    cliente = TestClient(app)
    golden = cliente.get("/api/evaluacion/golden", params={"empresa_id": 2})
    assert golden.status_code == 200
    cuerpo = golden.json()
    assert cuerpo["empresa_id"] == 2
    assert all(caso["id"].startswith("cs-") for caso in cuerpo["casos"])
    assert "ha-vacaciones" not in golden.text
    plan = cliente.get("/api/evaluacion/plan", params={"empresa_id": 2})
    assert plan.status_code == 200
    assert plan.json()["llamadas_maximas_por_configuracion"] == 5
    assert plan.json()["llamadas_maximas_totales"] == 15
    rechazada = cliente.post("/api/evaluacion/generacion", json={"empresa_id": 2, "configuracion": 5, "confirmar": False})
    assert rechazada.status_code == 422
    assert "5" in rechazada.json()["detalle"]
    invalida = cliente.post("/api/evaluacion/recuperacion", json={"empresa_id": 2, "configuracion": 2})
    assert invalida.status_code == 422

    def huellas(empresa_id: int):
        return {
            doc["documento_id"]: (doc["version"], doc["sha256"])
            for doc in cargar_golden().documentos
            if int(doc["empresa_id"]) == empresa_id
        }

    def identificar(empresa_id: int, chunk_ids: list[str]):
        golden_local = cargar_golden()
        return {
            referencia.chunk_id: (referencia.documento_id, referencia.numero)
            for caso in golden_local.de_empresa(empresa_id)
            for referencia in caso.referencias
            if referencia.chunk_id in chunk_ids
        }

    def buscar(empresa_id: int, _pregunta: str, top_k: int):
        assert empresa_id == 2
        referencia = next(caso.referencias[0] for caso in cargar_golden().de_empresa(2) if caso.respondible)
        return [
            type("Pieza", (), {
                "empresa_id": 2,
                "documento_id": referencia.documento_id,
                "numero": referencia.numero,
                "similitud": 0.8,
            })()
        ][:top_k]

    monkeypatch.setattr("src.documentos.huellas_documentales", huellas)
    monkeypatch.setattr("src.documentos.identificar_fragmentos", identificar)
    monkeypatch.setattr("src.retrieval.buscar", buscar)
    respuesta = cliente.post("/api/evaluacion/recuperacion", json={"empresa_id": 2, "configuracion": 3})
    assert respuesta.status_code == 200
    datos = respuesta.json()
    assert datos["empresa_id"] == 2
    assert datos["llamadas_gemini"] == 0
    assert "texto" not in respuesta.text
    ajeno = cliente.get("/api/evaluacion/resultados/" + datos["id"], params={"empresa_id": 1})
    assert ajeno.status_code == 404
    propio = cliente.get("/api/evaluacion/resultados", params={"empresa_id": 1})
    assert propio.json()["resultados"] == []
