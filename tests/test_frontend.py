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
    "js/catalogo.js",
    "js/pipeline.js",
    "js/evaluacion.js",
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
    assert "reranking" in _texto("js/chat.js")
    assert "/api/evaluacion/reranking" in _texto("js/evaluacion.js")
    assert "/api/documentos" in _texto("js/catalogo.js")
    assert "/api/estadisticas" in _texto("js/catalogo.js")
    assert "/api/recuperacion" in _texto("js/evaluacion.js")
    assert "/api/aislamiento" in app
    for seccion in ("seccion-chat", "seccion-conocimiento", "seccion-pipeline", "seccion-evaluacion"):
        assert seccion in html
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
    assert "flecha" in _texto("js/pipeline.js")
    assert "planGrafo" in _texto("js/pipeline.js")
    assert '"arista arista-" + trazado.familia' in _texto("js/pipeline.js")
    assert "arista-directa" in css
    assert "arista-correctiva" in css
    assert "arista-error" in css
    assert "aristas-grafo" not in _texto("js/pipeline.js")
    assert "Corrective RAG" in _texto("js/chat.js")
    assert 'estado.motor = estado.motor || "crag"' in _texto("js/chat.js")
    assert "Evidencias y trazabilidad" in _texto("js/chat.js")
    assert "Fuentes externas citadas" in _texto("js/chat.js")
    assert "Resultados recuperados no citados" in _texto("js/chat.js")
    assert "Fragmento irrelevante" in _texto("js/chat.js")
    assert "clasificarCitas" in _texto("js/chat.js")
    assert "Modo de valoración" in _texto("js/evaluacion.js")
    assert "Evaluación automática" in _texto("js/evaluacion.js")
    assert "Abstención justificada" in _texto("js/evaluacion.js")
    assert "valoracionVisible" in _texto("js/evaluacion.js")
    assert "Evaluación comparativa: RAG básico vs. Corrective RAG" in _texto("js/evaluacion.js")
    assert "Comparativa ya persistida" in _texto("js/evaluacion.js")
    assert "Reanudar comparativa" in _texto("js/evaluacion.js")
    assert "Revisión asistida" in _texto("js/evaluacion.js")
    assert "Terminación por error, distinta de una abstención normal." in _texto("js/evaluacion.js")
    assert "Citas:" in _texto("js/evaluacion.js")
    assert "Las ya persistidas no se repiten" in _texto("js/evaluacion.js")
    assert "Diagnóstico avanzado de recuperación" in _texto("js/evaluacion.js")
    assert "Tavily" in html
    assert ".flujo { grid-template-columns: repeat(3" not in css
    assert ".flujo {" in css and "display: flex" in css
    assert "display: none !important" in css
    assert "fragmento:not(.abierto) .fragmento-cuerpo" in css
    assert "aria-expanded" in _texto("js/fragmentos.js")
    assert "fragmento-linea" in _texto("js/fragmentos.js")
    assert "vista-previa" in _texto("js/fragmentos.js")
    assert "/api/recuperacion" in _texto("js/pipeline.js")
    for relativo in ARCHIVOS:
        contenido = _texto(relativo)
        assert "\r" not in contenido
        assert "innerHTML" not in contenido
        assert "localStorage" not in contenido or "enterprise-rag-theme" in contenido


def test_respuestas_obsoletas_y_comparacion_sin_metricas() -> None:
    contratos = _texto("js/contratos.js")
    evaluacion = _texto("js/evaluacion.js")
    assert "respuestaObsoleta" in contratos
    assert "fragmentosAdicionales" in contratos
    assert "Evaluación RAG" in evaluacion
    assert "No calculada" not in evaluacion
    assert "—" in evaluacion
    assert "Precision@K" in evaluacion
    assert "calcularPrecision" not in evaluacion
    assert "calcularRecall" not in evaluacion
    assert "nDCG" not in evaluacion or "juicios de relevancia" in evaluacion


