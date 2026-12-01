"use strict";

(function (raiz) {
  const contratos = raiz.ContratosRAG;
  const nucleo = raiz.NucleoRAG;
  let anclaActual = null;
  let cierrePendiente = null;
  const RETARDO_CIERRE_MS = 300;

  function panel() {
    let nodo = document.getElementById("vista-previa");
    if (!nodo) {
      nodo = nucleo.crear("div", "vista-previa");
      nodo.id = "vista-previa";
      nodo.hidden = true;
      nodo.tabIndex = 0;
      nodo.setAttribute("role", "region");
      nodo.setAttribute("aria-label", "Vista previa del fragmento");
      nodo.addEventListener("mouseenter", cancelarCierre);
      nodo.addEventListener("mouseleave", function () { programarCierre(false); });
      nodo.addEventListener("focusin", cancelarCierre);
      nodo.addEventListener("focusout", function (evento) {
        if (!contieneFoco(evento.relatedTarget)) {
          programarCierre(false);
        }
      });
      document.body.append(nodo);
    }
    return nodo;
  }

  function cancelarCierre() {
    if (cierrePendiente !== null) {
      window.clearTimeout(cierrePendiente);
      cierrePendiente = null;
    }
  }

  function contieneFoco(destino) {
    const nodo = document.getElementById("vista-previa");
    return Boolean(destino && ((anclaActual && anclaActual.contains(destino)) || (nodo && nodo.contains(destino))));
  }

  function programarCierre(devolverFoco) {
    cancelarCierre();
    cierrePendiente = window.setTimeout(function () {
      cierrePendiente = null;
      if (contieneFoco(document.activeElement)) {
        return;
      }
      cerrarPreview(devolverFoco);
    }, RETARDO_CIERRE_MS);
  }

  function cerrarPreview(devolverFoco) {
    cancelarCierre();
    const nodo = document.getElementById("vista-previa");
    const destino = devolverFoco && anclaActual ? anclaActual.querySelector(".fragmento-expandir") : null;
    if (nodo) {
      nodo.hidden = true;
      nucleo.limpiar(nodo);
    }
    anclaActual = null;
    if (destino) {
      destino.focus();
    }
  }

  function colocar(ancla, nodo) {
    const recta = ancla.getBoundingClientRect();
    const ancho = Math.min(420, window.innerWidth - 16);
    let izquierda = Math.min(Math.max(8, recta.left), window.innerWidth - ancho - 8);
    let arriba = recta.bottom + 8;
    const alto = Math.min(260, window.innerHeight - 16);
    if (arriba + alto > window.innerHeight - 8) {
      arriba = Math.max(8, recta.top - alto - 8);
    }
    nodo.style.left = izquierda + "px";
    nodo.style.top = arriba + "px";
    nodo.style.width = ancho + "px";
    nodo.style.maxHeight = alto + "px";
    nodo.style.overflowY = "auto";
    nodo.style.overflowX = "hidden";
  }

  function mostrarPreview(ancla, datos) {
    if (!ancla.isConnected || ancla.classList.contains("abierto")) {
      return;
    }
    cancelarCierre();
    const nodo = panel();
    nucleo.limpiar(nodo);
    nodo.append(
      nucleo.crear("p", "vista-previa-titulo", datos.titulo),
      nucleo.crear("p", "meta", "Fragmento " + datos.numero + " · " + (datos.seccion || "Sin sección")),
      nucleo.crear("p", "meta", nucleo.formatearPaginas(datos.paginaInicio, datos.paginaFin, datos.numeroPaginas)),
      nucleo.crear("p", "texto-largo", datos.texto || "")
    );
    nodo.hidden = false;
    colocar(ancla, nodo);
    anclaActual = ancla;
  }

  function crear(datos) {
    const articulo = nucleo.crear("article", "fragmento" + (datos.destacado ? " destacado" : "") + (datos.citado ? " citado" : ""));
    articulo.tabIndex = 0;
    if (datos.clave) {
      articulo.dataset.clave = datos.clave;
    }
    const cabecera = nucleo.crear("header", "fragmento-cabecera");
    const identidad = nucleo.crear("div", "fragmento-identidad");
    identidad.append(nucleo.crear("strong", "fragmento-titulo", datos.titulo || "Documento"));
    const meta = nucleo.crear("p", "meta");
    meta.append(document.createTextNode("Fragmento " + datos.numero));
    if (datos.seccion) {
      meta.append(document.createTextNode(" · " + datos.seccion));
    }
    meta.append(document.createTextNode(" · " + nucleo.formatearPaginas(datos.paginaInicio, datos.paginaFin, datos.numeroPaginas)));
    identidad.append(meta);
    const etiqueta = datos.citado ? "Fuente citada" : (datos.insignia || "Fragmento recuperado");
    identidad.append(nucleo.crear("p", "insignia", etiqueta));
    const lado = nucleo.crear("div", "fragmento-lado");
    if (typeof datos.similitud === "number") {
      const similitud = nucleo.crear("span", "similitud", datos.similitud.toFixed(4));
      similitud.title = "Similitud coseno. No es un porcentaje de confianza.";
      lado.append(similitud);
    }
    const boton = nucleo.crear("button", "fragmento-expandir");
    boton.type = "button";
    boton.setAttribute("aria-expanded", "false");
    boton.setAttribute("aria-label", "Expandir fragmento " + datos.numero + " de " + (datos.titulo || "documento"));
    boton.append(nucleo.icono("chevron"));
    lado.append(boton);
    cabecera.append(identidad, lado);
    const linea = nucleo.crear("p", "fragmento-linea", datos.texto || "");
    const cuerpo = nucleo.crear("div", "fragmento-cuerpo");
    cuerpo.hidden = true;
    cuerpo.append(nucleo.crear("p", "texto-largo", datos.texto || ""));
    if (Array.isArray(datos.metadatos)) {
      const lista = nucleo.crear("dl", "metadatos");
      datos.metadatos.forEach(function (par) {
        if (!par || par.valor === null || par.valor === undefined || par.valor === "") {
          return;
        }
        lista.append(nucleo.crear("dt", "", par.etiqueta), nucleo.crear("dd", "", String(par.valor)));
      });
      if (lista.childElementCount) {
        cuerpo.append(lista);
      }
    }
    if (datos.chunkId) {
      const fila = nucleo.crear("div", "chunk");
      const corto = nucleo.crear("code", "chunk-corto", contratos.abreviarIdentificador(datos.chunkId));
      const completo = nucleo.crear("code", "chunk-completo", datos.chunkId);
      completo.hidden = true;
      const ver = nucleo.crear("button", "boton-texto", "Ver identificador");
      ver.type = "button";
      ver.setAttribute("aria-expanded", "false");
      ver.addEventListener("click", function (evento) {
        evento.stopPropagation();
        const visible = completo.hidden;
        completo.hidden = !visible;
        corto.hidden = visible;
        ver.textContent = visible ? "Ocultar identificador" : "Ver identificador";
        ver.setAttribute("aria-expanded", visible ? "true" : "false");
      });
      const copiar = nucleo.crear("button", "boton-texto", "Copiar");
      copiar.type = "button";
      copiar.addEventListener("click", function (evento) {
        evento.stopPropagation();
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(datos.chunkId).then(function () {
            nucleo.anunciar("Identificador copiado.");
          }).catch(function () {
            nucleo.anunciar("No se pudo copiar el identificador.");
          });
        }
      });
      fila.append(corto, completo, ver, copiar);
      cuerpo.append(fila);
    }
    if (typeof datos.onAbrir === "function") {
      const abrir = nucleo.crear("button", "boton-texto", "Abrir en la base de conocimiento");
      abrir.type = "button";
      abrir.addEventListener("click", function (evento) {
        evento.stopPropagation();
        datos.onAbrir(datos);
      });
      cuerpo.append(abrir);
    }
    let abierto = false;
    function aplicar(siguiente) {
      abierto = siguiente;
      articulo.classList.toggle("abierto", abierto);
      boton.setAttribute("aria-expanded", abierto ? "true" : "false");
      boton.setAttribute("aria-label", (abierto ? "Contraer" : "Expandir") + " fragmento " + datos.numero);
      cuerpo.hidden = !abierto;
      if (abierto) {
        cerrarPreview(false);
      }
    }
    function alternar(evento) {
      if (evento) {
        evento.stopPropagation();
      }
      aplicar(contratos.alternarExpansion(abierto));
    }
    boton.addEventListener("click", alternar);
    articulo.addEventListener("click", function (evento) {
      if (evento.target.closest("button, a, input, textarea")) {
        return;
      }
      alternar();
    });
    articulo.addEventListener("keydown", function (evento) {
      if ((evento.key === "Enter" || evento.key === " ") && evento.target === articulo) {
        evento.preventDefault();
        alternar();
      }
    });
    articulo.addEventListener("mouseenter", function () { mostrarPreview(articulo, datos); });
    articulo.addEventListener("mouseleave", function () { programarCierre(false); });
    articulo.addEventListener("focusin", function () { mostrarPreview(articulo, datos); });
    articulo.addEventListener("focusout", function (evento) {
      if (!contieneFoco(evento.relatedTarget)) {
        programarCierre(false);
      }
    });
    articulo.append(cabecera, linea, cuerpo);
    return articulo;
  }

  document.addEventListener("keydown", function (evento) {
    if (evento.key === "Escape") {
      cerrarPreview(true);
    }
  });
  window.addEventListener("scroll", function (evento) {
    const nodo = document.getElementById("vista-previa");
    if (!nodo || nodo.hidden) {
      return;
    }
    if (evento.target === nodo || nodo.contains(evento.target)) {
      return;
    }
    cerrarPreview(false);
  }, true);
  window.addEventListener("resize", function () {
    const nodo = document.getElementById("vista-previa");
    if (anclaActual && nodo && !nodo.hidden) {
      colocar(anclaActual, nodo);
    }
  });

  function desdeApi(fragmento, extra) {
    const base = {
      titulo: fragmento.titulo,
      numero: fragmento.numero,
      seccion: fragmento.seccion,
      paginaInicio: fragmento.pagina_inicio,
      paginaFin: fragmento.pagina_fin,
      numeroPaginas: fragmento.numero_paginas,
      similitud: fragmento.similitud,
      texto: fragmento.texto || fragmento.texto_embedding,
      chunkId: fragmento.chunk_id,
      clave: (fragmento.documento_id || "") + ":" + fragmento.numero,
      metadatos: [
        { etiqueta: "Versión", valor: fragmento.version },
        { etiqueta: "Categoría", valor: fragmento.categoria },
        { etiqueta: "Formato", valor: fragmento.formato },
        { etiqueta: "Documento", valor: fragmento.documento_id },
        { etiqueta: "Tokens de texto", valor: fragmento.tokens_texto },
        { etiqueta: "Tokens de embedding", valor: fragmento.tokens_embedding },
        { etiqueta: "Tokens de solapamiento", valor: fragmento.tokens_solapamiento }
      ]
    };
    return Object.assign(base, extra || {});
  }

  raiz.FragmentosRAG = { crear: crear, cerrarPreview: cerrarPreview, desdeApi: desdeApi };
})(typeof globalThis !== "undefined" ? globalThis : this);
