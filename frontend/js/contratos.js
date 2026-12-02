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
      "¿Cuál es el horario de acceso del recinto simulado Marina EventHub y qué longitud máxima tienen los palos de selfie prohibidos?",
      "¿Cuál es el precio de la entrada general de Electro Beach Festival, qué edad mínima exige y hasta qué hora se permite la reentrada?",
      "¿Cuál es la dirección postal oficial del Palau de la Música Catalana publicada por el recinto?",
      "¿Cuál es la dirección oficial del Museo Nacional Centro de Arte Reina Sofía?",
      "¿Cuánto cuesta?",
      "¿Qué plan de pensiones ofrece EventHub?"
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

  function sugerenciasClasificadas(empresaId) {
    const categorias = {
      1: ["Interna", "Interna", "Externa", "Externa", "Ambigua", "Ambigua"]
    };
    return sugerenciasEmpresa(empresaId).map(function (textoSugerido, indice) {
      const lista = categorias[empresaId] || [];
      return { texto: textoSugerido, categoria: lista[indice] || "" };
    });
  }

  function etiquetaContrato(valor) {
    const mapa = {
      abstencion: "Abstención",
      respuesta_fundamentada_corpus: "Respuesta fundamentada en el corpus",
      respuesta_fundamentada_fuentes_externas: "Respuesta fundamentada en fuentes externas"
    };
    return Object.prototype.hasOwnProperty.call(mapa, valor) ? mapa[valor] : "Criterio no clasificado";
  }

  function etiquetaJuicio(valor) {
    if (valor === "si" || valor === true) {
      return "Sí";
    }
    if (valor === "no" || valor === false) {
      return "No";
    }
    if (valor === "no_aplicable") {
      return "No aplicable";
    }
    return "Pendiente";
  }

  function etiquetaNodoGrafo(nombre) {
    if (nombre === "__start__") {
      return "START";
    }
    if (nombre === "__end__") {
      return "END";
    }
    return nombre;
  }

  function lineasNodoGrafo(nombre) {
    if (nombre === "__start__") {
      return ["START"];
    }
    if (nombre === "__end__") {
      return ["END"];
    }
    const partes = String(nombre).split("_").filter(Boolean);
    if (partes.length < 2) {
      return [String(nombre)];
    }
    return [partes[0], partes.slice(1).join(" ")];
  }

  function motorDeEjecucion(item) {
    if (!esObjeto(item)) {
      return null;
    }
    if (item.motor === "basico" || item.motor === "crag") {
      return item.motor;
    }
    if (esObjeto(item.traza) && (item.traza.sistema === "basico" || item.traza.sistema === "crag")) {
      return item.traza.sistema;
    }
    return null;
  }

  function ejecucionesDelMotor(lista, motor) {
    return (Array.isArray(lista) ? lista : []).filter(function (item) {
      return motorDeEjecucion(item) === motor;
    });
  }

  function sumaDuracionesDisponibles(nodos) {
    if (!Array.isArray(nodos)) {
      return null;
    }
    const valores = nodos.map(function (nodo) {
      return esObjeto(nodo) ? nodo.duracion_s : null;
    }).filter(function (valor) {
      return typeof valor === "number" && Number.isFinite(valor) && valor >= 0;
    });
    if (!valores.length) {
      return null;
    }
    return valores.reduce(function (total, valor) { return total + valor; }, 0);
  }

  function etiquetaRelevancia(valor) {
    if (valor === true) {
      return "relevante";
    }
    if (valor === false) {
      return "irrelevante";
    }
    return "sin clasificación";
  }

  function ejecucionDeEvaluacion(caso, sistema) {
    if (!esObjeto(caso) || (sistema !== "basico" && sistema !== "crag")) {
      return null;
    }
    const juicio = esObjeto(caso[sistema]) ? caso[sistema] : {};
    const instrumentacion = esObjeto(juicio.instrumentacion) ? juicio.instrumentacion : {};
    let traza = esObjeto(instrumentacion.traza) ? instrumentacion.traza : null;
    if (traza && traza.sistema && traza.sistema !== sistema) {
      traza = null;
    }
    return {
      id: "eval:" + String(caso.id) + ":" + sistema,
      motor: sistema,
      tipo: "evaluacion",
      pregunta: typeof caso.pregunta === "string" ? caso.pregunta : "",
      texto: typeof juicio.respuesta === "string" ? juicio.respuesta : "",
      duracion: typeof juicio.tiempo_s === "number" ? juicio.tiempo_s : null,
      traza: traza,
      fragmentos: Array.isArray(instrumentacion.fragmentos) ? instrumentacion.fragmentos.filter(esObjeto) : [],
      fuentes: Array.isArray(juicio.fuentes) ? juicio.fuentes.filter(function (fuente) {
        return esObjeto(fuente) && texto(fuente.documento_id);
      }) : [],
      pipeline: {
        etapas: [],
        duracion_etapas_s: sumaDuracionesDisponibles(traza && traza.nodos),
        duracion_total_s: typeof juicio.tiempo_s === "number" ? juicio.tiempo_s : null
      },
      casoId: caso.id,
      empresaId: caso.empresa_id
    };
  }

  function aristaEnRuta(conexion, ejecutados, activa) {
    if (!esObjeto(conexion) || !esObjeto(ejecutados)) {
      return false;
    }
    const origenOk = ejecutados[conexion.origen] === true;
    const destinoOk = ejecutados[conexion.destino] === true;
    if (conexion.origen === "recuperar" && conexion.destino === "evaluar_documentos" && ejecutados.reranking === true) {
      return false;
    }
    if (conexion.familia === "error") {
      return activa === "error" && origenOk;
    }
    if (conexion.familia === "directa") {
      return activa === "directa" && origenOk && destinoOk;
    }
    if (conexion.familia === "correctiva") {
      return activa === "correctiva" && origenOk && destinoOk;
    }
    if (conexion.origen === "generar" && conexion.destino === "__end__") {
      return activa !== "error" && origenOk && destinoOk;
    }
    return origenOk && destinoOk;
  }

  function planGrafo(grafo, orientacion) {
    const aristas = Array.isArray(grafo && grafo.aristas) ? grafo.aristas.map(function (arista) {
      return {
        origen: arista.origen,
        destino: arista.destino,
        condicional: arista.condicional === true,
        decision: arista.decision || null
      };
    }) : [];
    const nombres = [];
    function anadir(nombre) {
      if (typeof nombre === "string" && nombre && nombres.indexOf(nombre) === -1) {
        nombres.push(nombre);
      }
    }
    ((grafo && grafo.nodos) || []).forEach(anadir);
    aristas.forEach(function (arista) {
      anadir(arista.origen);
      anadir(arista.destino);
    });
    const soloCorrectiva = {};
    aristas.forEach(function (arista) {
      if (arista.decision === "correctiva") {
        soloCorrectiva[arista.destino] = true;
      }
    });
    let ampliar = true;
    while (ampliar) {
      ampliar = false;
      aristas.forEach(function (arista) {
        if (soloCorrectiva[arista.origen] && arista.destino !== "generar" && arista.destino !== "__end__" && !soloCorrectiva[arista.destino]) {
          soloCorrectiva[arista.destino] = true;
          ampliar = true;
        }
      });
    }
    const conexiones = aristas.map(function (arista) {
      let familia = "tronco";
      if (arista.decision === "directa") {
        familia = "directa";
      } else if (arista.decision === "error") {
        familia = "error";
      } else if (arista.decision === "correctiva" || soloCorrectiva[arista.origen]) {
        familia = "correctiva";
      }
      return {
        origen: arista.origen,
        destino: arista.destino,
        decision: arista.decision,
        familia: familia
      };
    });
    const horizontal = orientacion !== "vertical";
    const condicional = aristas.some(function (arista) { return arista.condicional; });
    const conReranking = nombres.indexOf("reranking") !== -1;
    const anchoCaja = condicional ? 196 : 168;
    const altoCaja = condicional ? 78 : 68;
    const fijas = conReranking && horizontal ? {
      __start__: { x: 120, y: 128 },
      recuperar: { x: 360, y: 128 },
      reranking: { x: 600, y: 128 },
      evaluar_documentos: { x: 860, y: 128 },
      generar: { x: 1340, y: 128 },
      __end__: { x: 1580, y: 128 },
      reescribir_consulta: { x: 1040, y: 348 },
      buscar_web: { x: 1300, y: 348 }
    } : conReranking ? {
      __start__: { x: 188, y: 58 },
      recuperar: { x: 188, y: 176 },
      reranking: { x: 188, y: 294 },
      evaluar_documentos: { x: 188, y: 412 },
      generar: { x: 188, y: 648 },
      __end__: { x: 188, y: 766 },
      reescribir_consulta: { x: 470, y: 510 },
      buscar_web: { x: 470, y: 628 }
    } : horizontal ? {
      __start__: { x: 128, y: 118 },
      recuperar: { x: 392, y: 118 },
      evaluar_documentos: { x: 676, y: 118 },
      generar: { x: 1188, y: 118 },
      __end__: { x: 1452, y: 118 },
      reescribir_consulta: { x: 860, y: 318 },
      buscar_web: { x: 1124, y: 318 }
    } : {
      __start__: { x: 188, y: 58 },
      recuperar: { x: 188, y: 176 },
      evaluar_documentos: { x: 188, y: 294 },
      generar: { x: 188, y: 530 },
      __end__: { x: 188, y: 648 },
      reescribir_consulta: { x: 470, y: 392 },
      buscar_web: { x: 470, y: 510 }
    };
    const posiciones = {};
    let extra = 0;
    nombres.forEach(function (nombre, indice) {
      if (!condicional) {
        posiciones[nombre] = horizontal
          ? { x: 168 + indice * 248, y: 78 }
          : { x: 180, y: 64 + indice * 132 };
        return;
      }
      if (fijas[nombre]) {
        posiciones[nombre] = fijas[nombre];
        return;
      }
      posiciones[nombre] = horizontal
        ? { x: 160 + extra * 240, y: 470 }
        : { x: 188, y: 780 + extra * 120 };
      extra += 1;
    });
    const nodos = nombres.map(function (nombre) {
      return {
        id: nombre,
        etiqueta: etiquetaNodoGrafo(nombre),
        lineas: lineasNodoGrafo(nombre),
        x: posiciones[nombre].x,
        y: posiciones[nombre].y,
        ancho: anchoCaja,
        alto: altoCaja
      };
    });
    const ancho = !condicional
      ? (horizontal ? 168 + Math.max(nombres.length - 1, 0) * 248 + 168 : 360)
      : (horizontal ? (conReranking ? 1760 : 1580) : 680);
    const alto = !condicional
      ? (horizontal ? 156 : 64 + Math.max(nombres.length - 1, 0) * 132 + 96)
      : (horizontal ? (conReranking ? 500 : 420) : (conReranking ? 860 : 740));
    return {
      nodos: nodos,
      conexiones: conexiones,
      ancho: ancho,
      alto: alto,
      orientacion: horizontal ? "horizontal" : "vertical",
      compacto: !condicional,
      caja: { ancho: anchoCaja, alto: altoCaja }
    };
  }

  function cajaNodo(nodo) {
    return {
      izquierda: nodo.x - nodo.ancho / 2,
      derecha: nodo.x + nodo.ancho / 2,
      arriba: nodo.y - nodo.alto / 2,
      abajo: nodo.y + nodo.alto / 2
    };
  }

  function puertoNodo(nodo, lado, desplazamiento) {
    const caja = cajaNodo(nodo);
    const delta = desplazamiento || 0;
    if (lado === "este") {
      return { x: caja.derecha, y: nodo.y + delta };
    }
    if (lado === "oeste") {
      return { x: caja.izquierda, y: nodo.y + delta };
    }
    if (lado === "norte") {
      return { x: nodo.x + delta, y: caja.arriba };
    }
    return { x: nodo.x + delta, y: caja.abajo };
  }

  function trazadoGrafo(plan) {
    const indice = {};
    (plan.nodos || []).forEach(function (nodo) { indice[nodo.id] = nodo; });
    const techo = (plan.nodos || []).reduce(function (menor, nodo) {
      return Math.min(menor, cajaNodo(nodo).arriba);
    }, 80) - 42;
    return (plan.conexiones || []).map(function (conexion) {
      const origen = indice[conexion.origen];
      const destino = indice[conexion.destino];
      if (!origen || !destino) {
        return null;
      }
      let puntos = [];
      let etiqueta = { x: (origen.x + destino.x) / 2, y: (origen.y + destino.y) / 2 - 16 };
      if (conexion.familia === "error" && plan.orientacion === "horizontal") {
        const salida = puertoNodo(origen, "norte");
        const llegada = puertoNodo(destino, "norte");
        puntos = [salida, { x: salida.x, y: techo }, { x: llegada.x, y: techo }, llegada];
        etiqueta = { x: (salida.x + llegada.x) / 2, y: techo - 10 };
      } else if (conexion.familia === "error") {
        const salida = puertoNodo(origen, "oeste");
        const llegada = puertoNodo(destino, "oeste");
        const canal = Math.min(cajaNodo(origen).izquierda, cajaNodo(destino).izquierda) - 42;
        puntos = [salida, { x: canal, y: salida.y }, { x: canal, y: llegada.y }, llegada];
        etiqueta = { x: canal - 8, y: (salida.y + llegada.y) / 2 };
      } else if (conexion.familia === "directa" && plan.orientacion === "horizontal") {
        const salida = puertoNodo(origen, "este", -14);
        const llegada = puertoNodo(destino, "oeste", -14);
        puntos = [salida, llegada];
        etiqueta = { x: (salida.x + llegada.x) / 2, y: salida.y - 16 };
      } else if (conexion.origen === "evaluar_documentos" && conexion.destino === "reescribir_consulta" && plan.orientacion === "horizontal") {
        const salida = puertoNodo(origen, "sur");
        const llegada = puertoNodo(destino, "norte");
        const codo = salida.y + 36;
        puntos = [salida, { x: salida.x, y: codo }, { x: llegada.x, y: codo }, llegada];
        etiqueta = { x: (salida.x + llegada.x) / 2, y: codo - 10 };
      } else if (conexion.origen === "buscar_web" && conexion.destino === "generar" && plan.orientacion === "horizontal") {
        const salida = puertoNodo(origen, "norte");
        const llegada = puertoNodo(destino, "sur");
        const codo = llegada.y + 36;
        puntos = [salida, { x: salida.x, y: codo }, { x: llegada.x, y: codo }, llegada];
        etiqueta = { x: (salida.x + llegada.x) / 2, y: codo + 16 };
      } else if (conexion.origen === "buscar_web" && conexion.destino === "generar") {
        const salida = puertoNodo(origen, "oeste");
        const llegada = puertoNodo(destino, "este");
        const codo = salida.x - 28;
        puntos = [salida, { x: codo, y: salida.y }, { x: codo, y: llegada.y }, llegada];
        etiqueta = { x: codo + 8, y: (salida.y + llegada.y) / 2 };
      } else if (Math.abs(origen.y - destino.y) < 8) {
        const haciaEste = destino.x >= origen.x;
        const salida = puertoNodo(origen, haciaEste ? "este" : "oeste");
        const llegada = puertoNodo(destino, haciaEste ? "oeste" : "este");
        puntos = [salida, llegada];
        etiqueta = { x: (salida.x + llegada.x) / 2, y: salida.y - 16 };
      } else if (Math.abs(origen.x - destino.x) < 8) {
        const haciaSur = destino.y >= origen.y;
        const salida = puertoNodo(origen, haciaSur ? "sur" : "norte");
        const llegada = puertoNodo(destino, haciaSur ? "norte" : "sur");
        puntos = [salida, llegada];
        etiqueta = { x: salida.x + 12, y: (salida.y + llegada.y) / 2 };
      } else {
        const salida = puertoNodo(origen, destino.y >= origen.y ? "sur" : "norte");
        const llegada = puertoNodo(destino, destino.x >= origen.x ? "oeste" : "este");
        puntos = [salida, { x: salida.x, y: llegada.y }, llegada];
        etiqueta = { x: (salida.x + llegada.x) / 2, y: llegada.y - 12 };
      }
      return {
        origen: conexion.origen,
        destino: conexion.destino,
        familia: conexion.familia,
        decision: conexion.decision,
        d: "M" + puntos.map(function (punto) { return punto.x + "," + punto.y; }).join(" L"),
        etiqueta: etiqueta,
        inicio: puntos[0],
        fin: puntos[puntos.length - 1],
        techo: conexion.familia === "error" && plan.orientacion === "horizontal" ? techo : null
      };
    }).filter(Boolean);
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

  function urlPublica(url) {
    if (!texto(url) || url.length > 500 || /\s/.test(url)) {
      return false;
    }
    try {
      const partes = new URL(url);
      const host = partes.hostname.toLowerCase();
      if (partes.username || partes.password) {
        return false;
      }
      if (partes.protocol !== "https:" && partes.protocol !== "http:") {
        return false;
      }
      return host !== "localhost" && host !== "127.0.0.1" && host !== "0.0.0.0" && host !== "::1" && !host.endsWith(".local");
    } catch (error) {
      return false;
    }
  }

  function etiquetaOrigen(origen) {
    if (origen === "existente") {
      return "Reutilizado";
    }
    if (origen === "nuevo") {
      return "Ampliado";
    }
    return "Origen no clasificado";
  }

  function esFuenteCitada(fragmento, fuentes) {
    return Array.isArray(fuentes) && fuentes.some(function (fuente) {
      return fuente.empresa_id === fragmento.empresa_id
        && fuente.documento_id === fragmento.documento_id
        && fuente.numero === fragmento.numero;
    });
  }

  function fuentesInternasCitadas(fuentes) {
    const vistas = {};
    const salida = [];
    (Array.isArray(fuentes) ? fuentes : []).forEach(function (fuente) {
      if (!esObjeto(fuente) || !texto(fuente.documento_id) || typeof fuente.numero !== "number") {
        return;
      }
      const clave = String(fuente.empresa_id) + ":" + fuente.documento_id + ":" + fuente.numero;
      if (vistas[clave]) {
        return;
      }
      vistas[clave] = true;
      salida.push(fuente);
    });
    return salida;
  }

  function resultadosExternos(traza) {
    const busqueda = esObjeto(traza) && esObjeto(traza.busqueda) ? traza.busqueda : {};
    const resultados = Array.isArray(busqueda.resultados) ? busqueda.resultados : [];
    const citados = {};
    (esObjeto(traza) && Array.isArray(traza.citados_externos) ? traza.citados_externos : []).forEach(function (url) {
      if (typeof url === "string") {
        citados[url] = true;
      }
    });
    const vistas = {};
    const salida = [];
    resultados.forEach(function (fuente) {
      if (!esObjeto(fuente) || !urlPublica(fuente.url) || vistas[fuente.url]) {
        return;
      }
      vistas[fuente.url] = true;
      salida.push({
        titulo: texto(fuente.titulo) ? fuente.titulo : fuente.url,
        url: fuente.url,
        citada: fuente.citada === true || (fuente.citada !== false && citados[fuente.url] === true),
        puntuacion: typeof fuente.puntuacion === "number" ? fuente.puntuacion : null
      });
    });
    Object.keys(citados).forEach(function (url) {
      if (!urlPublica(url) || vistas[url]) {
        return;
      }
      vistas[url] = true;
      salida.push({ titulo: url, url: url, citada: true, puntuacion: null });
    });
    return salida;
  }

  function clasificarCitas(entrada) {
    const internas = fuentesInternasCitadas(entrada && entrada.fuentes);
    const externas = resultadosExternos(entrada && entrada.traza);
    const externasCitadas = externas.filter(function (fuente) { return fuente.citada === true; });
    return {
      internas: internas,
      externasCitadas: externasCitadas,
      externasNoCitadas: externas.filter(function (fuente) { return fuente.citada !== true; }),
      totalCitadas: internas.length + externasCitadas.length
    };
  }

  function relevanciaDeFragmento(traza, fragmento) {
    if (!esObjeto(traza) || !Array.isArray(traza.evaluaciones) || !esObjeto(fragmento)) {
      return undefined;
    }
    const hallada = traza.evaluaciones.find(function (item) {
      return item && item.documento_id === fragmento.documento_id && item.numero === fragmento.numero;
    });
    if (!hallada || !Object.prototype.hasOwnProperty.call(hallada, "relevante")) {
      return undefined;
    }
    return hallada.relevante;
  }

  function valoracionVisible(juicio, campo, modo) {
    if (modo === "asistida") {
      const revision = esObjeto(juicio) && esObjeto(juicio.revision) ? juicio.revision : null;
      if (revision && revision.estado === "revisada" && Object.prototype.hasOwnProperty.call(revision, campo)) {
        return revision[campo];
      }
      return "pendiente";
    }
    return esObjeto(juicio) && juicio[campo] !== undefined ? juicio[campo] : "pendiente";
  }

  function cierreDeJuicio(juicio) {
    const instrumentacion = esObjeto(juicio) && esObjeto(juicio.instrumentacion) ? juicio.instrumentacion : {};
    const traza = esObjeto(instrumentacion.traza) ? instrumentacion.traza : esObjeto(juicio && juicio.traza) ? juicio.traza : null;
    const errores = traza && Array.isArray(traza.errores) ? traza.errores.length : 0;
    if ((traza && traza.ruta === "error") || errores > 0) {
      return "error";
    }
    if (esObjeto(juicio) && juicio.abstencion === true) {
      return "abstencion";
    }
    return null;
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
    sugerenciasClasificadas: sugerenciasClasificadas,
    etiquetaContrato: etiquetaContrato,
    etiquetaJuicio: etiquetaJuicio,
    planGrafo: planGrafo,
    trazadoGrafo: trazadoGrafo,
    motorDeEjecucion: motorDeEjecucion,
    ejecucionesDelMotor: ejecucionesDelMotor,
    sumaDuracionesDisponibles: sumaDuracionesDisponibles,
    etiquetaRelevancia: etiquetaRelevancia,
    ejecucionDeEvaluacion: ejecucionDeEvaluacion,
    aristaEnRuta: aristaEnRuta,
    lineasNodoGrafo: lineasNodoGrafo,
    formatearDuracion: formatearDuracion,
    abreviarIdentificador: abreviarIdentificador,
    alternarExpansion: alternarExpansion,
    fragmentosComunes: fragmentosComunes,
    fragmentosExclusivos: fragmentosExclusivos,
    intervaloNoInstrumentado: intervaloNoInstrumentado,
    porcentajeDelTotal: porcentajeDelTotal,
    esFuenteCitada: esFuenteCitada,
    clasificarCitas: clasificarCitas,
    relevanciaDeFragmento: relevanciaDeFragmento,
    valoracionVisible: valoracionVisible,
    cierreDeJuicio: cierreDeJuicio,
    urlPublica: urlPublica,
    etiquetaOrigen: etiquetaOrigen
  };
});
