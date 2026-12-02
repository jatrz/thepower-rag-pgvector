"use strict";

(function (raiz) {
  const contratos = raiz.ContratosRAG;
  const nucleo = raiz.NucleoRAG;
  const fragmentos = raiz.FragmentosRAG;

  function enlaceExterno(fuente) {
    const enlace = document.createElement("a");
    enlace.className = "fuente-externa";
    enlace.href = fuente.url;
    enlace.textContent = fuente.titulo || fuente.url;
    enlace.rel = "noopener noreferrer";
    enlace.target = "_blank";
    return enlace;
  }

  function listaExterna(fuentes) {
    const lista = document.createElement("ol");
    lista.className = "citas-externas";
    fuentes.forEach(function (fuente) {
      const item = document.createElement("li");
      item.append(enlaceExterno(fuente));
      lista.append(item);
    });
    return lista;
  }

  function duracionNodo(entrada, nombre) {
    const nodos = entrada.traza && Array.isArray(entrada.traza.nodos) ? entrada.traza.nodos : [];
    const hallado = nodos.find(function (nodo) { return nodo.nombre === nombre && typeof nodo.duracion_s === "number"; });
    return hallado ? hallado.duracion_s : null;
  }

  function tiemposSeparados(entrada) {
    const tiempos = entrada.traza && entrada.traza.tiempos_recuperacion;
    const filas = [];
    if (tiempos && typeof tiempos.embedding_pregunta === "number") {
      filas.push(["Embedding de consulta", nucleo.formatearDuracion(tiempos.embedding_pregunta)]);
    }
    if (tiempos && typeof tiempos.recuperacion_postgresql === "number") {
      filas.push(["Recuperación SQL", nucleo.formatearDuracion(tiempos.recuperacion_postgresql)]);
    }
    const reranking = duracionNodo(entrada, "reranking");
    if (reranking !== null) {
      filas.push(["Reranking", nucleo.formatearDuracion(reranking)]);
    }
    const generar = duracionNodo(entrada, "generar");
    if (generar !== null) {
      filas.push(["Generación", nucleo.formatearDuracion(generar)]);
    }
    return filas;
  }

  function evidencias(entrada, acciones) {
    const seccion = nucleo.crear("section", "evidencias");
    const citas = contratos.clasificarCitas(entrada);
    const cifras = nucleo.crear("div", "resumen-consulta");
    [
      ["Fragmentos recuperados", entrada.fragmentos.length],
      ["Fuentes citadas", citas.totalCitadas],
      ["Fragmentos ajenos", entrada.ajenos],
      ["Top-K utilizado", entrada.topK],
      ["Duración", nucleo.formatearDuracion(entrada.duracion)]
    ].concat(tiemposSeparados(entrada)).forEach(function (par) {
      const dato = nucleo.crear("div", "dato");
      dato.append(nucleo.crear("span", "", par[0]), nucleo.crear("strong", "", String(par[1])));
      cifras.append(dato);
    });
    const internas = nucleo.crear("div", "fuentes-internas");
    internas.append(nucleo.crear("h4", "", "Fuentes internas citadas"));
    internas.append(nucleo.crear("p", "nota", "Citadas: " + citas.internas.length + ". No se cuentan como cita los fragmentos solo recuperados."));
    const rejilla = nucleo.crear("div", "lista-evidencias");
    if (!entrada.fragmentos.length) {
      rejilla.append(nucleo.crear("p", "vacio", "Esta respuesta no recuperó fragmentos internos."));
    }
    let irrelevantes = 0;
    entrada.fragmentos.forEach(function (fragmento) {
      const citado = contratos.esFuenteCitada(fragmento, citas.internas);
      const relevante = contratos.relevanciaDeFragmento(entrada.traza, fragmento);
      if (relevante === false) {
        irrelevantes += 1;
      }
      const tarjeta = fragmentos.crear(fragmentos.desdeApi(fragmento, {
        citado: citado,
        insignia: relevante === false ? "Fragmento irrelevante" : citado ? "Fuente citada" : "Recuperado no citado",
        onAbrir: function () { acciones.abrirDocumento(fragmento.documento_id, fragmento.numero); }
      }));
      tarjeta.classList.add("fuente-interna");
      if (relevante === false) {
        tarjeta.classList.add("irrelevante");
      }
      if (entrada.traza && Array.isArray(entrada.traza.evaluaciones)) {
        tarjeta.append(nucleo.crear("p", "meta", relevante === false ? "Fragmento interno irrelevante. No es una fuente citada." : "Relevancia Gemini: " + contratos.etiquetaRelevancia(relevante) + "."));
      }
      rejilla.append(tarjeta);
    });
    if (irrelevantes) {
      internas.append(nucleo.crear("p", "meta", irrelevantes === 1 ? "1 fragmento interno irrelevante." : irrelevantes + " fragmentos internos irrelevantes."));
    }
    internas.append(rejilla);
    const externas = nucleo.crear("div", "fuentes-externas");
    externas.append(nucleo.crear("h4", "", "Fuentes externas citadas"));
    if (!citas.externasCitadas.length) {
      externas.append(nucleo.crear("p", "vacio", "Esta respuesta no cita fuentes externas."));
    } else {
      externas.append(listaExterna(citas.externasCitadas));
    }
    externas.append(nucleo.crear("h4", "", "Resultados recuperados no citados"));
    if (!citas.externasNoCitadas.length) {
      externas.append(nucleo.crear("p", "nota", "No hay resultados externos recuperados sin citar."));
    } else {
      externas.append(nucleo.crear("p", "nota", "Estos resultados no se contabilizan como citas."));
      externas.append(listaExterna(citas.externasNoCitadas));
    }
    seccion.append(cifras, internas, externas);
    return seccion;
  }

  function citaCompacta(fuente, entrada, acciones) {
    const chip = nucleo.crear("button", "cita");
    chip.type = "button";
    chip.append(
      nucleo.crear("span", "", fuente.titulo || fuente.documento_id || "Fuente"),
      nucleo.crear("span", "meta", "Fragmento " + fuente.numero + (fuente.seccion ? " · " + fuente.seccion : ""))
    );
    chip.addEventListener("click", function () {
      if (typeof acciones.verEvidencia === "function") {
        acciones.verEvidencia(entrada);
      }
      const clave = (fuente.documento_id || "") + ":" + fuente.numero;
      const selector = window.CSS && CSS.escape ? CSS.escape(clave) : clave;
      const panelNodo = document.getElementById("panel-evidencias");
      const tarjeta = panelNodo ? panelNodo.querySelector('[data-clave="' + selector + '"]') : null;
      if (tarjeta) {
        tarjeta.scrollIntoView({ block: "nearest" });
        if (!tarjeta.classList.contains("abierto")) {
          tarjeta.click();
        }
        return;
      }
      acciones.abrirDocumento(fuente.documento_id, fuente.numero);
    });
    return chip;
  }

  function mensaje(entrada, acciones) {
    const articulo = nucleo.crear("article", "mensaje " + entrada.rol);
    const avatar = nucleo.crear("span", "avatar");
    avatar.append(nucleo.icono(entrada.rol === "usuario" ? "usuario" : "asistente"));
    const cuerpo = nucleo.crear("div", "mensaje-cuerpo");
    cuerpo.append(nucleo.crear("p", "etiqueta", entrada.rol === "usuario" ? "Pregunta" : "Respuesta"));
    cuerpo.append(nucleo.crear("p", "texto-largo", entrada.texto));
    if (entrada.rol === "asistente" && entrada.texto === contratos.SIN_INFORMACION) {
      cuerpo.append(nucleo.crear("p", "nota", "No se atribuyen fuentes cuando no hay información recuperable."));
    }
    if (entrada.traza && entrada.traza.errores && entrada.traza.errores.length) {
      cuerpo.append(nucleo.crear("p", "error", "Error de ejecución: " + entrada.traza.errores.join(", ") + ". No es una abstención silenciosa."));
    } else if (entrada.traza && entrada.traza.abstencion === true) {
      cuerpo.append(nucleo.crear("p", "nota", "Abstención explícita. No se ha inventado una respuesta."));
    }
    if (entrada.traza && entrada.traza.reescritura) {
      const reescritura = entrada.traza.reescritura;
      const textoReescritura = reescritura.estado === "rechazada"
        ? "Reescritura rechazada. La consulta rechazada no se conserva."
        : reescritura.estado === "aceptada" && reescritura.consulta
          ? "Consulta reescrita: " + reescritura.consulta
          : reescritura.estado === "no_aplicable"
            ? "Reescritura no aplicable al RAG básico."
            : "Reescritura no ejecutada.";
      cuerpo.append(nucleo.crear("p", "nota", textoReescritura));
    }
    const citasExternas = contratos.clasificarCitas(entrada).externasCitadas;
    if (citasExternas.length) {
      const lista = document.createElement("ol");
      lista.className = "citas-externas";
      citasExternas.forEach(function (fuente, indice) {
        const item = document.createElement("li");
        item.append(enlaceExterno(fuente));
        item.setAttribute("aria-label", "Fuente externa citada " + (indice + 1));
        lista.append(item);
      });
      cuerpo.append(lista);
    }
    if (entrada.fuentes && entrada.fuentes.length) {
      const citas = nucleo.crear("div", "citas");
      entrada.fuentes.forEach(function (fuente) {
        citas.append(citaCompacta(fuente, entrada, acciones));
      });
      cuerpo.append(citas);
    }
    if (entrada.rol === "asistente") {
      const accionesNodo = nucleo.crear("div", "mensaje-acciones");
      const copiar = nucleo.crear("button", "boton-texto", "Copiar respuesta");
      copiar.type = "button";
      copiar.addEventListener("click", function () {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(entrada.texto).then(function () {
            nucleo.anunciar("Respuesta copiada.");
          }).catch(function () {
            nucleo.anunciar("No se pudo copiar la respuesta.");
          });
        }
      });
      const ver = nucleo.crear("button", "boton-texto", "Ver pipeline");
      ver.type = "button";
      ver.addEventListener("click", function () { acciones.verPipeline(entrada); });
      accionesNodo.append(copiar, ver);
      cuerpo.append(accionesNodo);
    }
    articulo.append(avatar, cuerpo);
    return articulo;
  }

  function montar(raizNodo, estado, acciones) {
    nucleo.limpiar(raizNodo);
    const titulo = nucleo.crear("h2", "", "Chatbot RAG");
    titulo.id = "titulo-chat";
    const intro = nucleo.crear("header", "intro");
    const claim = nucleo.crear("p", "intro-claim", "El conocimiento de tu empresa, a una pregunta de distancia.");
    const complemento = nucleo.crear("p", "intro-texto", "Consulta la documentación corporativa y obtén respuestas fundamentadas en fuentes verificables.");
    intro.append(titulo, claim, complemento);
    const controles = nucleo.crear("div", "controles-chat");
    estado.motor = estado.motor || "crag";
    estado.topK = 4;
    const motor = nucleo.crear("div", "control-motor");
    const selectorMotor = document.createElement("select");
    selectorMotor.setAttribute("aria-label", "Sistema de respuesta");
    [
      ["crag", "Corrective RAG"],
      ["basico", "RAG básico"]
    ].forEach(function (par) {
      const opcion = document.createElement("option");
      opcion.value = par[0];
      opcion.textContent = par[1];
      opcion.selected = estado.motor === par[0];
      selectorMotor.append(opcion);
    });
    const descripcion = nucleo.crear("p", "nota descripcion-topk", "");
    function textoMotor(motor) {
      if (motor === "crag" && estado.reranking === true) {
        return "Corrective RAG recupera 10 candidatos, reordena con un CrossEncoder local y evalúa los 4 seleccionados. Desactivado por defecto.";
      }
      if (motor === "crag") {
        return "Corrective RAG recupera los 4 fragmentos más similares, evalúa su relevancia y puede reescribir la consulta y buscar fuera antes de generar.";
      }
      return "RAG básico recupera los 4 fragmentos más similares y genera. No evalúa relevancia, no reescribe y no busca en Internet.";
    }
    function actualizarMotor() {
      descripcion.textContent = textoMotor(estado.motor);
      controlReranking.hidden = estado.motor !== "crag";
      casilla.disabled = estado.motor !== "crag";
    }
    selectorMotor.addEventListener("change", function () {
      estado.motor = selectorMotor.value;
      estado.topK = 4;
      actualizarMotor();
    });
    motor.append(nucleo.crear("span", "control-etiqueta", "Sistema"), selectorMotor);
    const controlReranking = nucleo.crear("label", "control-reranking");
    const casilla = document.createElement("input");
    casilla.type = "checkbox";
    casilla.checked = estado.reranking === true;
    casilla.setAttribute("aria-label", "Activar reranking en Corrective RAG");
    casilla.addEventListener("change", function () {
      estado.reranking = casilla.checked === true;
      actualizarMotor();
    });
    controlReranking.append(casilla, document.createTextNode(" Reranking"));
    actualizarMotor();
    const topk = nucleo.crear("div", "control-topk");
    const ayuda = nucleo.crear("span", "ayuda-topk");
    const info = nucleo.crear("button", "boton-icono ayuda-boton");
    info.type = "button";
    info.setAttribute("aria-label", "Qué significa Top-K");
    info.setAttribute("aria-describedby", "ayuda-topk-texto");
    info.append(nucleo.icono("info"));
    const globo = nucleo.crear("span", "globo", "Los sistemas de referencia recuperan siempre los cuatro fragmentos más similares. No es un control variable.");
    globo.id = "ayuda-topk-texto";
    globo.setAttribute("role", "tooltip");
    ayuda.append(info, globo);
    const fijo = nucleo.crear("strong", "topk-fijo", "4");
    fijo.setAttribute("aria-label", "Top-K fijo 4");
    topk.append(nucleo.crear("span", "control-etiqueta", "Top-K"), ayuda, fijo);
    const nueva = nucleo.crear("button", "secundario", "Nueva conversación");
    nueva.type = "button";
    const linea = nucleo.crear("div", "controles-linea");
    linea.append(motor, controlReranking, topk, nueva);
    controles.append(linea, descripcion);
    const columna = nucleo.crear("div", "chat-principal");
    const conversacion = nucleo.crear("div", "conversacion");
    const hilo = nucleo.crear("div", "hilo");
    conversacion.append(hilo);
    const panel = nucleo.crear("aside", "evidencias-panel");
    panel.id = "panel-evidencias";
    const selectorEvidencias = document.createElement("select");
    selectorEvidencias.setAttribute("aria-label", "Respuesta cuyas evidencias se muestran");
    const evidenciaSeleccionada = {};
    const formulario = nucleo.crear("form", "compositor");
    const caja = nucleo.crear("div", "compositor-caja");
    const campo = document.createElement("textarea");
    campo.maxLength = contratos.MAX_CARACTERES;
    campo.rows = 1;
    campo.required = true;
    campo.placeholder = "Pregunta sobre la documentación de la empresa seleccionada";
    campo.setAttribute("aria-label", "Pregunta para la empresa seleccionada");
    const enviar = nucleo.crear("button", "principal boton-icono", "");
    enviar.type = "submit";
    enviar.append(nucleo.icono("enviar"), nucleo.crear("span", "sr", "Enviar pregunta"));
    caja.append(campo, enviar);
    const meta = nucleo.crear("div", "compositor-meta");
    const contador = nucleo.crear("span", "contador", "0 / " + contratos.MAX_CARACTERES);
    const error = nucleo.crear("p", "error");
    error.hidden = true;
    meta.append(nucleo.crear("span", "nota", "Historial local de esta empresa. No es memoria del modelo."), contador);
    const sugerencias = nucleo.crear("div", "sugerencias");
    formulario.append(caja, meta, error, sugerencias);
    columna.append(intro, controles, conversacion, formulario);
    const columnas = nucleo.crear("div", "chat-columnas");
    columnas.append(columna, panel);
    raizNodo.append(columnas);

    function ajustar() {
      campo.style.height = "auto";
      const alto = Math.min(campo.scrollHeight, 160);
      campo.style.height = alto + "px";
      campo.classList.toggle("con-desborde", campo.scrollHeight > 160);
      contador.textContent = campo.value.length + " / " + contratos.MAX_CARACTERES;
      contador.dataset.limite = campo.value.length >= contratos.MAX_CARACTERES ? "true" : "false";
    }
    campo.addEventListener("input", ajustar);
    campo.addEventListener("keydown", function (evento) {
      if (evento.key === "Enter" && !evento.shiftKey) {
        evento.preventDefault();
        if (!enviar.disabled) {
          formulario.requestSubmit();
        }
      }
    });

    function pintarSugerencias() {
      nucleo.limpiar(sugerencias);
      const clasificadas = typeof contratos.sugerenciasClasificadas === "function"
        ? contratos.sugerenciasClasificadas(estado.empresaId)
        : contratos.sugerenciasEmpresa(estado.empresaId).map(function (texto) { return { texto: texto, categoria: "" }; });
      clasificadas.forEach(function (item) {
        const boton = nucleo.crear("button", "sugerencia", "");
        boton.type = "button";
        if (item.categoria) {
          boton.append(nucleo.crear("span", "meta", item.categoria));
        }
        boton.append(nucleo.crear("span", "", item.texto));
        boton.addEventListener("click", function () {
          campo.value = item.texto;
          ajustar();
          campo.focus();
        });
        sugerencias.append(boton);
      });
    }

    function respuestas() {
      return (estado.historiales[estado.empresaId] || []).filter(function (entrada) {
        return entrada.rol === "asistente" && entrada.id;
      });
    }

    function pintarEvidencias() {
      const lista = respuestas();
      if (!lista.some(function (entrada) { return entrada.id === evidenciaSeleccionada[estado.empresaId]; })) {
        evidenciaSeleccionada[estado.empresaId] = lista.length ? lista[lista.length - 1].id : null;
      }
      nucleo.limpiar(panel);
      panel.append(nucleo.crear("h3", "", "Evidencias y trazabilidad"), selectorEvidencias);
      nucleo.limpiar(selectorEvidencias);
      if (!lista.length) {
        const opcion = document.createElement("option");
        opcion.textContent = "Sin respuestas";
        selectorEvidencias.append(opcion);
        selectorEvidencias.disabled = true;
        panel.append(nucleo.crear("p", "vacio", "Las evidencias de la última respuesta aparecerán aquí."));
        return;
      }
      selectorEvidencias.disabled = false;
      lista.forEach(function (entrada, indice) {
        const opcion = document.createElement("option");
        opcion.value = String(entrada.id);
        opcion.textContent = "Respuesta " + (indice + 1) + " · " + (entrada.pregunta || "consulta");
        opcion.selected = entrada.id === evidenciaSeleccionada[estado.empresaId];
        selectorEvidencias.append(opcion);
      });
      const activa = lista.find(function (entrada) { return entrada.id === evidenciaSeleccionada[estado.empresaId]; });
      panel.append(evidencias(activa, accionesChat));
    }

    const accionesChat = Object.assign({}, acciones, {
      verEvidencia: function (entrada) {
        evidenciaSeleccionada[estado.empresaId] = entrada.id;
        pintarEvidencias();
      }
    });

    function render() {
      nucleo.limpiar(hilo);
      const entradas = estado.historiales[estado.empresaId] || [];
      if (!entradas.length) {
        hilo.append(nucleo.crear("p", "vacio", "Escribe una pregunta para consultar la documentación de esta empresa."));
      }
      entradas.forEach(function (entrada) { hilo.append(mensaje(entrada, accionesChat)); });
      intro.classList.toggle("intro-compacta", entradas.length > 0);
      pintarSugerencias();
      pintarEvidencias();
    }

    nueva.addEventListener("click", function () {
      const identificadores = new Set((estado.historiales[estado.empresaId] || []).map(function (entrada) { return entrada.id; }));
      estado.ejecuciones[estado.empresaId] = (estado.ejecuciones[estado.empresaId] || []).filter(function (item) {
        return !identificadores.has(item.id);
      });
      estado.historiales[estado.empresaId] = [];
      evidenciaSeleccionada[estado.empresaId] = null;
      render();
      nucleo.anunciar("Conversación de la empresa actual reiniciada.");
    });
    formulario.addEventListener("submit", async function (evento) {
      evento.preventDefault();
      error.hidden = true;
      if (!contratos.empresaAdmitida(estado.empresaId) || !contratos.topKAdmitido(estado.topK) || !contratos.preguntaValida(campo.value)) {
        error.hidden = false;
        error.textContent = "Revisa la empresa, el top-k y la longitud de la pregunta.";
        return;
      }
      const empresaId = estado.empresaId;
      const marca = estado.epoca;
      const pregunta = campo.value.trim();
      const topK = estado.topK;
      estado.historiales[empresaId].push({ rol: "usuario", texto: pregunta, topK: topK });
      campo.value = "";
      ajustar();
      render();
      enviar.disabled = true;
      campo.disabled = true;
      const control = nucleo.registrar(estado, new AbortController());
      const proceso = nucleo.estadoProceso("Procesando la consulta. No se simulan etapas internas.");
      hilo.append(proceso.nodo);
      const detener = nucleo.cronometro(proceso.reloj);
      try {
        const datos = await nucleo.solicitar("/api/consulta", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          empresa_id: empresaId,
          pregunta: pregunta,
          top_k: 4,
          motor: estado.motor || "crag",
          reranking: estado.motor === "crag" && estado.reranking === true
        })
        }, control.signal);
        if (!nucleo.vigente(estado, marca, empresaId)) {
          return;
        }
        if (!contratos.consultaPropia(datos, empresaId)) {
          error.hidden = false;
          error.textContent = "La respuesta del servidor no es válida.";
          return;
        }
        estado.secuencia += 1;
        const asistente = {
          id: estado.secuencia,
          rol: "asistente",
          texto: datos.respuesta,
          topK: datos.top_k,
          fuentes: datos.fuentes,
          fragmentos: datos.fragmentos,
          ajenos: datos.fragmentos_ajenos,
          duracion: datos.duracion_s,
          pipeline: datos.pipeline,
          traza: datos.traza || null,
          motor: datos.motor || estado.motor,
          pregunta: datos.pregunta,
          nombreEmpresa: datos.nombre_empresa,
          propios: datos.fragmentos_propios,
          tipo: "consulta"
        };
        estado.historiales[empresaId].push(asistente);
        estado.ejecuciones[empresaId].push(asistente);
        estado.ejecucionActiva[empresaId] = asistente.id;
        evidenciaSeleccionada[empresaId] = asistente.id;
        nucleo.anunciar(datos.respuesta === contratos.SIN_INFORMACION ? "La API no tiene esa información." : "Respuesta recibida.");
      } catch (fallo) {
        if (!(fallo && fallo.name === "AbortError") && nucleo.vigente(estado, marca, empresaId)) {
          error.hidden = false;
          error.textContent = nucleo.mensajeError(fallo);
        }
      } finally {
        detener();
        nucleo.liberar(estado, control);
        enviar.disabled = false;
        campo.disabled = false;
        if (nucleo.vigente(estado, marca, empresaId)) {
          render();
        }
      }
    });
    selectorEvidencias.addEventListener("change", function () {
      evidenciaSeleccionada[estado.empresaId] = Number(selectorEvidencias.value);
      pintarEvidencias();
    });
    render();
    return { render: render };
  }

  raiz.ChatRAG = { montar: montar };
})(typeof globalThis !== "undefined" ? globalThis : this);
