"use strict";

(function (raiz) {
  const contratos = raiz.ContratosRAG;
  const nucleo = raiz.NucleoRAG;
  const fragmentos = raiz.FragmentosRAG;
  const SVG = "http://www.w3.org/2000/svg";
  let secuenciaSvg = 0;
  const NODOS_CRAG = ["recuperar", "reranking", "evaluar_documentos", "reescribir_consulta", "buscar_web", "generar"];
  const NODOS_BASICO = ["recuperar", "generar"];

  function memoriaMotores(estado) {
    estado.ejecucionPorMotor = estado.ejecucionPorMotor || {};
    if (!estado.ejecucionPorMotor[estado.empresaId]) {
      estado.ejecucionPorMotor[estado.empresaId] = {};
    }
    return estado.ejecucionPorMotor[estado.empresaId];
  }

  function absorberActiva(estado) {
    const lista = estado.ejecuciones[estado.empresaId] || [];
    const activa = lista.find(function (item) { return String(item.id) === String(estado.ejecucionActiva[estado.empresaId]); });
    const motor = contratos.motorDeEjecucion(activa);
    if (!motor || String(estado.ultimaAbsorbida) === String(activa.id)) {
      return;
    }
    memoriaMotores(estado)[motor] = activa.id;
    estado.ultimaAbsorbida = activa.id;
  }

  function ejecucionVisible(estado) {
    const motor = estado.motorPipeline || "crag";
    absorberActiva(estado);
    const lista = contratos.ejecucionesDelMotor(estado.ejecuciones[estado.empresaId] || [], motor);
    const memoria = memoriaMotores(estado);
    const guardada = lista.find(function (item) { return String(item.id) === String(memoria[motor]); });
    if (guardada) {
      return guardada;
    }
    const ultima = lista[lista.length - 1] || null;
    memoria[motor] = ultima ? ultima.id : null;
    return ultima;
  }

  function registrarEjecucion(estado, entrada) {
    const lista = estado.ejecuciones[estado.empresaId] || [];
    estado.ejecuciones[estado.empresaId] = lista;
    const indice = lista.findIndex(function (item) { return String(item.id) === String(entrada.id); });
    if (indice === -1) {
      lista.push(entrada);
    } else {
      lista[indice] = entrada;
    }
  }

  function familiaActiva(traza) {
    if (!traza) {
      return null;
    }
    const texto = String(traza.ruta || traza.decision || "");
    if (texto.indexOf("error") === 0) {
      return "error";
    }
    if (texto.indexOf("correctiva") === 0) {
      return "correctiva";
    }
    if (texto.indexOf("directa") === 0) {
      return "directa";
    }
    return null;
  }

  function duracionNodo(nodos, nombre) {
    const encontrado = (nodos || []).find(function (nodo) {
      return nodo.nombre === nombre && typeof nodo.duracion_s === "number" && Number.isFinite(nodo.duracion_s);
    });
    return encontrado ? encontrado.duracion_s : null;
  }

  function nodosMedidos(item, motor) {
    if (item && item.traza && Array.isArray(item.traza.nodos)) {
      return item.traza.nodos.filter(function (nodo) {
        return nodo && typeof nodo.nombre === "string";
      });
    }
    if (motor === "basico" && item && item.pipeline && Array.isArray(item.pipeline.etapas)) {
      const mapa = { recuperacion_postgresql: "recuperar", generacion_gemini: "generar" };
      return item.pipeline.etapas.filter(function (etapa) {
        return mapa[etapa.nombre] && etapa.ejecutada && typeof etapa.duracion_s === "number";
      }).map(function (etapa) {
        return { nombre: mapa[etapa.nombre], duracion_s: etapa.duracion_s };
      });
    }
    return [];
  }

  function tiempoPared(item) {
    if (item && item.pipeline && typeof item.pipeline.duracion_total_s === "number") {
      return item.pipeline.duracion_total_s;
    }
    if (item && typeof item.duracion === "number") {
      return item.duracion;
    }
    return null;
  }

  function elementoSvg(nombre, atributos) {
    const nodo = document.createElementNS(SVG, nombre);
    Object.keys(atributos).forEach(function (clave) {
      nodo.setAttribute(clave, String(atributos[clave]));
    });
    return nodo;
  }

  function estadoNodo(traza, nodo, ejecutados, activa) {
    if (!traza) {
      return "arquitectura";
    }
    if (nodo.id === "__end__" && activa === "error") {
      return "fallido";
    }
    const fallo = (traza.errores || []).some(function (error) {
      return String(error).indexOf(nodo.id) === 0;
    });
    if (fallo) {
      return "fallido";
    }
    return ejecutados[nodo.id] ? "ejecutado" : "omitido";
  }

  function dibujarGrafo(plan, traza) {
    secuenciaSvg += 1;
    const prefijo = "flecha-" + secuenciaSvg + "-";
    const ejecutados = {};
    ((traza && traza.nodos) || []).forEach(function (nodo) {
      ejecutados[nodo.nombre] = true;
    });
    const activa = familiaActiva(traza);
    if (traza && ejecutados.recuperar) {
      ejecutados.__start__ = true;
    }
    if (traza && (ejecutados.generar || activa === "error")) {
      ejecutados.__end__ = true;
    }
    const svg = elementoSvg("svg", {
      class: "grafo-svg" + (plan.compacto ? " grafo-compacto" : " grafo-completo") + (plan.orientacion === "horizontal" && !plan.compacto ? " grafo-ancho" : ""),
      viewBox: "0 0 " + plan.ancho + " " + plan.alto,
      role: "img",
      "aria-label": plan.compacto
        ? "Arquitectura del RAG básico: recuperar y generar"
        : "Grafo compilado de Corrective RAG. La ruta resaltada es la ejecutada, no todas las posibles."
    });
    const defs = elementoSvg("defs", {});
    ["tronco", "directa", "correctiva", "error"].forEach(function (familia) {
      const marca = elementoSvg("marker", {
        id: prefijo + familia,
        viewBox: "0 0 10 8",
        refX: "9",
        refY: "4",
        markerWidth: "8",
        markerHeight: "8",
        orient: "auto-start-reverse"
      });
      marca.append(elementoSvg("path", { d: "M1,1 L9,4 L1,7 Z", class: "punta-" + familia }));
      defs.append(marca);
    });
    svg.append(defs);
    contratos.trazadoGrafo(plan).forEach(function (trazado) {
      const enRuta = traza ? contratos.aristaEnRuta(trazado, ejecutados, activa) : false;
      const camino = elementoSvg("path", {
        d: trazado.d,
        class: "arista arista-" + trazado.familia + (traza ? (enRuta ? " arista-activa" : " arista-inactiva") : ""),
        "marker-end": "url(#" + prefijo + trazado.familia + ")"
      });
      camino.dataset.origen = trazado.origen;
      camino.dataset.destino = trazado.destino;
      camino.dataset.familia = trazado.familia;
      if (trazado.decision) {
        camino.dataset.decision = trazado.decision;
      }
      svg.append(camino);
      if (trazado.decision) {
        const etiqueta = elementoSvg("text", {
          x: trazado.etiqueta.x,
          y: trazado.etiqueta.y,
          class: "etiqueta-arista etiqueta-" + trazado.familia + (traza && !enRuta ? " etiqueta-inactiva" : "")
        });
        etiqueta.textContent = trazado.decision;
        svg.append(etiqueta);
      }
    });
    plan.nodos.forEach(function (nodo) {
      const grupo = elementoSvg("g", { class: "nodo-grafo" });
      grupo.dataset.nodo = nodo.id;
      const estado = estadoNodo(traza, nodo, ejecutados, activa);
      grupo.dataset.estado = estado;
      grupo.append(elementoSvg("rect", {
        x: nodo.x - nodo.ancho / 2,
        y: nodo.y - nodo.alto / 2,
        width: nodo.ancho,
        height: nodo.alto,
        rx: 12,
        class: "caja-nodo caja-" + estado
      }));
      const titulo = elementoSvg("title", {});
      titulo.textContent = nodo.etiqueta;
      grupo.append(titulo);
      const lineas = nodo.lineas && nodo.lineas.length ? nodo.lineas : [nodo.etiqueta];
      const duracion = duracionNodo(traza && traza.nodos, nodo.id);
      const control = nodo.id === "__start__" || nodo.id === "__end__";
      const subtitulo = !traza
        ? "arquitectura"
        : estado === "omitido"
          ? "omitido"
          : estado === "fallido" && duracion === null
            ? "fallido"
            : control
              ? estado
              : duracion === null
                ? "sin duración medida"
                : nucleo.formatearDuracion(duracion);
      const bloque = lineas.concat([subtitulo]);
      const inicio = nodo.y - ((bloque.length - 1) * 16) / 2 + 4;
      bloque.forEach(function (linea, indice) {
        const texto = elementoSvg("text", {
          x: nodo.x,
          y: inicio + indice * 16,
          class: indice === bloque.length - 1 ? "subetiqueta-nodo" : "etiqueta-nodo"
        });
        texto.textContent = linea;
        grupo.append(texto);
      });
      svg.append(grupo);
    });
    return svg;
  }

  function pintarGrafo(contenedor, grafo, traza, item, motor) {
    nucleo.limpiar(contenedor);
    contenedor.dataset.motor = motor;
    const titulo = nucleo.crear("h3", "", motor === "crag" ? "Corrective RAG" : "RAG básico");
    contenedor.append(titulo);
    if (!grafo) {
      contenedor.append(nucleo.crear("p", "error", "No se pudo leer el grafo compilado."));
      return;
    }
    const estrecho = window.matchMedia && window.matchMedia("(max-width: 700px)").matches;
    const plan = contratos.planGrafo(grafo, estrecho ? "vertical" : "horizontal");
    contenedor.append(dibujarGrafo(plan, traza));
    if (motor === "basico") {
      contenedor.append(nucleo.crear("p", "nota", "Evaluación de relevancia: No aplicable. Reescritura: No aplicable. Búsqueda web: No aplicable."));
    }
    if (!item) {
      contenedor.append(nucleo.crear("p", "nota", "No hay una ejecución de este motor. Se muestra solo la arquitectura, sin duraciones ni métricas inventadas."));
    } else if (traza) {
      contenedor.append(nucleo.crear("p", "nota", "La ruta resaltada es la efectivamente ejecutada. Las demás permanecen visibles, pero atenuadas."));
    }
    if (motor === "crag" && grafo.mermaid) {
      const detalle = document.createElement("details");
      detalle.className = "tecnico";
      const sumario = document.createElement("summary");
      sumario.textContent = "Mermaid del grafo compilado";
      detalle.append(sumario, nucleo.crear("pre", "mermaid-fuente", grafo.mermaid));
      contenedor.append(detalle);
    }
  }

  function pintarDistribucion(contenedor, filas, pared, suma) {
    const figura = nucleo.crear("figure", "grafico distribucion-etapas");
    figura.append(nucleo.crear("figcaption", "", "Distribución temporal con escala común"));
    const medidos = filas.map(function (fila) { return fila.valor; }).filter(function (valor) {
      return typeof valor === "number" && valor >= 0;
    });
    const referencia = [pared].concat(medidos).filter(function (valor) {
      return typeof valor === "number" && valor >= 0;
    });
    const maximo = referencia.length ? Math.max.apply(null, referencia) : 0;
    if (!filas.length || maximo <= 0) {
      figura.append(nucleo.crear("p", "nota", "No hay duraciones medidas para esta ejecución."));
    } else {
      filas.forEach(function (fila) {
        const item = nucleo.crear("div", "grafico-fila");
        const pista = nucleo.crear("div", "barra");
        const tramo = document.createElement("span");
        const medido = typeof fila.valor === "number";
        tramo.style.width = medido ? Math.max(0, Math.min(100, (fila.valor / maximo) * 100)) + "%" : "0%";
        pista.append(tramo);
        pista.setAttribute("role", "img");
        pista.setAttribute("aria-label", fila.etiqueta + (medido ? " " + nucleo.formatearDuracion(fila.valor) : " " + fila.estado) + ". Escala común hasta " + nucleo.formatearDuracion(maximo) + ".");
        item.append(
          nucleo.crear("span", "grafico-etiqueta", fila.etiqueta),
          pista,
          nucleo.crear("strong", "", medido ? nucleo.formatearDuracion(fila.valor) : fila.estado)
        );
        figura.append(item);
      });
    }
    const notaSuma = suma === null
      ? "Suma de etapas: no disponible. No se completa con ceros."
      : "Suma de etapas medidas: " + nucleo.formatearDuracion(suma) + ". No incluye nodos omitidos ni intervalos sin instrumentar.";
    const notaPared = pared === null
      ? "Tiempo de pared: no disponible."
      : "Tiempo de pared: " + nucleo.formatearDuracion(pared) + ". Es distinto de la suma de etapas.";
    figura.append(nucleo.crear("p", "nota", notaPared + " " + notaSuma));
    contenedor.append(figura);
  }

  function pintarSimilitudes(contenedor, lista) {
    const filas = (lista || []).filter(function (fragmento) { return typeof fragmento.similitud === "number"; });
    const figura = nucleo.crear("figure", "grafico");
    figura.append(nucleo.crear("figcaption", "", "Similitud coseno"));
    filas.forEach(function (fragmento) {
      const valor = Math.max(-1, Math.min(1, fragmento.similitud));
      const posicion = ((valor + 1) / 2) * 100;
      const item = nucleo.crear("div", "grafico-fila");
      const pista = nucleo.crear("div", "barra barra-coseno");
      const tramo = document.createElement("span");
      tramo.style.marginLeft = Math.min(posicion, 50) + "%";
      tramo.style.width = Math.abs(posicion - 50) + "%";
      pista.append(tramo);
      pista.setAttribute("role", "img");
      pista.setAttribute("aria-label", fragmento.titulo + " #" + fragmento.numero + ", similitud coseno " + fragmento.similitud.toFixed(4) + " en la escala [-1, 1]. No es relevancia de Gemini.");
      item.append(
        nucleo.crear("span", "grafico-etiqueta", fragmento.titulo + " #" + fragmento.numero),
        pista,
        nucleo.crear("strong", "", fragmento.similitud.toFixed(4))
      );
      figura.append(item);
    });
    figura.append(nucleo.crear("p", "nota", "Escala matemáticamente fija de -1 a 1, con el cero en el centro. La similitud coseno no es la relevancia evaluada por Gemini ni un porcentaje de confianza."));
    contenedor.append(figura);
  }

  function relevanciaDe(traza, fragmento) {
    const lista = traza && Array.isArray(traza.evaluaciones) ? traza.evaluaciones : [];
    const hallada = lista.find(function (item) {
      return item.documento_id === fragmento.documento_id && item.numero === fragmento.numero;
    });
    return hallada ? hallada.relevante : undefined;
  }

  function pintarReranking(contenedor, traza) {
    if (!traza) {
      return;
    }
    const informe = traza.reranking;
    if (!informe) {
      contenedor.append(nucleo.crear("p", "nota", "Reranking no solicitado en esta ejecución. No se inventan puntuaciones del CrossEncoder."));
      return;
    }
    const seccion = nucleo.crear("section", "panel");
    seccion.append(nucleo.crear("h3", "", "Reranking"));
    seccion.append(nucleo.crear("p", "meta", "Modelo: " + (informe.modelo || "no registrado") + ". Revisión: " + (informe.revision || "no registrada") + "."));
    seccion.append(nucleo.crear("p", "", "Candidatos: " + informe.candidatos + ". Seleccionados: " + informe.seleccionados_n + ". Inferencia: " + nucleo.formatearDuracion(informe.duracion_inferencia_s) + "."));
    const tabla = document.createElement("table");
    tabla.className = "tabla-metricas";
    const cabecera = document.createElement("tr");
    ["Documento", "Original", "Final", "Coseno", "CrossEncoder", "Seleccionado"].forEach(function (texto) {
      cabecera.append(nucleo.crear("th", "", texto));
    });
    tabla.append(cabecera);
    (informe.fragmentos || []).forEach(function (fila) {
      const tr = document.createElement("tr");
      [
        fila.documento_id + " #" + fila.numero,
        String(fila.posicion_original),
        String(fila.posicion_reranking),
        typeof fila.similitud === "number" ? fila.similitud.toFixed(4) : "—",
        typeof fila.puntuacion_reranking === "number" ? fila.puntuacion_reranking.toFixed(4) : "—",
        fila.seleccionado ? "sí" : "no"
      ].forEach(function (texto) {
        tr.append(nucleo.crear("td", "", texto));
      });
      tabla.append(tr);
    });
    seccion.append(tabla);
    seccion.append(nucleo.crear("p", "nota", "La puntuación del CrossEncoder no es la similitud coseno de pgvector."));
    contenedor.append(seccion);
  }

  function pintarCierre(contenedor, item) {
    const traza = item.traza;
    if (!traza) {
      return;
    }
    const texto = String(traza.decision || traza.ruta || "");
    if ((traza.errores && traza.errores.length) || texto.indexOf("error") === 0) {
      contenedor.append(nucleo.crear("p", "error", "Terminación por error: " + (traza.errores && traza.errores.length ? traza.errores.join(", ") : texto) + ". No es una abstención normal."));
      return;
    }
    if (traza.abstencion === true) {
      contenedor.append(nucleo.crear("p", "nota", "Abstención normal. El grafo terminó sin error y no inventó una respuesta."));
    }
  }

  function pintarMetricas(contenedor, item, motor) {
    if (!item) {
      contenedor.append(nucleo.crear("p", "vacio", "Sin ejecución de " + (motor === "crag" ? "Corrective RAG" : "RAG básico") + ". No se muestran métricas de otro motor."));
      return;
    }
    const traza = item.traza || null;
    const medidos = nodosMedidos(item, motor);
    const nombres = motor === "crag" ? NODOS_CRAG : NODOS_BASICO;
    const pared = tiempoPared(item);
    const suma = contratos.sumaDuracionesDisponibles(medidos);
    const resumen = nucleo.crear("div", "pipeline-resumen");
    [
      ["Empresa", item.nombreEmpresa || ""],
      ["Top-k", item.topK || 4],
      ["Tiempo de pared", pared === null ? "no disponible" : nucleo.formatearDuracion(pared)],
      ["Suma de etapas", suma === null ? "no disponible" : nucleo.formatearDuracion(suma)]
    ].forEach(function (par) {
      const dato = nucleo.crear("div", "dato");
      dato.append(nucleo.crear("span", "", par[0]), nucleo.crear("strong", "", String(par[1])));
      resumen.append(dato);
    });
    contenedor.append(resumen);
    contenedor.append(nucleo.crear("p", "nota", "Consulta original: " + (item.pregunta || "no registrada")));
    if (item.texto) {
      contenedor.append(nucleo.crear("p", "texto-largo", item.texto));
    }
    pintarCierre(contenedor, item);
    if (motor === "crag") {
      const decision = traza && traza.decision ? traza.decision : "no registrada";
      contenedor.append(nucleo.crear("p", "", "Decisión condicional: " + decision));
      if (traza && traza.reescritura) {
        const reescritura = traza.reescritura;
        const texto = reescritura.estado === "aceptada" && reescritura.consulta
          ? "Consulta reescrita: " + reescritura.consulta
          : reescritura.estado === "rechazada"
            ? "Reescritura rechazada. La consulta rechazada no se conserva."
            : "Reescritura: " + (reescritura.estado || "no ejecutada");
        contenedor.append(nucleo.crear("p", "", texto));
      } else if (!traza) {
        contenedor.append(nucleo.crear("p", "nota", "Esta ejecución no incluye la traza de reescritura. No se inventa la consulta."));
      }
    } else {
      contenedor.append(nucleo.crear("p", "nota", "Evaluación de relevancia: No aplicable. Reescritura: No aplicable. Búsqueda web: No aplicable."));
    }
    const llamadas = traza && typeof traza.llamadas_gemini === "number" ? String(traza.llamadas_gemini) : "no disponible";
    const busquedas = motor === "basico"
      ? "No aplicable"
      : traza && typeof traza.busquedas_externas === "number" ? String(traza.busquedas_externas) : "no disponible";
    contenedor.append(nucleo.crear("p", "meta", "Llamadas reales a Gemini: " + llamadas + ". Llamadas reales a Tavily: " + busquedas + "."));
    const estados = nucleo.crear("ul", "estados-nodo");
    nombres.forEach(function (nombre) {
      const fallo = traza && (traza.errores || []).some(function (error) { return String(error).indexOf(nombre) === 0; });
      const duracion = duracionNodo(medidos, nombre);
      const ejecutado = medidos.some(function (nodo) { return nodo.nombre === nombre; });
      const estado = fallo ? "fallido" : ejecutado ? "ejecutado" : traza ? "omitido" : "sin traza";
      estados.append(nucleo.crear("li", "", nombre + ": " + estado + (duracion === null ? "" : " · " + nucleo.formatearDuracion(duracion))));
    });
    contenedor.append(estados);
    pintarDistribucion(contenedor, nombres.map(function (nombre) {
      const fallo = traza && (traza.errores || []).some(function (error) { return String(error).indexOf(nombre) === 0; });
      const duracion = duracionNodo(medidos, nombre);
      const ejecutado = medidos.some(function (nodo) { return nodo.nombre === nombre; });
      return {
        etiqueta: nombre,
        valor: duracion,
        estado: fallo ? "fallido" : ejecutado ? "sin duración medida" : "omitido"
      };
    }), pared, suma);
    if (motor === "crag" && traza && Array.isArray(traza.evaluaciones)) {
      const relevantes = traza.evaluaciones.filter(function (itemEval) { return itemEval.relevante === true; }).length;
      const irrelevantes = traza.evaluaciones.filter(function (itemEval) { return itemEval.relevante === false; }).length;
      contenedor.append(nucleo.crear("p", "", "Evaluación individual: " + relevantes + " relevantes · " + irrelevantes + " irrelevantes · " + (traza.evaluaciones.length - relevantes - irrelevantes) + " sin clasificación."));
    }
    pintarReranking(contenedor, traza);
    pintarSimilitudes(contenedor, item.fragmentos || []);
    const lista = nucleo.crear("div", "lista");
    (item.fragmentos || []).forEach(function (fragmento) {
      const citado = contratos.esFuenteCitada(fragmento, item.fuentes || []);
      const tarjeta = fragmentos.crear(fragmentos.desdeApi(fragmento, { citado: citado }));
      if (motor === "crag") {
        const juicio = traza ? relevanciaDe(traza, fragmento) : undefined;
        tarjeta.append(nucleo.crear("p", "meta", "Relevancia Gemini: " + (traza ? contratos.etiquetaRelevancia(juicio) : "sin traza") + ". Similitud coseno: " + (typeof fragmento.similitud === "number" ? fragmento.similitud.toFixed(4) : "no disponible") + "."));
      } else {
        tarjeta.append(nucleo.crear("p", "meta", "Similitud coseno: " + (typeof fragmento.similitud === "number" ? fragmento.similitud.toFixed(4) : "no disponible") + ". Relevancia Gemini: No aplicable."));
      }
      lista.append(tarjeta);
    });
    contenedor.append(lista);
    const citadas = nucleo.crear("div", "");
    citadas.append(nucleo.crear("h3", "", "Fuentes citadas"));
    const internas = item.fuentes || [];
    if (!internas.length) {
      citadas.append(nucleo.crear("p", "nota", "No hay fuentes internas citadas en esta ejecución."));
    }
    internas.forEach(function (fuente) {
      citadas.append(nucleo.crear("p", "meta", (fuente.titulo || fuente.documento_id) + " #" + fuente.numero));
    });
    if (motor === "crag" && traza && traza.busqueda) {
      citadas.append(nucleo.crear("h3", "", "Resultados de Tavily"));
      const resultados = traza.busqueda.resultados || [];
      if (!resultados.length) {
        citadas.append(nucleo.crear("p", "nota", "No hay resultados externos registrados. No se inventan puntuaciones."));
      }
      resultados.forEach(function (fuente) {
        if (!contratos.urlPublica(fuente.url)) {
          return;
        }
        const linea = nucleo.crear("p", "meta", "");
        const enlace = document.createElement("a");
        enlace.href = fuente.url;
        enlace.textContent = fuente.titulo || fuente.url;
        enlace.rel = "noopener noreferrer";
        enlace.target = "_blank";
        linea.append(enlace, document.createTextNode(
          " · puntuación: " + (typeof fuente.puntuacion === "number" ? fuente.puntuacion.toFixed(4) : "sin puntuación")
          + " · " + (fuente.citada === true ? "citada" : "no citada")
        ));
        citadas.append(linea);
      });
    }
    contenedor.append(citadas);
  }

  function montar(raizNodo, estado) {
    nucleo.limpiar(raizNodo);
    estado.motorPipeline = estado.motorPipeline || "crag";
    const titulo = nucleo.crear("h2", "", "RAG Pipeline");
    titulo.id = "titulo-pipeline";
    const selector = document.createElement("select");
    selector.id = "selector-ejecucion-pipeline";
    const layout = nucleo.crear("div", "pipeline-layout");
    const principal = nucleo.crear("div", "metricas-pipeline");
    const formulario = nucleo.crear("form", "panel formulario");
    const campo = document.createElement("textarea");
    campo.maxLength = contratos.MAX_CARACTERES;
    campo.required = true;
    campo.setAttribute("aria-label", "Pregunta para recuperación sin generación");
    campo.placeholder = "Pregunta para recuperar fragmentos sin llamar a Gemini";
    const enviar = nucleo.crear("button", "principal", "Recuperar sin generación");
    enviar.type = "submit";
    const error = nucleo.crear("p", "error");
    error.hidden = true;
    const salidaDiagnostico = nucleo.crear("div", "salida-diagnostico");
    formulario.append(
      nucleo.crear("h3", "", "Recuperación independiente"),
      nucleo.crear("p", "nota", "Usa la empresa seleccionada y no llama a Gemini. No cambia el motor ni ejecuta el grafo."),
      campo,
      nucleo.crear("span", "control-etiqueta", "Top-K"),
      nucleo.segmento([3, 4, 5].map(function (valor) { return { valor: valor, texto: String(valor) }; }), estado.topKRecuperacion, function (valor) {
        estado.topKRecuperacion = valor;
      }, "Top-K de la recuperación"),
      enviar,
      error,
      salidaDiagnostico
    );
    const diagnostico = document.createElement("details");
    diagnostico.className = "tecnico diagnostico-recuperacion";
    diagnostico.open = estado.diagnosticoRecuperacionAbierto === true;
    const sumarioDiagnostico = document.createElement("summary");
    sumarioDiagnostico.textContent = "Diagnóstico de recuperación";
    diagnostico.append(
      sumarioDiagnostico,
      nucleo.crear("p", "nota", "Herramienta secundaria con Top-K variable. Permanece plegada hasta que se abra expresamente y no forma parte de la arquitectura oficial, que recupera siempre Top-K 4."),
      formulario
    );
    diagnostico.addEventListener("toggle", function () {
      estado.diagnosticoRecuperacionAbierto = diagnostico.open;
    });
    const encabezado = nucleo.crear("div", "encabezado-seccion");
    encabezado.append(titulo, nucleo.crear("p", "nota", "Un solo grafo a todo el ancho. Cambiar de motor no lanza consultas ni llama a Gemini o Tavily."));
    const selectorMotor = nucleo.segmento([
      { valor: "basico", texto: "RAG básico" },
      { valor: "crag", texto: "Corrective RAG" }
    ], estado.motorPipeline, function (valor) {
      if (estado.motorPipeline === valor) {
        return;
      }
      estado.motorPipeline = valor;
      render();
      nucleo.anunciar((valor === "crag" ? "Corrective RAG" : "RAG básico") + " seleccionado. No se ejecutan consultas nuevas.");
    }, "Sistema del pipeline");
    selectorMotor.classList.add("selector-motor");
    selectorMotor.id = "selector-motor-pipeline";
    selectorMotor.addEventListener("keydown", function (evento) {
      if (evento.key !== "ArrowRight" && evento.key !== "ArrowLeft") {
        return;
      }
      const botones = Array.from(selectorMotor.querySelectorAll("button"));
      const indice = botones.indexOf(document.activeElement);
      if (indice === -1) {
        return;
      }
      evento.preventDefault();
      const delta = evento.key === "ArrowRight" ? 1 : -1;
      botones[(indice + delta + botones.length) % botones.length].click();
    });
    const panelGrafo = nucleo.crear("section", "panel visor-grafo");
    panelGrafo.id = "grafo-pipeline";
    panelGrafo.setAttribute("aria-live", "polite");
    layout.append(principal, diagnostico);
    raizNodo.append(encabezado, selectorMotor, selector, panelGrafo, layout);

    function ejecucionDelMotor() {
      const motor = estado.motorPipeline || "crag";
      const item = ejecucionVisible(estado);
      if (!item || contratos.motorDeEjecucion(item) !== motor) {
        return null;
      }
      return item;
    }

    function aplicarGrafos() {
      if (!estado.grafos) {
        return;
      }
      const motor = estado.motorPipeline || "crag";
      const item = ejecucionDelMotor();
      const grafo = motor === "basico" ? estado.grafos.basico : estado.grafos.crag;
      pintarGrafo(panelGrafo, grafo, item && item.traza, item, motor);
    }

    nucleo.solicitar("/api/pipeline/grafos", {}, null).then(function (datos) {
      if (!datos || !datos.basico || !datos.crag) {
        panelGrafo.append(nucleo.crear("p", "error", "No se pudo leer el grafo compilado."));
        return;
      }
      estado.grafos = datos;
      aplicarGrafos();
    }).catch(function () {
      panelGrafo.append(nucleo.crear("p", "error", "No se pudo leer el grafo compilado."));
    });
    if (window.matchMedia) {
      window.matchMedia("(max-width: 700px)").addEventListener("change", aplicarGrafos);
    }

    function pintarSelector() {
      const motor = estado.motorPipeline || "crag";
      const lista = contratos.ejecucionesDelMotor(estado.ejecuciones[estado.empresaId] || [], motor);
      const visible = ejecucionVisible(estado);
      selector.setAttribute("aria-label", "Ejecuciones de " + (motor === "crag" ? "Corrective RAG" : "RAG básico"));
      nucleo.limpiar(selector);
      if (!lista.length) {
        const opcion = document.createElement("option");
        opcion.textContent = "Sin ejecuciones de este motor";
        selector.append(opcion);
        selector.disabled = true;
        return;
      }
      selector.disabled = false;
      lista.forEach(function (item) {
        const opcion = document.createElement("option");
        opcion.value = String(item.id);
        const origen = item.tipo === "evaluacion" ? "Evaluación" : "Consulta";
        opcion.textContent = origen + " · " + item.pregunta;
        opcion.selected = visible && String(item.id) === String(visible.id);
        selector.append(opcion);
      });
    }

    function render() {
      estado.motorPipeline = estado.motorPipeline || "crag";
      Array.from(selectorMotor.querySelectorAll("button")).forEach(function (boton) {
        boton.setAttribute("aria-checked", boton.dataset.valor === estado.motorPipeline ? "true" : "false");
      });
      pintarSelector();
      aplicarGrafos();
      nucleo.limpiar(principal);
      pintarMetricas(principal, ejecucionDelMotor(), estado.motorPipeline);
    }

    function abrir(entrada) {
      const motor = contratos.motorDeEjecucion(entrada);
      if (motor !== "basico" && motor !== "crag") {
        return;
      }
      registrarEjecucion(estado, entrada);
      estado.motorPipeline = motor;
      memoriaMotores(estado)[motor] = entrada.id;
      estado.ejecucionActiva[estado.empresaId] = entrada.id;
      estado.ultimaAbsorbida = entrada.id;
      render();
    }

    selector.addEventListener("change", function () {
      const motor = estado.motorPipeline || "crag";
      const lista = contratos.ejecucionesDelMotor(estado.ejecuciones[estado.empresaId] || [], motor);
      const elegida = lista.find(function (item) { return String(item.id) === selector.value; });
      if (!elegida) {
        return;
      }
      memoriaMotores(estado)[motor] = elegida.id;
      estado.ejecucionActiva[estado.empresaId] = elegida.id;
      estado.ultimaAbsorbida = elegida.id;
      render();
    });
    formulario.addEventListener("submit", async function (evento) {
      evento.preventDefault();
      error.hidden = true;
      if (!contratos.empresaAdmitida(estado.empresaId) || !contratos.topKAdmitido(estado.topKRecuperacion) || !contratos.preguntaValida(campo.value)) {
        error.hidden = false;
        error.textContent = "La pregunta, la empresa o el top-k no son válidos.";
        return;
      }
      const empresaId = estado.empresaId;
      const marca = estado.epoca;
      const pregunta = campo.value.trim();
      const topK = estado.topKRecuperacion;
      enviar.disabled = true;
      const control = nucleo.registrar(estado, new AbortController());
      const proceso = nucleo.estadoProceso("Recuperando fragmentos. Gemini no participa.");
      salidaDiagnostico.replaceChildren(proceso.nodo);
      const detener = nucleo.cronometro(proceso.reloj);
      try {
        const datos = await nucleo.solicitar("/api/recuperacion", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ empresa_id: empresaId, pregunta: pregunta, top_k: topK })
        }, control.signal);
        if (!nucleo.vigente(estado, marca, empresaId)) {
          return;
        }
        if (!contratos.recuperacionPropia(datos, empresaId, topK)) {
          error.hidden = false;
          error.textContent = "La respuesta del servidor no es válida.";
          return;
        }
        nucleo.limpiar(salidaDiagnostico);
        salidaDiagnostico.append(
          nucleo.crear("p", "nota", "Recuperación independiente. No se mezcla con las ejecuciones de RAG básico ni de Corrective RAG."),
          nucleo.crear("p", "meta", "Fragmentos: " + datos.fragmentos.length + " · duración: " + nucleo.formatearDuracion(datos.duracion_s))
        );
        datos.fragmentos.forEach(function (fragmento) {
          salidaDiagnostico.append(fragmentos.crear(fragmentos.desdeApi(fragmento, {})));
        });
        nucleo.anunciar("Recuperación sin generación actualizada.");
      } catch (fallo) {
        if (!(fallo && fallo.name === "AbortError") && nucleo.vigente(estado, marca, empresaId)) {
          error.hidden = false;
          error.textContent = nucleo.mensajeError(fallo);
        }
      } finally {
        detener();
        nucleo.liberar(estado, control);
        enviar.disabled = false;
      }
    });
    render();
    return { render: render, abrir: abrir };
  }

  raiz.PipelineRAG = { montar: montar, ejecucionVisible: ejecucionVisible };
})(typeof globalThis !== "undefined" ? globalThis : this);
