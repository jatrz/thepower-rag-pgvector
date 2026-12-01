"use strict";

(function (raiz, fabrica) {
  const api = fabrica();
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  raiz.ContratosRAG = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function contratos() {
  const IDS_ADMITIDOS = new Set([1, 2, 3]);
  const TOP_K_ADMITIDOS = new Set([3, 4, 5]);
  const MAX_CARACTERES = 240;
  const SIN_INFORMACION = "No tengo esa información.";
  const ETAPAS = [
    "validacion_contrato",
    "embedding_pregunta",
    "recuperacion_postgresql",
    "preparacion_contexto",
    "generacion_gemini",
    "validacion_respuesta"
  ];

  function esObjeto(valor) {
    return valor !== null && typeof valor === "object" && !Array.isArray(valor);
  }

  function entero(valor) {
    return Number.isInteger(valor);
  }

  function texto(valor) {
    return typeof valor === "string";
  }

  function textoOpcional(valor) {
    return valor === null || texto(valor);
  }

  function enteroOpcional(valor) {
    return valor === null || entero(valor);
  }

  function numeroFinito(valor) {
    return typeof valor === "number" && Number.isFinite(valor);
  }

  function empresaAdmitida(empresaId) {
    return entero(empresaId) && IDS_ADMITIDOS.has(empresaId);
  }

  function topKAdmitido(topK) {
    return entero(topK) && TOP_K_ADMITIDOS.has(topK);
  }

  function preguntaValida(pregunta) {
    if (!texto(pregunta) || pregunta.includes("\u0000")) {
      return false;
    }
    const limpia = pregunta.trim();
    return limpia.length >= 1 && limpia.length <= MAX_CARACTERES;
  }

  function metadatosSeguros(dato) {
    return textoOpcional(dato.version)
      && textoOpcional(dato.categoria)
      && textoOpcional(dato.seccion)
      && textoOpcional(dato.formato)
      && enteroOpcional(dato.numero_paginas)
      && enteroOpcional(dato.pagina_inicio)
      && enteroOpcional(dato.pagina_fin);
  }

  function fragmentoPropio(fragmento, empresaId) {
    return esObjeto(fragmento)
      && fragmento.empresa_id === empresaId
      && texto(fragmento.documento_id)
      && texto(fragmento.titulo)
      && entero(fragmento.numero)
      && numeroFinito(fragmento.similitud)
      && texto(fragmento.texto)
      && metadatosSeguros(fragmento);
  }

  function fuentePropia(fuente, empresaId) {
    return esObjeto(fuente)
      && fuente.empresa_id === empresaId
      && texto(fuente.documento_id)
      && texto(fuente.titulo)
      && entero(fuente.numero)
      && metadatosSeguros(fuente);
  }

  function pipelineCoherente(pipeline) {
    if (!esObjeto(pipeline) || !Array.isArray(pipeline.etapas) || pipeline.etapas.length !== ETAPAS.length) {
      return false;
    }
    if (pipeline.duracion_etapas_s !== null && !numeroFinito(pipeline.duracion_etapas_s)) {
      return false;
    }
    if (!numeroFinito(pipeline.duracion_total_s)) {
      return false;
    }
    return pipeline.etapas.every(function (etapa, indice) {
      if (!esObjeto(etapa) || etapa.nombre !== ETAPAS[indice] || typeof etapa.ejecutada !== "boolean") {
        return false;
      }
      if (etapa.ejecutada) {
        return numeroFinito(etapa.duracion_s) && etapa.duracion_s >= 0;
      }
      return etapa.duracion_s === null;
    });
  }

  function consultaPropia(datos, empresaId) {
    if (!esObjeto(datos) || datos.empresa_id !== empresaId || !topKAdmitido(datos.top_k)) {
      return false;
    }
    if (!texto(datos.nombre_empresa) || !texto(datos.pregunta) || !texto(datos.respuesta)) {
      return false;
    }
    if (!Array.isArray(datos.documentos_recuperados) || !Array.isArray(datos.fragmentos) || !Array.isArray(datos.fuentes)) {
      return false;
    }
    if (!entero(datos.fragmentos_propios) || !entero(datos.fragmentos_ajenos) || !numeroFinito(datos.duracion_s)) {
      return false;
    }
    if (datos.fragmentos_ajenos !== 0 || datos.fragmentos_propios !== datos.fragmentos.length) {
      return false;
    }
    if (datos.respuesta === SIN_INFORMACION && datos.fuentes.length !== 0) {
      return false;
    }
    return datos.documentos_recuperados.every(texto)
      && datos.fragmentos.every(function (fragmento) { return fragmentoPropio(fragmento, empresaId); })
      && datos.fuentes.every(function (fuente) { return fuentePropia(fuente, empresaId); })
      && pipelineCoherente(datos.pipeline);
  }

  const SUGERENCIAS = {
    1: [
      "¿Cuántos días de vacaciones corresponden?",
      "¿Cómo se organizan los turnos y horarios?",
      "¿Qué formación ofrece la empresa?",
      "¿Qué permisos y licencias puedo solicitar?",
      "¿Cómo se comunica una incidencia?"
    ],
    2: [
      "¿Cuántos días de vacaciones corresponden?",
      "¿Cuál es el importe de la ayuda de guardería?",
      "¿Qué formación reciben los empleados?"
    ],
    3: [
      "¿Cuántos días de vacaciones corresponden?",
      "¿Cómo se calculan las dietas y el kilometraje?",
      "¿Cuál es la política de teletrabajo?"
    ]
  };

  function sugerenciasEmpresa(empresaId) {
    return SUGERENCIAS[empresaId] ? SUGERENCIAS[empresaId].slice() : [];
  }

  function recortar(numero, decimales) {
    return numero.toFixed(decimales).replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");
  }

  function formatearDuracion(valor) {
    if (valor === null) {
      return "no ejecutada";
    }
    if (typeof valor !== "number" || !Number.isFinite(valor) || valor < 0) {
      return "no disponible";
    }
    if (valor === 0) {
      return "0 s";
    }
    if (valor >= 1) {
      return recortar(valor, 3) + " s";
    }
    if (valor >= 0.001) {
      return recortar(valor * 1000, 2) + " ms";
    }
    return recortar(valor * 1000000, 1) + " µs";
  }

  function abreviarIdentificador(identificador) {
    if (!texto(identificador)) {
      return "";
    }
    if (identificador.length <= 18) {
      return identificador;
    }
    return identificador.slice(0, 8) + "…" + identificador.slice(-6);
  }

  function alternarExpansion(abierto) {
    return abierto !== true;
  }

  function esFuenteCitada(fragmento, fuentes) {
    return Array.isArray(fuentes) && fuentes.some(function (fuente) {
      return fuente.empresa_id === fragmento.empresa_id
        && fuente.documento_id === fragmento.documento_id
        && fuente.numero === fragmento.numero;
    });
  }

  return {
    IDS_ADMITIDOS: IDS_ADMITIDOS,
    TOP_K_ADMITIDOS: TOP_K_ADMITIDOS,
    MAX_CARACTERES: MAX_CARACTERES,
    SIN_INFORMACION: SIN_INFORMACION,
    ETAPAS: ETAPAS,
    esObjeto: esObjeto,
    empresaAdmitida: empresaAdmitida,
    topKAdmitido: topKAdmitido,
    preguntaValida: preguntaValida,
    consultaPropia: consultaPropia,
    pipelineCoherente: pipelineCoherente,
    SUGERENCIAS: SUGERENCIAS,
    sugerenciasEmpresa: sugerenciasEmpresa,
    formatearDuracion: formatearDuracion,
    abreviarIdentificador: abreviarIdentificador,
    alternarExpansion: alternarExpansion,
    esFuenteCitada: esFuenteCitada
  };
});
