"""Comprueba el frontend estático sin navegador, PostgreSQL ni Gemini."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
FRONTEND = RAIZ / "frontend"
ARCHIVOS = (
    "index.html",
    "styles.css",
    "app.js",
    "js/contratos.js",
    "js/nucleo.js",
    "js/chat.js",
    "js/fragmentos.js",
)


def _texto(relativo: str) -> str:
    return (FRONTEND / relativo).read_text(encoding="utf-8")


def test_estructura_estatica_y_contratos_visibles() -> None:
    html = _texto("index.html")
    css = _texto("styles.css")
    app = _texto("app.js")
    assert "Enterprise RAG" in html
    assert ".cabecera" in css
    assert "/api/consulta" in app
    assert "/api/consulta" in _texto("js/chat.js")
    assert "/api/documentos" not in app
    assert "/api/estadisticas" not in app
    assert "/api/recuperacion" not in app
    assert "/api/evaluacion" not in app
    assert "/api/aislamiento" in app
    assert "seccion-chat" in html
    for seccion in ("seccion-conocimiento", "seccion-pipeline", "seccion-evaluacion"):
        assert seccion not in html
    for retirada in ("Base de conocimiento", "RAG Pipeline", "Evaluación", "Golden Set"):
        assert retirada not in html
        assert retirada not in app
    assert "No tengo esa información." in _texto("js/contratos.js")
    assert "enterprise-rag-theme" in _texto("js/nucleo.js")
    assert "9</p>" not in html
    assert "36</p>" not in html
    assert "S10" not in html
    assert "<footer" in html
    assert "shell" not in html
    assert "Top-K" in _texto("js/chat.js")
    assert "El conocimiento de tu empresa, a una pregunta de distancia." in _texto("js/chat.js")
    assert "panel-lateral" not in _texto("js/chat.js")
    assert "chat-columnas" in _texto("js/chat.js")
    assert "selector-empresa" not in _texto("js/chat.js")
    assert "RETARDO_CIERRE_MS = 300" in _texto("js/fragmentos.js")
    assert "catalogo.js" not in html
    assert "pipeline.js" not in html
    assert "evaluacion.js" not in html
    assert ".flujo" not in css
    assert ".golden" not in css
    assert "display: none !important" in css
    assert "fragmento:not(.abierto) .fragmento-cuerpo" in css
    assert "aria-expanded" in _texto("js/fragmentos.js")
    assert "fragmento-linea" in _texto("js/fragmentos.js")
    assert "vista-previa" in _texto("js/fragmentos.js")
    assert "Ver pipeline" not in _texto("js/chat.js")
    assert "S10" not in html and "S11" not in html
    for relativo in ARCHIVOS:
        contenido = _texto(relativo)
        assert "\r" not in contenido
        assert "innerHTML" not in contenido
        assert "localStorage" not in contenido or "enterprise-rag-theme" in contenido


def test_chatbot_conserva_contratos_de_consulta() -> None:
    contratos = _texto("js/contratos.js")
    chat = _texto("js/chat.js")
    assert "consultaPropia" in contratos
    assert "No tengo esa información." in contratos
    assert "sugerenciasEmpresa" in chat
    assert "topKAdmitido" in contratos
    assert "catalogoPropio" not in contratos
    assert "recuperacionPropia" not in contratos
    assert "Precision@K" not in contratos
    assert "Golden" not in contratos


def test_sintaxis_javascript_y_validadores() -> None:
    nodo = shutil.which("node")
    if nodo is None:
        pytest.skip("Node no está disponible en este entorno; la sintaxis no se ejecutó.")
    for relativo in ARCHIVOS:
        if relativo.endswith(".js"):
            subprocess.run([nodo, "--check", str(FRONTEND / relativo)], check=True)
    script = r"""
const contratos = require("./frontend/js/contratos.js");
const etapas = contratos.ETAPAS.map((nombre) => ({ nombre, ejecutada: true, duracion_s: 0.1 }));
const pipeline = { etapas, duracion_etapas_s: 0.6, duracion_total_s: 0.7 };
const fragmento = {
  empresa_id: 1, documento_id: "ayuda", titulo: "Ayuda", numero: 5, similitud: 0.5,
  texto: "150 euros", version: "1", categoria: "rrhh", seccion: "Guardería",
  formato: "pdf", numero_paginas: 2, pagina_inicio: 1, pagina_fin: 1
};
const consulta = {
  empresa_id: 1, nombre_empresa: "Alba", pregunta: "ayuda", respuesta: "150 euros",
  documentos_recuperados: ["Ayuda"], fragmentos_propios: 1, fragmentos_ajenos: 0,
  fragmentos: [fragmento], fuentes: [{ ...fragmento }], duracion_s: 1, top_k: 5, pipeline
};
if (!contratos.consultaPropia(consulta, 1)) throw new Error("consulta propia");
if (contratos.consultaPropia({ ...consulta, empresa_id: 2 }, 1)) throw new Error("empresa ajena");
if (contratos.consultaPropia({ ...consulta, respuesta: contratos.SIN_INFORMACION }, 1)) throw new Error("cita indebida");
if (!contratos.topKAdmitido(3) || contratos.topKAdmitido(2) || contratos.topKAdmitido(true)) throw new Error("topk");
if (contratos.formatearDuracion(0.0004).includes("0.000")) throw new Error("duracion nula falsa");
if (!contratos.formatearDuracion(0.0004).includes("µs")) throw new Error("microsegundos");
if (contratos.formatearDuracion(null) !== "no ejecutada") throw new Error("nulo");
const largo = "chunk-" + "a".repeat(40);
const corto = contratos.abreviarIdentificador(largo);
if (corto.length >= largo.length || !corto.includes("…")) throw new Error("chunk");
if (contratos.sugerenciasEmpresa(1).some((texto) => texto.toLowerCase().includes("guardería"))) throw new Error("sugerencia ajena");
if (!contratos.sugerenciasEmpresa(2).some((texto) => texto.includes("guardería"))) throw new Error("sugerencia propia");
if (!contratos.alternarExpansion(false)) throw new Error("expansion");
if (!contratos.esFuenteCitada(fragmento, [fragmento])) throw new Error("fuente");
console.log("ok");
"""
    resultado = subprocess.run(
        [nodo, "-e", script],
        cwd=RAIZ,
        check=True,
        capture_output=True,
        text=True,
    )
    assert "ok" in resultado.stdout
