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
  const ETIQUETAS_ETAPA = {
    validacion_contrato: "Validación del contrato vectorial",
    embedding_pregunta: "Embedding de la pregunta",
    recuperacion_postgresql: "Recuperación en PostgreSQL",
    preparacion_contexto: "Preparación del contexto",
    generacion_gemini: "Generación con Gemini",
    validacion_respuesta: "Validación de respuesta y citas"
  };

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

  function recuperacionPropia(datos, empresaId, topK) {
    if (!esObjeto(datos) || datos.empresa_id !== empresaId || datos.top_k !== topK) {
      return false;
    }
    if (!texto(datos.nombre_empresa) || !texto(datos.pregunta) || !numeroFinito(datos.duracion_s)) {
      return false;
    }
    if (!Array.isArray(datos.fragmentos) || datos.fragmentos.length > topK) {
      return false;
    }
    const posiciones = datos.fragmentos.every(function (fragmento, indice) {
      return fragmentoPropio(fragmento, empresaId) && fragmento.posicion === indice + 1;
    });
    return posiciones && pipelineCoherente(datos.pipeline);
  }

  function documentoListadoPropio(documento, empresaId) {
    return esObjeto(documento)
      && documento.empresa_id === empresaId
      && texto(documento.documento_id)
      && texto(documento.titulo)
      && texto(documento.version)
      && texto(documento.categoria)
      && texto(documento.formato)
      && texto(documento.origen)
      && enteroOpcional(documento.numero_paginas)
      && entero(documento.fragmentos);
  }

  function catalogoPropio(datos, empresaId) {
    return esObjeto(datos)
      && datos.empresa_id === empresaId
      && texto(datos.nombre_empresa)
      && Array.isArray(datos.documentos)
      && datos.documentos.every(function (documento) { return documentoListadoPropio(documento, empresaId); });
  }

  function fragmentoDetallePropio(fragmento, empresaId) {
    return esObjeto(fragmento)
      && fragmento.empresa_id === empresaId
      && texto(fragmento.chunk_id)
      && entero(fragmento.numero)
      && textoOpcional(fragmento.seccion)
      && enteroOpcional(fragmento.pagina_inicio)
      && enteroOpcional(fragmento.pagina_fin)
      && texto(fragmento.texto)
      && texto(fragmento.texto_embedding)
      && entero(fragmento.tokens_texto)
      && entero(fragmento.tokens_embedding)
      && entero(fragmento.tokens_solapamiento);
  }

  function detallePropio(datos, empresaId, documentoId) {
    return esObjeto(datos)
      && datos.empresa_id === empresaId
      && datos.documento_id === documentoId
      && texto(datos.nombre_empresa)
      && texto(datos.titulo)
      && texto(datos.version)
      && texto(datos.categoria)
      && texto(datos.formato)
      && texto(datos.origen)
      && enteroOpcional(datos.numero_paginas)
      && Array.isArray(datos.fragmentos)
      && datos.fragmentos.every(function (fragmento) { return fragmentoDetallePropio(fragmento, empresaId); });
  }

  function rangoValido(rango) {
    return esObjeto(rango)
      && enteroOpcional(rango.minimo)
      && enteroOpcional(rango.maximo)
      && (rango.media === null || numeroFinito(rango.media));
  }

  function distribucionValida(fila) {
    return esObjeto(fila) && texto(fila.clave) && entero(fila.documentos);
  }

  function estadisticasPropias(datos, empresaId) {
    return esObjeto(datos)
      && datos.empresa_id === empresaId
      && entero(datos.documentos)
      && entero(datos.fragmentos)
      && entero(datos.dimensiones_embedding)
      && Array.isArray(datos.por_formato)
      && Array.isArray(datos.por_categoria)
      && datos.por_formato.every(distribucionValida)
      && datos.por_categoria.every(distribucionValida)
      && rangoValido(datos.tokens_texto)
      && rangoValido(datos.tokens_embedding)
      && rangoValido(datos.tokens_solapamiento)
      && esObjeto(datos.contrato_vectorial)
      && texto(datos.contrato_vectorial.modelo)
      && texto(datos.contrato_vectorial.revision)
      && entero(datos.contrato_vectorial.longitud_maxima)
      && texto(datos.contrato_vectorial.tipo_datos)
      && texto(datos.contrato_vectorial.normalizacion);
  }

  function claveFragmento(fragmento) {
    return fragmento.documento_id + "\u0000" + String(fragmento.numero);
  }

  function fragmentosAdicionales(base, ampliada) {
    const conocidos = new Set(base.map(claveFragmento));
    return ampliada.filter(function (fragmento) {
      return !conocidos.has(claveFragmento(fragmento));
    });
  }

  function similitudCitada(fuente, fragmentos) {
    const encontrado = fragmentos.find(function (fragmento) {
      return fragmento.empresa_id === fuente.empresa_id
        && fragmento.documento_id === fuente.documento_id
        && fragmento.numero === fuente.numero;
    });
    return encontrado ? encontrado.similitud : null;
  }

  function respuestaObsoleta(marca, epocaActual, empresaRespuesta, empresaVisible) {
    return marca !== epocaActual || empresaRespuesta !== empresaVisible;
  }

  function etapasPendientes() {
    return ETAPAS.map(function (nombre) {
      return { nombre: nombre, ejecutada: false, duracion_s: null, pendiente: true };
    });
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

  function fragmentosComunes(primero, segundo) {
    const conocidos = new Set(segundo.map(claveFragmento));
    return primero.filter(function (fragmento) {
      return conocidos.has(claveFragmento(fragmento));
    });
  }

  function fragmentosExclusivos(origen, otro) {
    return fragmentosAdicionales(otro, origen);
  }

  function intervaloNoInstrumentado(pipeline) {
    if (!esObjeto(pipeline) || pipeline.duracion_etapas_s === null || !numeroFinito(pipeline.duracion_total_s)) {
      return null;
    }
    return Math.max(0, pipeline.duracion_total_s - pipeline.duracion_etapas_s);
  }

  function porcentajeDelTotal(parte, total) {
    if (!numeroFinito(parte) || !numeroFinito(total) || total <= 0) {
      return null;
    }
    return (parte / total) * 100;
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
    ETIQUETAS_ETAPA: ETIQUETAS_ETAPA,
    esObjeto: esObjeto,
    empresaAdmitida: empresaAdmitida,
    topKAdmitido: topKAdmitido,
    preguntaValida: preguntaValida,
    consultaPropia: consultaPropia,
    recuperacionPropia: recuperacionPropia,
    catalogoPropio: catalogoPropio,
    detallePropio: detallePropio,
    estadisticasPropias: estadisticasPropias,
    pipelineCoherente: pipelineCoherente,
    fragmentosAdicionales: fragmentosAdicionales,
    similitudCitada: similitudCitada,
    respuestaObsoleta: respuestaObsoleta,
    etapasPendientes: etapasPendientes,
    SUGERENCIAS: SUGERENCIAS,
    sugerenciasEmpresa: sugerenciasEmpresa,
    formatearDuracion: formatearDuracion,
    abreviarIdentificador: abreviarIdentificador,
    alternarExpansion: alternarExpansion,
    fragmentosComunes: fragmentosComunes,
    fragmentosExclusivos: fragmentosExclusivos,
    intervaloNoInstrumentado: intervaloNoInstrumentado,
    porcentajeDelTotal: porcentajeDelTotal,
    esFuenteCitada: esFuenteCitada
  };
});
