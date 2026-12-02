"use strict";

(function (raiz) {
  const contratos = raiz.ContratosRAG;
  const CLAVE_TEMA = "enterprise-rag-theme";
  const NS = "http://www.w3.org/2000/svg";
  const TRAZOS = {
    logo: ["M4 7.5A3.5 3.5 0 0 1 7.5 4h9A3.5 3.5 0 0 1 20 7.5v9a3.5 3.5 0 0 1-3.5 3.5h-9A3.5 3.5 0 0 1 4 16.5v-9z", "M8 15.2V8.8h2.1v6.4H8z", "M12 15.2V8.8H16v1.5h-2v1h1.7v1.4H14v1h2v1.5H12z"],
    chat: ["M5 7.2A2.2 2.2 0 0 1 7.2 5h9.6A2.2 2.2 0 0 1 19 7.2v6.1a2.2 2.2 0 0 1-2.2 2.2H11l-3.8 3.2v-3.2H7.2A2.2 2.2 0 0 1 5 13.3V7.2z"],
    libro: ["M5 6.5A2.5 2.5 0 0 1 7.5 4H12v15H7.5A2.5 2.5 0 0 0 5 21.5V6.5z", "M19 6.5A2.5 2.5 0 0 0 16.5 4H12v15h4.5a2.5 2.5 0 0 1 2.5 2.5V6.5z"],
    flujo: ["M5 7h4v4H5z", "M15 7h4v4h-4z", "M10 13h4v4h-4z", "M9 9h6", "M12 11v2", "M17 11v2"],
    laboratorio: ["M9 4h6", "M10 4v5.2L6.8 16A3.2 3.2 0 0 0 9.6 20h4.8a3.2 3.2 0 0 0 2.8-4L14 9.2V4", "M8.2 14h7.6"],
    sol: ["M12 8.2A3.8 3.8 0 1 0 12 15.8 3.8 3.8 0 0 0 12 8.2z", "M12 3.5v1.8", "M12 18.7v1.8", "M3.5 12h1.8", "M18.7 12h1.8", "M6 6l1.3 1.3", "M16.7 16.7l1.3 1.3", "M18 6l-1.3 1.3", "M7.3 16.7l-1.3 1.3"],
    luna: ["M16.5 14.2A6.2 6.2 0 0 1 9.8 6.2 6.4 6.4 0 1 0 16.5 14.2z"],
    buscar: ["M11 6.5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9z", "M14.5 14.5 19 19"],
    chevron: ["M8 10l4 4 4-4"],
    copiar: ["M8 8.5h8.5V18H8z", "M6 15.5V6h8.5"],
    enviar: ["M5 12h12", "M13 7l5 5-5 5"],
    documento: ["M7 4.5h7l4 4V19.5H7z", "M14 4.5V9h4"],
    pdf: ["M7 4.5h7l4 4V19.5H7z", "M9.2 15.5v-4h1.4a1.3 1.3 0 0 1 0 2.6H9.2"],
    texto: ["M7 4.5h10v15H7z", "M9.5 8.5h5", "M9.5 12h5", "M9.5 15.5h3.2"],
    aviso: ["M12 4.8l8 14.2H4L12 4.8z", "M12 10v4", "M12 16.5h.01"],
    comprobado: ["M6 12.5l3.2 3.2L18 8"],
    base: ["M5 8c0-1.7 3.1-3 7-3s7 1.3 7 3-3.1 3-7 3-7-1.3-7-3z", "M5 8v8c0 1.7 3.1 3 7 3s7-1.3 7-3V8"],
    enlace: ["M9 12h6", "M8 9H7a3 3 0 0 0 0 6h1", "M16 9h1a3 3 0 0 1 0 6h-1"],
    usuario: ["M12 12a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.4z", "M6.2 19.2a5.8 5.8 0 0 1 11.6 0"],
    asistente: ["M8 8.5h8v7H8z", "M10 8.5V7h4v1.5", "M9 18.5h6", "M12 15.5v3"],
    aislamiento: ["M7 11V8.5a5 5 0 0 1 10 0V11", "M6.5 11h11v8h-11z"],
    info: ["M12 4.5a7.5 7.5 0 1 0 0 15 7.5 7.5 0 0 0 0-15z", "M12 11v5", "M12 8h.01"],
    contrato: ["M7 4.5h7l3 3V19.5H7z", "M14 4.5V8h3.5"],
    embedding: ["M4 12h16", "M8 8l-4 4 4 4", "M16 8l4 4-4 4"],
    postgres: ["M6 8c0-1.8 2.7-3.2 6-3.2s6 1.4 6 3.2-2.7 3.2-6 3.2S6 9.8 6 8z", "M6 8v8c0 1.8 2.7 3.2 6 3.2s6-1.4 6-3.2V8"],
    contexto: ["M7 5h10v14H7z", "M9.5 9h5", "M9.5 12.5h5", "M9.5 16h3"],
    gemini: ["M12 5l1.5 4.2L18 11l-4.5 1.5L12 17l-1.5-4.5L6 11l4.5-1.8L12 5z"],
    validar: ["M6 12.5l3.2 3.2L18 8"],
    metrica: ["M5 17V7", "M5 17h14", "M8 14l3-4 2.5 2.5L18 8"]
  };

  function crear(etiqueta, clase, texto) {
    const nodo = document.createElement(etiqueta);
    if (clase) {
      nodo.className = clase;
    }
    if (texto !== undefined) {
      nodo.textContent = texto;
    }
    return nodo;
  }

  function limpiar(nodo) {
    nodo.replaceChildren();
  }

  function icono(nombre) {
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    svg.classList.add("icono");
    (TRAZOS[nombre] || TRAZOS.documento).forEach(function (dibujo) {
      const trazo = document.createElementNS(NS, "path");
      trazo.setAttribute("d", dibujo);
      trazo.setAttribute("fill", "none");
      trazo.setAttribute("stroke", "currentColor");
      trazo.setAttribute("stroke-width", "1.75");
      trazo.setAttribute("stroke-linecap", "round");
      trazo.setAttribute("stroke-linejoin", "round");
      svg.append(trazo);
    });
    return svg;
  }

  function anunciar(texto) {
    const region = document.getElementById("region-estado");
    if (region) {
      region.textContent = texto;
    }
  }

  function formatearDuracion(valor) {
    return contratos.formatearDuracion(valor);
  }

  function formatearPaginas(inicio, fin, total) {
    if (inicio === null || inicio === undefined) {
      if (fin === null || fin === undefined) {
        return total === null || total === undefined ? "Sin páginas" : "Documento de " + total + " páginas; fragmento sin intervalo";
      }
    }
    if (inicio !== null && inicio !== undefined && fin !== null && fin !== undefined) {
      return inicio === fin ? "Página " + inicio : "Páginas " + inicio + "–" + fin;
    }
    if (inicio !== null && inicio !== undefined) {
      return "Desde la página " + inicio;
    }
    return "Hasta la página " + fin;
  }

  function mensajeError(error) {
    if (!error || error.message === "invalida") {
      return "La respuesta del servidor no es válida.";
    }
    if (error.name === "AbortError") {
      return "Operación cancelada.";
    }
    if (error.causa === "conexion") {
      return "No se pudo conectar con el servidor local.";
    }
    if (typeof error.detalle === "string" && error.detalle && error.detalle.length <= 240 && !/[A-Za-z0-9+/=]{40,}/.test(error.detalle)) {
      return error.detalle;
    }
    if (typeof error.estado === "number") {
      return "La petición fue rechazada con el estado " + error.estado + ".";
    }
    return "No se pudo completar la operación.";
  }

  async function solicitar(url, opciones, signal) {
    let respuesta;
    try {
      respuesta = await fetch(url, {
        method: (opciones && opciones.method) || "GET",
        headers: Object.assign({ Accept: "application/json" }, (opciones && opciones.headers) || {}),
        body: opciones && opciones.body,
        cache: "no-store",
        credentials: "same-origin",
        signal: signal
      });
    } catch (error) {
      if (error && error.name === "AbortError") {
        throw error;
      }
      const fallo = new Error("conexion");
      fallo.causa = "conexion";
      throw fallo;
    }
    const textoPlano = await respuesta.text();
    let datos = null;
    if (textoPlano) {
      try {
        datos = JSON.parse(textoPlano);
      } catch (error) {
        datos = null;
      }
    }
    if (!respuesta.ok) {
      const fallo = new Error("http");
      fallo.estado = respuesta.status;
      fallo.detalle = contratos.esObjeto(datos) && typeof datos.detalle === "string" ? datos.detalle : "";
      fallo.datos = contratos.esObjeto(datos) ? datos : null;
      throw fallo;
    }
    if (!contratos.esObjeto(datos)) {
      throw new Error("invalida");
    }
    return datos;
  }

  function crearEstado() {
    return {
      epoca: 0,
      empresaId: null,
      empresas: [],
      topK: 3,
      topKRecuperacion: 3,
      seccion: "chat",
      historiales: { 1: [], 2: [], 3: [] },
      ejecuciones: { 1: [], 2: [], 3: [] },
      ejecucionActiva: {},
      motorPipeline: "crag",
      ejecucionPorMotor: { 1: {}, 2: {}, 3: {} },
      diagnosticoRecuperacionAbierto: false,
      secuencia: 0,
      catalogos: {},
      detalles: {},
      estadisticas: {},
      documentoActivo: {},
      fragmentoDestacado: {},
      evaluaciones: {},
      vistaTexto: "original",
      filtros: { texto: "", formato: "todos", categoria: "todas" },
      controladores: new Set(),
      salud: null
    };
  }

  function registrar(estado, controlador) {
    estado.controladores.add(controlador);
    return controlador;
  }

  function liberar(estado, controlador) {
    estado.controladores.delete(controlador);
  }

  function cancelarPendientes(estado) {
    estado.controladores.forEach(function (controlador) {
      controlador.abort();
    });
    estado.controladores.clear();
  }

  function cambiarEmpresa(estado, empresaId) {
    estado.epoca += 1;
    estado.empresaId = empresaId;
    cancelarPendientes(estado);
    if (raiz.FragmentosRAG) {
      raiz.FragmentosRAG.cerrarPreview(false);
    }
  }

  function vigente(estado, marca, empresaId) {
    return marca === estado.epoca && estado.empresaId === empresaId;
  }

  function sincronizarTema(boton) {
    const claro = document.documentElement.dataset.theme === "light";
    boton.replaceChildren(icono(claro ? "luna" : "sol"), crear("span", "", claro ? "Modo oscuro" : "Modo claro"));
    boton.setAttribute("aria-pressed", claro ? "false" : "true");
  }

  function alternarTema(boton) {
    const siguiente = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = siguiente;
    try {
      localStorage.setItem(CLAVE_TEMA, siguiente);
    } catch (error) {
      anunciar("No se pudo guardar la preferencia visual.");
    }
    sincronizarTema(boton);
  }

  function ocupacion(tokens, limite) {
    if (!Number.isInteger(tokens) || !Number.isInteger(limite) || limite <= 0) {
      return null;
    }
    return Math.max(0, Math.min(100, (tokens / limite) * 100));
  }

  function cronometro(nodo) {
    const inicio = performance.now();
    nodo.textContent = "0 s";
    const id = window.setInterval(function () {
      nodo.textContent = Math.floor((performance.now() - inicio) / 1000) + " s";
    }, 250);
    return function () {
      window.clearInterval(id);
    };
  }

  function segmento(opciones, valorInicial, alCambiar, etiqueta) {
    const grupo = crear("div", "segmento");
    grupo.setAttribute("role", "radiogroup");
    grupo.setAttribute("aria-label", etiqueta);
    function marcar(valor) {
      Array.from(grupo.children).forEach(function (boton) {
        boton.setAttribute("aria-checked", boton.dataset.valor === String(valor) ? "true" : "false");
      });
    }
    opciones.forEach(function (opcion) {
      const boton = crear("button", "segmento-opcion", opcion.texto);
      boton.type = "button";
      boton.dataset.valor = String(opcion.valor);
      boton.setAttribute("role", "radio");
      boton.addEventListener("click", function () {
        marcar(opcion.valor);
        alCambiar(opcion.valor);
      });
      grupo.append(boton);
    });
    marcar(valorInicial);
    return grupo;
  }

  function graficoBarras(filas, titulo, escala) {
    const figura = crear("figure", "grafico");
    figura.append(crear("figcaption", "", titulo));
    if (!filas.length) {
      figura.append(crear("p", "nota", "Sin datos para esta distribución."));
      return figura;
    }
    const maximo = Math.max.apply(null, filas.map(function (fila) { return fila.valor; }).concat([1]));
    filas.forEach(function (fila) {
      const item = crear("div", "grafico-fila");
      const etiqueta = crear("span", "grafico-etiqueta", fila.etiqueta);
      etiqueta.title = fila.clave || fila.etiqueta;
      const pista = crear("div", "barra");
      pista.setAttribute("role", "img");
      pista.setAttribute("aria-label", fila.etiqueta + ": " + fila.valor + ". " + escala);
      const tramo = document.createElement("span");
      tramo.style.width = ((fila.valor / maximo) * 100) + "%";
      pista.append(tramo);
      item.append(etiqueta, pista, crear("strong", "grafico-valor", String(fila.valor)));
      figura.append(item);
    });
    figura.append(crear("p", "nota", escala));
    return figura;
  }

  function barraTokens(etiqueta, usados, limite) {
    const bloque = crear("div", "token");
    const porcentaje = ocupacion(usados, limite);
    const valor = Number.isInteger(limite) ? usados + " / " + limite + " tokens" : String(usados) + " tokens";
    bloque.append(crear("span", "", etiqueta), crear("strong", "", valor));
    if (porcentaje !== null) {
      const pista = crear("div", "barra");
      pista.setAttribute("role", "img");
      pista.setAttribute("aria-label", etiqueta + " " + valor);
      const tramo = document.createElement("span");
      tramo.style.width = porcentaje + "%";
      pista.append(tramo);
      bloque.append(pista);
    }
    return bloque;
  }

  function iconoFormato(formato) {
    const normalizado = String(formato || "").toLowerCase();
    if (normalizado === "pdf") {
      return icono("pdf");
    }
    if (normalizado === "markdown" || normalizado === "txt") {
      return icono("texto");
    }
    return icono("documento");
  }

  function etiquetaVisible(clave) {
    return String(clave || "").replaceAll("_", " ");
  }

  function estadoProceso(texto) {
    const nodo = crear("p", "cargando");
    nodo.append(icono("flujo"), crear("span", "", texto + " Tiempo del navegador: "));
    const reloj = crear("strong", "");
    nodo.append(reloj);
    return { nodo: nodo, reloj: reloj };
  }

  raiz.NucleoRAG = {
    CLAVE_TEMA: CLAVE_TEMA,
    crear: crear,
    limpiar: limpiar,
    icono: icono,
    anunciar: anunciar,
    formatearSegundos: formatearDuracion,
    formatearDuracion: formatearDuracion,
    formatearPaginas: formatearPaginas,
    mensajeError: mensajeError,
    solicitar: solicitar,
    crearEstado: crearEstado,
    registrar: registrar,
    liberar: liberar,
    cancelarPendientes: cancelarPendientes,
    cambiarEmpresa: cambiarEmpresa,
    vigente: vigente,
    sincronizarTema: sincronizarTema,
    alternarTema: alternarTema,
    ocupacion: ocupacion,
    cronometro: cronometro,
    segmento: segmento,
    graficoBarras: graficoBarras,
    barraTokens: barraTokens,
    iconoFormato: iconoFormato,
    etiquetaVisible: etiquetaVisible,
    estadoProceso: estadoProceso
  };
})(typeof globalThis !== "undefined" ? globalThis : this);
