"use strict";

(function (raiz) {
  const contratos = raiz.ContratosRAG;
  const nucleo = raiz.NucleoRAG;
  const fragmentos = raiz.FragmentosRAG;

  function ejecucionVisible(estado) {
    const lista = estado.ejecuciones[estado.empresaId] || [];
    const activa = estado.ejecucionActiva[estado.empresaId];
    return lista.find(function (item) { return item.id === activa; }) || lista[lista.length - 1] || null;
  }

  const ETAPAS_DIAGRAMA = [
    { nombre: "validacion_contrato", numero: "01", titulo: "Contrato vectorial", icono: "contrato" },
    { nombre: "embedding_pregunta", numero: "02", titulo: "Embedding", icono: "embedding" },
    { nombre: "recuperacion_postgresql", numero: "03", titulo: "PostgreSQL", icono: "postgres" },
    { nombre: "preparacion_contexto", numero: "04", titulo: "Contexto", icono: "contexto" },
    { nombre: "generacion_gemini", numero: "05", titulo: "Gemini", icono: "gemini" },
    { nombre: "validacion_respuesta", numero: "06", titulo: "Validación", icono: "validar" }
  ];

  function pintarFlujo(contenedor, pipeline) {
    const flujo = nucleo.crear("ol", "flujo");
    const ejecutadas = pipeline.etapas.filter(function (etapa) { return etapa.ejecutada && typeof etapa.duracion_s === "number"; });
    const maxima = ejecutadas.reduce(function (mejor, etapa) { return !mejor || etapa.duracion_s > mejor.duracion_s ? etapa : mejor; }, null);
    const detalle = nucleo.crear("div", "detalle-etapa");
    detalle.hidden = true;
    pipeline.etapas.forEach(function (etapa, indice) {
      const meta = ETAPAS_DIAGRAMA[indice] || { numero: String(indice + 1).padStart(2, "0"), titulo: etapa.nombre, icono: "flujo" };
      const nodo = nucleo.crear("li", "nodo" + (etapa.ejecutada ? "" : " omitida") + (maxima && maxima.nombre === etapa.nombre ? " cuello" : ""));
      const icono = nucleo.icono(meta.icono);
      icono.classList.add("icono-etapa");
      nodo.append(
        nucleo.crear("span", "nodo-numero", meta.numero),
        icono,
        nucleo.crear("h3", "", meta.titulo),
        nucleo.crear("p", "", etapa.ejecutada ? "Ejecutada" : "No ejecutada"),
        nucleo.crear("strong", "", etapa.ejecutada ? nucleo.formatearDuracion(etapa.duracion_s) : "sin duración")
      );
      const ver = nucleo.crear("button", "boton-texto", "Detalles");
      ver.type = "button";
      ver.addEventListener("click", function () {
        nucleo.limpiar(detalle);
        detalle.hidden = false;
        detalle.append(
          nucleo.crear("h3", "", meta.numero + " " + (contratos.ETIQUETAS_ETAPA[etapa.nombre] || meta.titulo)),
          nucleo.crear("p", "nota", etapa.ejecutada ? "Duración medida: " + nucleo.formatearDuracion(etapa.duracion_s) + "." : "Esta etapa no se ejecutó y no tiene duración."),
          nucleo.crear("p", "nota", maxima && maxima.nombre === etapa.nombre ? "Es la etapa ejecutada de mayor duración." : "No hay más detalles instrumentados para esta etapa.")
        );
      });
      nodo.append(ver);
      flujo.append(nodo);
      if (indice < pipeline.etapas.length - 1) {
        const flecha = nucleo.crear("li", "flecha");
        flecha.setAttribute("aria-hidden", "true");
        flecha.append(nucleo.icono("enviar"));
        flujo.append(flecha);
      }
    });
    contenedor.append(flujo, detalle);
  }

  function pintarTiempos(contenedor, pipeline) {
    const intervalo = contratos.intervaloNoInstrumentado(pipeline);
    const filas = pipeline.etapas.filter(function (etapa) { return etapa.ejecutada; }).map(function (etapa) {
      return { clave: etapa.nombre, etiqueta: contratos.ETIQUETAS_ETAPA[etapa.nombre], valor: etapa.duracion_s };
    });
    if (intervalo !== null && intervalo > 0) {
      filas.push({ clave: "no_instrumentado", etiqueta: "Intervalo no instrumentado", valor: intervalo });
    }
    const total = pipeline.duracion_total_s;
    const figura = nucleo.crear("figure", "grafico");
    figura.append(nucleo.crear("figcaption", "", "Distribución respecto al tiempo de pared"));
    if (Number.isFinite(total) && total > 0 && filas.length) {
      const barra = nucleo.crear("div", "barra-segmentada");
      barra.setAttribute("role", "img");
      barra.setAttribute("aria-label", "Distribución proporcional del tiempo de pared");
      filas.forEach(function (fila, indice) {
        const porcentaje = contratos.porcentajeDelTotal(fila.valor, total) || 0;
        const tramo = document.createElement("span");
        tramo.style.width = porcentaje + "%";
        tramo.className = "segmento-tiempo tono-" + (indice % 6) + (fila.clave === "no_instrumentado" ? " aviso" : "");
        tramo.title = fila.etiqueta + ": " + nucleo.formatearDuracion(fila.valor);
        barra.append(tramo);
      });
      figura.append(barra);
      const leyenda = nucleo.crear("ul", "leyenda-tiempo");
      filas.forEach(function (fila) {
        const porcentaje = contratos.porcentajeDelTotal(fila.valor, total);
        const item = nucleo.crear("li", "");
        item.append(
          nucleo.crear("span", "", fila.etiqueta),
          nucleo.crear("strong", "", nucleo.formatearDuracion(fila.valor)),
          nucleo.crear("span", "", porcentaje === null ? "—" : porcentaje.toFixed(1) + "%")
        );
        leyenda.append(item);
      });
      figura.append(leyenda);
    }
    if (!Number.isFinite(total) || total <= 0) {
      figura.append(nucleo.crear("p", "nota", "No hay un tiempo total válido para calcular porcentajes."));
    } else {
      figura.append(nucleo.crear("p", "nota", "Una sola distribución horizontal del tiempo de pared. No se repite como segundo gráfico de barras."));
    }
    contenedor.append(figura);
  }

  function pintarSimilitudes(contenedor, lista) {
    const filas = (lista || []).filter(function (fragmento) { return typeof fragmento.similitud === "number"; }).map(function (fragmento) {
      return { clave: fragmento.documento_id, etiqueta: fragmento.titulo + " #" + fragmento.numero, valor: fragmento.similitud };
    });
    const figura = nucleo.crear("figure", "grafico");
    figura.append(nucleo.crear("figcaption", "", "Ranking de similitud coseno"));
    filas.forEach(function (fila) {
      const item = nucleo.crear("div", "grafico-fila");
      const pista = nucleo.crear("div", "barra");
      const tramo = document.createElement("span");
      tramo.style.width = Math.max(0, Math.min(100, fila.valor * 100)) + "%";
      pista.append(tramo);
      pista.setAttribute("role", "img");
      pista.setAttribute("aria-label", fila.etiqueta + " similitud coseno " + fila.valor.toFixed(4) + ". No es confianza.");
      item.append(nucleo.crear("span", "", fila.etiqueta), pista, nucleo.crear("strong", "", fila.valor.toFixed(4)));
      figura.append(item);
    });
    figura.append(nucleo.crear("p", "nota", "Escala de 0 a 1. La similitud coseno no representa confianza ni relevancia verificada."));
    contenedor.append(figura);
  }

  function montar(raizNodo, estado) {
    nucleo.limpiar(raizNodo);
    const titulo = nucleo.crear("h2", "", "RAG Pipeline");
    titulo.id = "titulo-pipeline";
    const selector = document.createElement("select");
    selector.setAttribute("aria-label", "Ejecución de la empresa actual");
    const layout = nucleo.crear("div", "pipeline-layout");
    const principal = nucleo.crear("div", "");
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
    formulario.append(
      nucleo.crear("h3", "", "Recuperación independiente"),
      nucleo.crear("p", "nota", "Usa la empresa seleccionada y no llama a Gemini."),
      campo,
      nucleo.crear("span", "control-etiqueta", "Top-K"),
      nucleo.segmento([3, 4, 5].map(function (valor) { return { valor: valor, texto: String(valor) }; }), estado.topKRecuperacion, function (valor) {
        estado.topKRecuperacion = valor;
      }, "Top-K de la recuperación"),
      enviar,
      error
    );
    layout.append(principal, formulario);
    const encabezado = nucleo.crear("div", "encabezado-seccion");
    encabezado.append(nucleo.crear("div", "", ""), selector);
    encabezado.firstChild.append(titulo, nucleo.crear("p", "nota", "Diagrama de una ejecución ya terminada. Una petición pendiente no simula etapas."));
    raizNodo.append(encabezado, layout);

    function pintarSelector() {
      const lista = estado.ejecuciones[estado.empresaId] || [];
      const activa = estado.ejecucionActiva[estado.empresaId];
      nucleo.limpiar(selector);
      if (!lista.length) {
        const opcion = document.createElement("option");
        opcion.textContent = "Sin ejecuciones";
        selector.append(opcion);
        selector.disabled = true;
        return;
      }
      selector.disabled = false;
      lista.forEach(function (item) {
        const opcion = document.createElement("option");
        opcion.value = String(item.id);
        opcion.textContent = (item.tipo === "recuperacion" ? "Recuperación" : "Consulta") + " · " + item.pregunta;
        opcion.selected = item.id === activa;
        selector.append(opcion);
      });
    }

    function render() {
      pintarSelector();
      nucleo.limpiar(principal);
      const item = ejecucionVisible(estado);
      if (!item) {
        principal.append(nucleo.crear("p", "vacio", "Realiza una consulta o una recuperación para ver duraciones reales."));
        return;
      }
      const resumen = nucleo.crear("div", "pipeline-resumen");
      [
        ["Empresa", item.nombreEmpresa || ""],
        ["Top-k", item.topK],
        ["Tiempo de pared", nucleo.formatearDuracion(item.pipeline.duracion_total_s)],
        ["Suma de etapas", item.pipeline.duracion_etapas_s === null ? "no disponible" : nucleo.formatearDuracion(item.pipeline.duracion_etapas_s)]
      ].forEach(function (par) {
        const dato = nucleo.crear("div", "dato");
        dato.append(nucleo.crear("span", "", par[0]), nucleo.crear("strong", "", String(par[1])));
        resumen.append(dato);
      });
      principal.append(resumen, nucleo.crear("p", "nota", "Pregunta: " + item.pregunta));
      if (item.texto) {
        principal.append(nucleo.crear("p", "texto-largo", item.texto));
      }
      if (typeof item.propios === "number") {
        principal.append(nucleo.crear("p", "meta", "Fragmentos propios: " + item.propios + " · ajenos: " + item.ajenos));
      }
      pintarFlujo(principal, item.pipeline);
      pintarTiempos(principal, item.pipeline);
      pintarSimilitudes(principal, item.fragmentos);
      const lista = nucleo.crear("div", "lista");
      (item.fragmentos || []).forEach(function (fragmento) {
        lista.append(fragmentos.crear(fragmentos.desdeApi(fragmento, {
          citado: contratos.esFuenteCitada(fragmento, item.fuentes || [])
        })));
      });
      principal.append(lista);
    }

    selector.addEventListener("change", function () {
      estado.ejecucionActiva[estado.empresaId] = Number(selector.value);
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
      principal.replaceChildren(proceso.nodo);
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
        estado.secuencia += 1;
        const item = {
          id: estado.secuencia,
          tipo: "recuperacion",
          pregunta: datos.pregunta,
          nombreEmpresa: datos.nombre_empresa,
          topK: datos.top_k,
          duracion: datos.duracion_s,
          pipeline: datos.pipeline,
          fragmentos: datos.fragmentos,
          fuentes: [],
          propios: datos.fragmentos.length,
          ajenos: 0
        };
        estado.ejecuciones[empresaId].push(item);
        estado.ejecucionActiva[empresaId] = item.id;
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
        if (nucleo.vigente(estado, marca, empresaId)) {
          render();
        }
      }
    });
    render();
    return { render: render };
  }

  raiz.PipelineRAG = { montar: montar, ejecucionVisible: ejecucionVisible };
})(typeof globalThis !== "undefined" ? globalThis : this);