def test_selector_separa_motores_y_abre_la_ejecucion_origen() -> None:
    pipeline = _texto("js/pipeline.js")
    css = _texto("styles.css")
    app = _texto("app.js")
    contratos = _texto("js/contratos.js")
    assert "grafos-pipeline" not in pipeline
    assert "grafos-pipeline" not in css
    assert "selector-motor-pipeline" in pipeline
    assert 'estado.motorPipeline = estado.motorPipeline || "crag"' in pipeline
    assert "/api/consulta" not in pipeline
    assert "No se ejecutan consultas nuevas" in pipeline
    assert "diagnosticoRecuperacionAbierto" in pipeline
    assert "Evaluación de relevancia: No aplicable" in pipeline
    assert "Terminación por error" in pipeline
    assert "Escala matemáticamente fija" in pipeline
    assert "Mermaid del grafo compilado" in pipeline
    assert "ejecucionesDelMotor" in pipeline
    assert app.count("vistas.pipeline.abrir(entrada)") == 2
    assert "Ver pipeline" in _texto("js/chat.js")
    assert "Ver pipeline" in _texto("js/evaluacion.js")
    assert "ejecucionDeEvaluacion" in contratos
    assert "traza.sistema !== sistema" in contratos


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
const base = [{ documento_id: "ayuda", numero: 1 }];
const ampliada = base.concat([{ documento_id: "ayuda", numero: 5 }]);
if (contratos.fragmentosAdicionales(base, ampliada).length !== 1) throw new Error("adicionales");
if (!contratos.respuestaObsoleta(1, 2, 1, 1)) throw new Error("epoca");
if (!contratos.respuestaObsoleta(1, 1, 2, 1)) throw new Error("empresa visible");
if (contratos.respuestaObsoleta(1, 1, 1, 1)) throw new Error("vigente");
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
const intervalo = contratos.intervaloNoInstrumentado({ duracion_etapas_s: 0.25, duracion_total_s: 1 });
if (intervalo !== 0.75) throw new Error("intervalo");
if (!contratos.esFuenteCitada(fragmento, [fragmento])) throw new Error("fuente");
if (contratos.etiquetaJuicio("pendiente") !== "Pendiente") throw new Error("juicio");
if (contratos.etiquetaJuicio("no_aplicable") !== "No aplicable") throw new Error("no aplicable");
if (contratos.etiquetaContrato("respuesta_fundamentada_corpus") !== "Respuesta fundamentada en el corpus") throw new Error("contrato");
const aristas = [
  { origen: "__start__", destino: "recuperar", condicional: false, decision: null },
  { origen: "recuperar", destino: "evaluar_documentos", condicional: false, decision: null },
  { origen: "evaluar_documentos", destino: "generar", condicional: true, decision: "directa" },
  { origen: "evaluar_documentos", destino: "reescribir_consulta", condicional: true, decision: "correctiva" },
  { origen: "evaluar_documentos", destino: "__end__", condicional: true, decision: "error" },
  { origen: "reescribir_consulta", destino: "buscar_web", condicional: false, decision: null },
  { origen: "buscar_web", destino: "generar", condicional: false, decision: null },
  { origen: "generar", destino: "__end__", condicional: false, decision: null }
];
const plan = contratos.planGrafo({ nodos: ["recuperar", "evaluar_documentos", "reescribir_consulta", "buscar_web", "generar"], aristas: aristas }, "horizontal");
if (plan.conexiones.length !== aristas.length) throw new Error("aristas");
const pares = plan.conexiones.map((item) => item.origen + ">" + item.destino + ":" + item.familia);
["evaluar_documentos>generar:directa", "evaluar_documentos>reescribir_consulta:correctiva", "evaluar_documentos>__end__:error", "reescribir_consulta>buscar_web:correctiva", "buscar_web>generar:correctiva", "__start__>recuperar:tronco"].forEach((esperado) => {
  if (!pares.includes(esperado)) throw new Error(esperado);
});
const vertical = contratos.planGrafo({ nodos: plan.nodos.map((nodo) => nodo.id), aristas: aristas }, "vertical");
if (vertical.orientacion !== "vertical" || vertical.conexiones.length !== aristas.length) throw new Error("vertical");
const lista = [
  { id: 1, motor: "crag", pregunta: "crag" },
  { id: 2, motor: "basico", pregunta: "basico" },
  { id: "eval:eh-1:crag", motor: "crag", pregunta: "persistida" }
];
if (contratos.ejecucionesDelMotor(lista, "basico").map((item) => item.id).join() !== "2") throw new Error("separacion basico");
if (contratos.ejecucionesDelMotor(lista, "crag").length !== 2) throw new Error("separacion crag");
const desdeEvaluacion = contratos.ejecucionDeEvaluacion({
  id: "eh-1", pregunta: "precio", empresa_id: 1,
  crag: {
    respuesta: "150 euros", tiempo_s: 1.2, fuentes: [],
    instrumentacion: { traza: { sistema: "crag", decision: "directa: relevante", nodos: [{ nombre: "recuperar", duracion_s: 0.1 }] }, fragmentos: [] }
  }
}, "crag");
if (!desdeEvaluacion || desdeEvaluacion.motor !== "crag" || desdeEvaluacion.id !== "eval:eh-1:crag") throw new Error("apertura evaluacion");
const mezclada = contratos.ejecucionDeEvaluacion({
  id: "eh-2",
  basico: { instrumentacion: { traza: { sistema: "crag", nodos: [{ nombre: "buscar_web", duracion_s: 1 }] } } }
}, "basico");
if (!mezclada || mezclada.traza !== null || mezclada.motor !== "basico") throw new Error("mezcla de trazas");
if (contratos.sumaDuracionesDisponibles([{ duracion_s: 0.1 }, { duracion_s: null }, {}]) !== 0.1) throw new Error("suma parcial");
if (contratos.sumaDuracionesDisponibles([]) !== null) throw new Error("suma inventada");
const ejecutados = { evaluar_documentos: true, generar: true, __end__: true };
if (!contratos.aristaEnRuta({ origen: "evaluar_documentos", destino: "generar", familia: "directa" }, ejecutados, "directa")) throw new Error("ruta directa");
if (contratos.aristaEnRuta({ origen: "evaluar_documentos", destino: "reescribir_consulta", familia: "correctiva" }, ejecutados, "directa")) throw new Error("ruta ajena");
const basico = contratos.planGrafo({ nodos: ["recuperar", "generar"], aristas: [{ origen: "recuperar", destino: "generar", condicional: false, decision: null }] }, "horizontal");
if (!basico.compacto || basico.nodos.length !== 2) throw new Error("grafo basico");
const palau = contratos.clasificarCitas({
  fuentes: [],
  traza: {
    citados_externos: ["https://www.palaumusica.cat/en/contacte"],
    busqueda: { resultados: [
      { titulo: "A", url: "https://www.palaumusica.cat/en/discover-the-palau_1633301", citada: true },
      { titulo: "B", url: "https://www.palaumusica.cat/en/contacte", citada: true },
      { titulo: "C", url: "https://es.wikipedia.org/wiki/Palau", citada: false },
      { titulo: "A duplicada", url: "https://www.palaumusica.cat/en/discover-the-palau_1633301", citada: true }
    ] }
  }
});
if (palau.totalCitadas !== 2 || palau.externasNoCitadas.length !== 1) throw new Error("citas palau");
const juicio = {
  respuesta_correcta: "pendiente", citacion_valida: "pendiente", informacion_inventada: "pendiente",
  abstencion: true,
  revision: { estado: "revisada", respuesta_correcta: "no", citacion_valida: "no", informacion_inventada: "pendiente" },
  instrumentacion: { traza: { ruta: "correctiva", errores: [] } }
};
if (contratos.valoracionVisible(juicio, "informacion_inventada", "asistida") !== "pendiente") throw new Error("pendiente conservado");
if (contratos.valoracionVisible(juicio, "respuesta_correcta", "automatica") !== "pendiente") throw new Error("automatica original");
if (contratos.valoracionVisible(juicio, "respuesta_correcta", "asistida") !== "no") throw new Error("asistida");
const errorTecnico = { abstencion: true, instrumentacion: { traza: { ruta: "error", errores: ["reescribir_consulta: ValidacionCragError"] } } };
if (contratos.cierreDeJuicio(errorTecnico) !== "error") throw new Error("error tecnico");
if (contratos.cierreDeJuicio({ abstencion: true, instrumentacion: { traza: { ruta: "correctiva", errores: [] } } }) !== "abstencion") throw new Error("abstencion justificada");
const conReranking = contratos.planGrafo({
  nodos: ["recuperar", "reranking", "evaluar_documentos", "generar"],
  aristas: [
    { origen: "recuperar", destino: "reranking", condicional: true, decision: "reranking" },
    { origen: "recuperar", destino: "evaluar_documentos", condicional: true, decision: "evaluar" },
    { origen: "reranking", destino: "evaluar_documentos", condicional: false, decision: null }
  ]
}, "horizontal");
if (!conReranking.nodos.some((nodo) => nodo.id === "reranking")) throw new Error("nodo reranking");
if (conReranking.ancho < plan.ancho) throw new Error("ancho reranking");
const ejecutado = { recuperar: true, reranking: true, evaluar_documentos: true };
if (contratos.aristaEnRuta({ origen: "recuperar", destino: "evaluar_documentos", familia: "tronco" }, ejecutado, "directa")) throw new Error("atajo resaltado");
if (!contratos.aristaEnRuta({ origen: "recuperar", destino: "reranking", familia: "tronco" }, ejecutado, "directa")) throw new Error("ruta reranking");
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
