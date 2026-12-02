"use strict";

(function (raiz) {
  const contratos = raiz.ContratosRAG;
  const nucleo = raiz.NucleoRAG;
  const fragmentos = raiz.FragmentosRAG;

  function rango(dato) {
    if (!dato || dato.minimo === null || dato.maximo === null || dato.media === null) {
      return "sin valores";
    }
    return dato.minimo + "–" + dato.maximo + " (media " + dato.media.toFixed(1) + ")";
  }

  function montar(raizNodo, estado) {
    nucleo.limpiar(raizNodo);
    const titulo = nucleo.crear("h2", "", "Base de conocimiento");
    titulo.id = "titulo-conocimiento";
    const ficha = nucleo.crear("div", "ficha-tecnica");
    raizNodo.append(nucleo.crear("div", "encabezado-seccion", ""), nucleo.crear("div", "indicadores"), ficha, nucleo.crear("div", "conocimiento"));
    raizNodo.querySelector(".encabezado-seccion").append(nucleo.crear("div", "", ""), nucleo.crear("p", "nota", "Cifras y documentos limitados a la empresa seleccionada."));
    raizNodo.querySelector(".encabezado-seccion div").append(titulo, nucleo.crear("p", "intro-texto", "Explora los documentos, las categorías y los fragmentos visibles para la empresa seleccionada."));
    const indicadores = raizNodo.querySelector(".indicadores");
    const rejilla = raizNodo.querySelector(".conocimiento");
    const listaPanel = nucleo.crear("div", "panel");
    const busqueda = nucleo.crear("div", "busqueda");
    const campo = document.createElement("input");
    campo.type = "search";
    campo.placeholder = "Buscar título, categoría o formato";
    campo.setAttribute("aria-label", "Filtrar documentos cargados");
    busqueda.append(nucleo.icono("buscar"), campo);
    const filtros = nucleo.crear("div", "filtros");
    const formato = document.createElement("select");
    formato.setAttribute("aria-label", "Filtrar por formato");
    [["todos", "Todos"], ["pdf", "PDF"], ["markdown", "Markdown"], ["txt", "TXT"]].forEach(function (par) {
      const opcion = document.createElement("option");
      opcion.value = par[0];
      opcion.textContent = par[1];
      formato.append(opcion);
    });
    const categoria = document.createElement("select");
    categoria.setAttribute("aria-label", "Filtrar por categoría");
    const lista = nucleo.crear("div", "lista");
    const graficos = nucleo.crear("div", "");
    filtros.append(formato, categoria);
    listaPanel.append(nucleo.crear("h3", "", "Documentos"), busqueda, filtros, lista, graficos);
    const detalle = nucleo.crear("div", "panel");
    detalle.append(nucleo.crear("p", "vacio", "Selecciona un documento para ver sus fragmentos."));
    rejilla.append(listaPanel, detalle);

    campo.addEventListener("input", function () {
      estado.filtros.texto = campo.value.trim().toLocaleLowerCase("es");
      pintarLista();
    });
    formato.addEventListener("change", function () {
      estado.filtros.formato = formato.value;
      pintarLista();
    });
    categoria.addEventListener("change", function () {
      estado.filtros.categoria = categoria.value;
      pintarLista();
    });

    function documentos() {
      const datos = estado.catalogos[estado.empresaId];
      return datos ? datos.documentos : [];
    }

    function visibles() {
      return documentos().filter(function (documento) {
        const texto = (documento.titulo + " " + documento.categoria + " " + documento.formato).toLocaleLowerCase("es");
        const formatoOk = estado.filtros.formato === "todos" || String(documento.formato).toLowerCase() === estado.filtros.formato;
        const categoriaOk = estado.filtros.categoria === "todas" || documento.categoria === estado.filtros.categoria;
        return texto.includes(estado.filtros.texto) && formatoOk && categoriaOk;
      });
    }

    function pintarCategorias() {
      const actual = estado.filtros.categoria;
      nucleo.limpiar(categoria);
      const todas = document.createElement("option");
      todas.value = "todas";
      todas.textContent = "Todas las categorías";
      categoria.append(todas);
      Array.from(new Set(documentos().map(function (documento) { return documento.categoria; }))).sort().forEach(function (clave) {
        const opcion = document.createElement("option");
        opcion.value = clave;
        opcion.textContent = nucleo.etiquetaVisible(clave);
        categoria.append(opcion);
      });
      categoria.value = Array.from(categoria.options).some(function (opcion) { return opcion.value === actual; }) ? actual : "todas";
      estado.filtros.categoria = categoria.value;
    }

    function pintarLista() {
      nucleo.limpiar(lista);
      if (!estado.catalogos[estado.empresaId]) {
        lista.append(nucleo.crear("p", "cargando", "Cargando documentos…"));
        return;
      }
      const filas = visibles();
      if (!filas.length) {
        lista.append(nucleo.crear("p", "vacio", "Ningún documento coincide con los filtros."));
        return;
      }
      filas.forEach(function (documento) {
        const boton = nucleo.crear("button", "documento" + (estado.documentoActivo[estado.empresaId] === documento.documento_id ? " activo" : ""));
        boton.type = "button";
        boton.append(nucleo.iconoFormato(documento.formato));
        const texto = nucleo.crear("span", "documento-texto");
        texto.append(
          nucleo.crear("strong", "documento-titulo", documento.titulo),
          nucleo.crear("span", "meta", "v" + documento.version + " · " + documento.fragmentos + " fragmentos · " + contratos.etiquetaOrigen(documento.origen))
        );
        boton.append(texto);
        boton.addEventListener("click", function () { cargarDetalle(documento.documento_id); });
        lista.append(boton);
      });
    }

    function pintarIndicadores(datos) {
      nucleo.limpiar(indicadores);
      nucleo.limpiar(graficos);
      nucleo.limpiar(ficha);
      if (!datos) {
        return;
      }
      [["Documentos", datos.documentos], ["Fragmentos", datos.fragmentos], ["Dimensiones", datos.dimensiones_embedding], ["Tokens máximos", datos.contrato_vectorial.longitud_maxima]].forEach(function (par) {
        const dato = nucleo.crear("div", "dato dato-principal");
        dato.append(nucleo.crear("span", "", par[0]), nucleo.crear("strong", "", String(par[1])));
        indicadores.append(dato);
      });
      const contrato = datos.contrato_vectorial;
      nucleo.limpiar(ficha);
      ficha.append(
        nucleo.crear("p", "meta", "Modelo de embeddings: " + contrato.modelo),
        nucleo.crear("p", "meta", "Contrato " + contrato.revision + " · " + contrato.tipo_datos + " · normalización " + contrato.normalizacion),
        nucleo.crear("p", "meta", "Tokens de texto " + rango(datos.tokens_texto) + " · embedding " + rango(datos.tokens_embedding) + " · solapamiento " + rango(datos.tokens_solapamiento))
      );
      graficos.append(
        nucleo.graficoBarras(datos.por_formato.map(function (fila) {
          return { clave: fila.clave, etiqueta: nucleo.etiquetaVisible(fila.clave), valor: fila.documentos };
        }), "Documentos por formato", "Escala: número de documentos devuelto por la API."),
        nucleo.graficoBarras(datos.por_categoria.map(function (fila) {
          return { clave: fila.clave, etiqueta: nucleo.etiquetaVisible(fila.clave), valor: fila.documentos };
        }), "Documentos por categoría", "Escala: número de documentos devuelto por la API.")
      );
      const tokens = nucleo.crear("div", "token-panel");
      tokens.append(
        nucleo.crear("h4", "", "Tokens"),
        nucleo.crear("p", "nota", "Texto " + rango(datos.tokens_texto) + " · Embedding " + rango(datos.tokens_embedding) + " · Solapamiento " + rango(datos.tokens_solapamiento))
      );
      const tecnico = document.createElement("details");
      tecnico.className = "tecnico";
      const sumario = document.createElement("summary");
      sumario.textContent = "Contrato vectorial";
      const cuerpo = nucleo.crear("div", "contrato");
      [
        ["Modelo", contrato.modelo],
        ["Revisión", contrato.revision],
        ["Longitud máxima en tokens", String(contrato.longitud_maxima)],
        ["Tipo de datos", contrato.tipo_datos],
        ["Normalización", contrato.normalizacion]
      ].forEach(function (par) {
        cuerpo.append(nucleo.crear("span", "meta", par[0]), nucleo.crear("strong", "", par[1]));
      });
      tecnico.append(sumario, cuerpo);
      graficos.append(tokens, tecnico);
    }

    function pintarDetalle(datos) {
      nucleo.limpiar(detalle);
      detalle.append(
        nucleo.crear("h3", "", datos.titulo),
        nucleo.crear("p", "meta", nucleo.etiquetaVisible(datos.categoria) + " · " + datos.formato + " · versión " + datos.version + " · " + datos.fragmentos.length + " fragmentos"),
        nucleo.crear("p", "meta", datos.numero_paginas === null ? "Número de páginas no disponible" : datos.numero_paginas + " páginas"),
        nucleo.crear("p", "nota", "Origen: " + contratos.etiquetaOrigen(datos.origen) + " (" + datos.origen + ")")
      );
      detalle.append(nucleo.segmento([
        { valor: "original", texto: "Original" },
        { valor: "embedding", texto: "Contextual" }
      ], estado.vistaTexto, function (valor) {
        estado.vistaTexto = valor;
        pintarDetalle(datos);
      }, "Texto del fragmento"));
      const limite = estado.estadisticas[estado.empresaId] && estado.estadisticas[estado.empresaId].contrato_vectorial.longitud_maxima;
      const listaFragmentos = nucleo.crear("div", "lista-fragmentos");
      datos.fragmentos.forEach(function (fragmento) {
        const texto = estado.vistaTexto === "embedding" ? fragmento.texto_embedding : fragmento.texto;
        const ficha = fragmentos.crear(fragmentos.desdeApi(Object.assign({}, fragmento, { texto: texto, titulo: datos.titulo }), {
          destacado: estado.fragmentoDestacado[estado.empresaId] === datos.documento_id + ":" + fragmento.numero,
          insignia: estado.vistaTexto === "embedding" ? "Texto contextual" : "Texto original",
          similitud: undefined
        }));
        const tokens = nucleo.crear("div", "token-panel");
        tokens.append(
          nucleo.barraTokens("Texto", fragmento.tokens_texto, limite),
          nucleo.barraTokens("Embedding", fragmento.tokens_embedding, limite),
          nucleo.barraTokens("Solapamiento", fragmento.tokens_solapamiento, limite)
        );
        ficha.querySelector(".fragmento-cuerpo").append(tokens);
        listaFragmentos.append(ficha);
      });
      detalle.append(listaFragmentos);
      const destacado = detalle.querySelector(".destacado");
      if (destacado) {
        destacado.scrollIntoView({ block: "nearest" });
      }
    }

    async function cargarDetalle(documentoId) {
      const empresaId = estado.empresaId;
      const marca = estado.epoca;
      estado.documentoActivo[empresaId] = documentoId;
      pintarLista();
      detalle.replaceChildren(nucleo.crear("p", "cargando", "Cargando documento…"));
      const control = nucleo.registrar(estado, new AbortController());
      try {
        const datos = await nucleo.solicitar("/api/documentos/" + encodeURIComponent(documentoId) + "?empresa_id=" + empresaId, {}, control.signal);
        if (!nucleo.vigente(estado, marca, empresaId)) {
          return;
        }
        if (!contratos.detallePropio(datos, empresaId, documentoId)) {
          detalle.replaceChildren(nucleo.crear("p", "error", "La respuesta del servidor no es válida."));
          return;
        }
        estado.detalles[empresaId + ":" + documentoId] = datos;
        pintarDetalle(datos);
      } catch (fallo) {
        if (fallo && fallo.name !== "AbortError" && nucleo.vigente(estado, marca, empresaId)) {
          detalle.replaceChildren(nucleo.crear("p", "error", nucleo.mensajeError(fallo)));
        }
      } finally {
        nucleo.liberar(estado, control);
      }
    }

    async function cargar() {
      const empresaId = estado.empresaId;
      const marca = estado.epoca;
      if (!contratos.empresaAdmitida(empresaId)) {
        return;
      }
      pintarLista();
      const control = nucleo.registrar(estado, new AbortController());
      try {
        const catalogo = await nucleo.solicitar("/api/documentos?empresa_id=" + empresaId, {}, control.signal);
        const cifras = await nucleo.solicitar("/api/estadisticas?empresa_id=" + empresaId, {}, control.signal);
        if (!nucleo.vigente(estado, marca, empresaId)) {
          return;
        }
        if (!contratos.catalogoPropio(catalogo, empresaId) || !contratos.estadisticasPropias(cifras, empresaId)) {
          lista.replaceChildren(nucleo.crear("p", "error", "La respuesta del servidor no es válida."));
          return;
        }
        estado.catalogos[empresaId] = catalogo;
        estado.estadisticas[empresaId] = cifras;
        pintarCategorias();
        pintarLista();
        pintarIndicadores(cifras);
        const activo = estado.documentoActivo[empresaId];
        if (activo && catalogo.documentos.some(function (documento) { return documento.documento_id === activo; })) {
          cargarDetalle(activo);
        }
      } catch (fallo) {
        if (fallo && fallo.name !== "AbortError" && nucleo.vigente(estado, marca, empresaId)) {
          lista.replaceChildren(nucleo.crear("p", "error", nucleo.mensajeError(fallo)));
        }
      } finally {
        nucleo.liberar(estado, control);
      }
    }

    return { cargar: cargar, abrir: cargarDetalle };
  }

  raiz.CatalogoRAG = { montar: montar };
})(typeof globalThis !== "undefined" ? globalThis : this);
