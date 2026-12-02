"""Contratos de portal v3 sin Gemini, Tavily ni PostgreSQL."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from src.api import app
from src.portal_v3 import (
    _medir,
    aplicar_revision_semantica,
    ejecutar_comparativa,
    ejecutar_correccion_crag,
    escribir_evidencia,
    grafos_publicos,
    traza_basica,
    traza_crag,
    vista_comparativa,
)
from src.rag import SIN_INFORMACION


def test_grafo_compilado_conserva_la_decision_condicional() -> None:
    grafos = grafos_publicos()
    decisiones = {
        arista["decision"]
        for arista in grafos["crag"]["aristas"]
        if arista["condicional"]
    }
    assert {"directa", "correctiva", "error", "evaluar"} <= decisiones
    assert any(arista["origen"] == "__start__" and arista["destino"] == "recuperar" for arista in grafos["crag"]["aristas"])
    assert any(
        arista["origen"] == "recuperar" and arista["destino"] == "reranking" and arista["condicional"] is True
        for arista in grafos["crag"]["aristas"]
    )
    assert "reranking" in grafos["crag"]["mermaid"]
    assert "reranking" in grafos["crag"]["nodos"]
    assert grafos["crag"]["reranking_predeterminado"] is False
    assert "graph TD" in grafos["crag"]["mermaid"] or "flowchart" in grafos["crag"]["mermaid"]
    assert grafos["basico"]["evaluacion_relevancia"] == "no_aplicable"
    assert grafos["basico"]["busqueda_web"] == "no_aplicable"


def test_comparativa_pendiente_no_inventa_ceros(tmp_path: Path) -> None:
    vista = vista_comparativa(1, tmp_path)
    assert vista["estado"] == "pendiente"
    assert vista["ejecucion_real"] is False
    assert vista["tarjetas"] is None
    assert len(vista["casos"]) == 15
    assert vista["distribucion"] == {
        "interna": 6,
        "externa": 5,
        "ambigua": 4,
        "sin_categoria": 0,
    }
    assert all(caso["basico"]["respuesta_correcta"] == "pendiente" for caso in vista["casos"])
    assert all(caso["basico"]["tiempo_s"] is None for caso in vista["casos"])
    externa = next(caso for caso in vista["casos"] if caso["id"] == "eh-10")
    assert externa["referencias_oficiales"]
    assert all(ref["url"].startswith("https://") for ref in externa["referencias_oficiales"])


def test_traza_crag_no_conserva_reescritura_rechazada() -> None:
    resultado = SimpleNamespace(
        fragmentos=(),
        relevantes=(),
        irrelevantes=(),
        fuentes_externas=(),
        fuentes_internas=(),
        consulta_reescrita="consulta inventada que no debe salir",
        errores=("reescribir_consulta: ValidacionCragError",),
        ruta="correctiva",
        decision="correctiva",
        nodos=({"nombre": "recuperar", "orden": 1, "duracion_s": 0.01},),
        busqueda_externa="no_ejecutada",
        proveedor_busqueda=None,
        resultados_obtenidos=0,
        resultados_aceptados=0,
        llamadas_gemini=1,
        busquedas_externas=0,
        abstencion=True,
        duracion_total_s=0.2,
    )
    traza = traza_crag(resultado)
    assert traza["reescritura"]["estado"] == "rechazada"
    assert traza["reescritura"]["consulta"] is None
    assert traza["nodos"][0]["duracion_s"] == 0.01
    assert traza["busqueda"]["resultados"] == []


def test_traza_crag_conserva_puntuaciones_sin_inventarlas() -> None:
    resultado = SimpleNamespace(
        fragmentos=(
            {"documento_id": "doc", "numero": 1},
            {"documento_id": "doc", "numero": 2},
            {"documento_id": "doc", "numero": 3},
            {"documento_id": "doc", "numero": 4},
        ),
        relevantes=({"documento_id": "doc", "numero": 1},),
        irrelevantes=({"documento_id": "doc", "numero": 2},),
        fuentes_externas=(SimpleNamespace(titulo="Oficial", url="https://example.com/a"),),
        fuentes_internas=(),
        consulta_reescrita="consulta aceptada",
        errores=(),
        ruta="correctiva",
        decision="correctiva: un relevante",
        nodos=(
            {"nombre": "recuperar", "orden": 1, "duracion_s": 0.1},
            {"nombre": "buscar_web", "orden": 4, "duracion_s": 0.4},
        ),
        busqueda_externa="ejecutada",
        proveedor_busqueda="tavily",
        resultados_obtenidos=2,
        resultados_aceptados=1,
        llamadas_gemini=3,
        busquedas_externas=1,
        abstencion=False,
        duracion_total_s=1.6,
        informe_busqueda={
            "resultados": [
                {"titulo": "Oficial", "url": "https://example.com/a", "puntuacion": 0.8},
                {"titulo": "Otra", "url": "https://example.com/b"},
            ]
        },
    )
    traza = traza_crag(resultado)
    assert traza["busqueda"]["resultados"][0]["puntuacion"] == 0.8
    assert traza["busqueda"]["resultados"][0]["citada"] is True
    assert "puntuacion" not in traza["busqueda"]["resultados"][1]
    assert traza["citados_externos"] == ["https://example.com/a"]
    assert [item["relevante"] for item in traza["evaluaciones"]] == [True, False, None, None]
    assert traza["reescritura"]["consulta"] == "consulta aceptada"


def test_medir_adjunta_instrumentacion_sin_repetir_la_llamada() -> None:
    llamadas = {"n": 0}

    def sistema(empresa_id: int, pregunta: str) -> SimpleNamespace:
        llamadas["n"] += 1
        return SimpleNamespace(
            respuesta="150 euros",
            empresa_id=empresa_id,
            fragmentos=({
                "empresa_id": empresa_id,
                "documento_id": "ayuda",
                "numero": 1,
                "titulo": "Ayuda",
                "texto": pregunta,
                "similitud": 0.4,
            },),
            pipeline=SimpleNamespace(etapas=(
                SimpleNamespace(nombre="recuperacion_postgresql", ejecutada=True, duracion_s=0.1),
                SimpleNamespace(nombre="generacion_gemini", ejecutada=True, duracion_s=0.2),
            )),
            fuentes=(),
            duracion_s=0.3,
        )

    juicio = _medir(
        sistema,
        1,
        "ayuda",
        {"contrato_sistemas": {"rag_basico": "respuesta_fundamentada_corpus"}},
        "rag_basico",
    )
    assert llamadas["n"] == 1
    assert juicio["instrumentacion"]["traza"]["sistema"] == "basico"
    assert juicio["instrumentacion"]["traza"]["evaluacion_relevancia"] == "no_aplicable"
    assert juicio["instrumentacion"]["fragmentos"][0]["similitud"] == 0.4


def test_traza_basica_no_evalua_relevancia_en_cero() -> None:
    etapa = SimpleNamespace(nombre="generacion_gemini", ejecutada=True, duracion_s=0.2)
    pipeline = SimpleNamespace(etapas=(etapa,))
    traza = traza_basica(pipeline)
    assert traza["evaluacion_relevancia"] == "no_aplicable"
    assert traza["busqueda_web"] == "no_aplicable"
    assert traza["busquedas_externas"] is None
    assert traza["nodos"][0]["nombre"] == "generar"


def test_api_rechaza_comparativa_sin_confirmacion_y_motor_invalido(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.portal_v3.RUTA_COMPARATIVA", tmp_path)
    with TestClient(app, client=("127.0.0.1", 50000)) as cliente:
        comparativa = cliente.post(
            "/api/evaluacion/comparativa",
            json={"empresa_id": 1, "confirmar": False},
        )
        assert comparativa.status_code == 422
        motor = cliente.post(
            "/api/consulta",
            json={"empresa_id": 1, "pregunta": "Hola", "top_k": 3, "motor": True},
        )
        assert motor.status_code == 422
        fijo = cliente.post(
            "/api/consulta",
            json={"empresa_id": 1, "pregunta": "Hola", "top_k": 3, "motor": "crag"},
        )
        assert fijo.status_code == 422
        vista = cliente.get("/api/evaluacion/comparativa?empresa_id=1")
        assert vista.status_code == 200
        assert vista.json()["estado"] == "pendiente"
        assert SIN_INFORMACION


def _sistema(respuesta: str, llamadas: dict[str, int]):
    def sistema(empresa_id: int, pregunta: str) -> SimpleNamespace:
        llamadas["n"] += 1
        return SimpleNamespace(
            respuesta=respuesta,
            empresa_id=empresa_id,
            fragmentos=(),
            pipeline=SimpleNamespace(etapas=()),
            fuentes=(),
            duracion_s=0.1,
        )

    return sistema


def test_comparativa_reanuda_y_no_repite(tmp_path: Path) -> None:
    llamadas = {"n": 0}
    with pytest.raises(RuntimeError, match="repeticion_no_autorizada"):
        ejecutar_comparativa(1, _sistema(SIN_INFORMACION, llamadas), _sistema(SIN_INFORMACION, llamadas), tmp_path, repetir=True)
    assert llamadas["n"] == 0
    primera = ejecutar_comparativa(
        1,
        _sistema(SIN_INFORMACION, llamadas),
        _sistema(SIN_INFORMACION, llamadas),
        tmp_path,
    )
    assert primera["estado"] == "persistida"
    assert primera["progreso"]["completa"] is True
    hechas = llamadas["n"]
    assert hechas == 30
    segunda = ejecutar_comparativa(
        1,
        _sistema("nueva", llamadas),
        _sistema("nueva", llamadas),
        tmp_path,
    )
    assert llamadas["n"] == hechas
    assert segunda["casos"][0]["basico"]["respuesta"] == SIN_INFORMACION
    assert "fragmentos" not in segunda["casos"][0]["basico"] or "texto" not in str(segunda["casos"][0]["basico"].get("instrumentacion", {}))


def test_correccion_crag_reutiliza_basico_sin_sobrescribir(tmp_path: Path) -> None:
    basico = {"n": 0}
    crag = {"n": 0}
    original = ejecutar_comparativa(
        1,
        _sistema("respuesta original", basico),
        _sistema("crag original", crag),
        tmp_path,
    )
    ruta_original = tmp_path / f"{original['id']}.json"
    contenido = ruta_original.read_bytes()
    corregida = ejecutar_correccion_crag(1, _sistema("crag corregido", crag), tmp_path)
    assert ruta_original.read_bytes() == contenido
    assert corregida["id"] != original["id"]
    assert corregida["procedencia"]["referencia_id"] == original["id"]
    assert corregida["procedencia"]["basico"] == "reutilizado_sin_reejecucion"
    assert corregida["modo_ejecucion"] == "secuencial"
    assert basico["n"] == 15
    assert crag["n"] == 30
    assert corregida["casos"][0]["basico"]["respuesta"] == "respuesta original"
    assert corregida["casos"][0]["crag"]["respuesta"] == "crag corregido"
    assert vista_comparativa(1, tmp_path)["id"] == corregida["id"]
    assert vista_comparativa(1, tmp_path, original["id"])["casos"][0]["crag"]["respuesta"] == "crag original"
    otra = ejecutar_correccion_crag(1, _sistema("no debe ejecutarse", crag), tmp_path)
    assert otra["id"] == corregida["id"]
    assert crag["n"] == 30


def test_revision_no_altera_respuesta_ni_llama_servicios(tmp_path: Path) -> None:
    llamadas = {"n": 0}
    ejecutar_comparativa(
        1,
        _sistema(SIN_INFORMACION, llamadas),
        _sistema(SIN_INFORMACION, llamadas),
        tmp_path,
    )
    antes = llamadas["n"]
    vista = aplicar_revision_semantica(
        1,
        {
            "eh-01": {
                "basico": {
                    "respuesta_correcta": "si",
                    "citacion_valida": "no_aplicable",
                    "informacion_inventada": "no",
                    "observacion": "Abstención esperada.",
                }
            }
        },
        tmp_path,
    )
    assert llamadas["n"] == antes
    juicio = next(caso for caso in vista["casos"] if caso["id"] == "eh-01")["basico"]
    assert juicio["respuesta"] == SIN_INFORMACION
    assert juicio["respuesta_correcta"] == "no"
    assert juicio["revision"]["respuesta_correcta"] == "si"
    assert juicio["revision"]["estado"] == "revisada"
    evidencia = escribir_evidencia(1, tmp_path)
    assert evidencia["esquema"] == "evidencia_comparativa_s11"
    assert "fragmento" not in evidencia["casos"][0]["sistemas"]["basico"]
    assert (tmp_path / "evidencia_comparativa.json").is_file()
