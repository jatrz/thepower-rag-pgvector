"use strict";

(function (raiz) {
  const contratos = raiz.ContratosRAG;
  const nucleo = raiz.NucleoRAG;
  const fragmentos = raiz.FragmentosRAG;

  function evidencias(entrada, acciones) {
    const seccion = nucleo.crear("section", "evidencias");
    const cifras = nucleo.crear("div", "resumen-consulta");
    [
      ["Fragmentos recuperados", entrada.fragmentos.length],
      ["Fuentes citadas", entrada.fuentes.length],
      ["Fragmentos ajenos", entrada.ajenos],
      ["Top-K utilizado", entrada.topK],
      ["Duración", nucleo.formatearDuracion(entrada.duracion)]
    ].forEach(function (par) {
      const dato = nucleo.crear("div", "dato");
      dato.append(nucleo.crear("span", "", par[0]), nucleo.crear("strong", "", String(par[1])));
      cifras.append(dato);
    });
    const rejilla = nucleo.crear("div", "lista-evidencias");
    if (!entrada.fragmentos.length) {
      rejilla.append(nucleo.crear("p", "vacio", "Esta respuesta no recuperó fragmentos."));
    }
    entrada.fragmentos.forEach(function (fragmento) {
      rejilla.append(fragmentos.crear(fragmentos.desdeApi(fragmento, {
        citado: contratos.esFuenteCitada(fragmento, entrada.fuentes),
        onAbrir: function () { acciones.abrirDocumento(fragmento.documento_id, fragmento.numero); }
      })));
    });
    seccion.append(cifras, rejilla);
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
    const topk = nucleo.crear("div", "control-topk");
    const ayuda = nucleo.crear("span", "ayuda-topk");
    const info = nucleo.crear("button", "boton-icono ayuda-boton");
    info.type = "button";
    info.setAttribute("aria-label", "Qué significa Top-K");
    info.setAttribute("aria-describedby", "ayuda-topk-texto");
    info.append(nucleo.icono("info"));
    const globo = nucleo.crear("span", "globo", "Número de fragmentos documentales que se recuperan mediante similitud semántica para proporcionar contexto al modelo de lenguaje.");
    globo.id = "ayuda-topk-texto";
    globo.setAttribute("role", "tooltip");
    ayuda.append(info, globo);
    const descripcion = nucleo.crear("p", "nota descripcion-topk", "");
    function describir(valor) {
      descripcion.textContent = "Recuperar los " + valor + " fragmentos más similares a la pregunta.";
    }
    describir(estado.topK);
    const grupo = nucleo.segmento([3, 4, 5].map(function (valor) {
      return { valor: valor, texto: String(valor) };
    }), estado.topK, function (valor) {
      estado.topK = valor;
      describir(valor);
    }, "Top-K");
    topk.append(nucleo.crear("span", "control-etiqueta", "Top-K"), ayuda, grupo);
    const nueva = nucleo.crear("button", "secundario", "Nueva conversación");
    nueva.type = "button";
    const linea = nucleo.crear("div", "controles-linea");
    linea.append(topk, nueva);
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
      contratos.sugerenciasEmpresa(estado.empresaId).forEach(function (texto) {
        const boton = nucleo.crear("button", "", texto);
        boton.type = "button";
        boton.addEventListener("click", function () {
          campo.value = texto;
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
      panel.append(nucleo.crear("h3", "", "Evidencias documentales"), selectorEvidencias);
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
          body: JSON.stringify({ empresa_id: empresaId, pregunta: pregunta, top_k: topK })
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
