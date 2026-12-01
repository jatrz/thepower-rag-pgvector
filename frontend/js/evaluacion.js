"use strict";

(function (raiz) {
  const contratos = raiz.ContratosRAG;
  const nucleo = raiz.NucleoRAG;
  const fragmentos = raiz.FragmentosRAG;

  function escalaComun(evaluacion) {
    const valores = evaluacion.top3.fragmentos.concat(evaluacion.top5.fragmentos).map(function (fragmento) {
      return typeof fragmento.similitud === "number" ? fragmento.similitud : 0;
    });
    return Math.max(1, Math.max.apply(null, valores.concat([0])));
  }

  function ranking(datos, maximo) {
    const figura = nucleo.crear("figure", "grafico");
    figura.append(nucleo.crear("figcaption", "", "Similitud coseno, escala común de 0 a " + maximo.toFixed(2)));
    if (!datos.fragmentos.length) {
      figura.append(nucleo.crear("p", "nota", "No hay similitudes que representar."));
      return figura;
    }
    datos.fragmentos.forEach(function (fragmento, indice) {
      const valor = typeof fragmento.similitud === "number" ? fragmento.similitud : null;
      const item = nucleo.crear("div", "grafico-fila");
      const pista = nucleo.crear("div", "barra");
      const tramo = document.createElement("span");
      tramo.style.width = valor === null ? "0%" : ((valor / maximo) * 100) + "%";
      pista.append(tramo);
      pista.setAttribute("role", "img");
      pista.setAttribute("aria-label", "Puesto " + (indice + 1) + ", similitud coseno " + (valor === null ? "no disponible" : valor.toFixed(4)) + ". No es un porcentaje de confianza.");
      item.append(
        nucleo.crear("span", "", String(indice + 1).padStart(2, "0") + " " + (fragmento.titulo || "Fragmento")),
        pista,
        nucleo.crear("strong", "", valor === null ? "—" : valor.toFixed(4))
      );
      figura.append(item);
    });
    figura.append(nucleo.crear("p", "nota", "La longitud de la barra usa la misma escala en Top-3 y Top-5. No representa confianza."));
    return figura;
  }

  function columna(titulo, datos, claves, maximo) {
    const panel = nucleo.crear("section", "panel columna-eval");
    panel.append(
      nucleo.crear("h3", "", titulo),
      nucleo.crear("p", "meta", "Fragmentos recuperados: " + datos.fragmentos.length),
      nucleo.crear("p", "meta", "Duración real: " + nucleo.formatearDuracion(datos.duracion_s))
    );
    panel.append(ranking(datos, maximo));
    if (!datos.fragmentos.length) {
      panel.append(nucleo.crear("p", "vacio", "Esta recuperación no devolvió fragmentos."));
      return panel;
    }
    datos.fragmentos.forEach(function (fragmento, indice) {
      const clave = fragmento.documento_id + ":" + fragmento.numero;
      const adicional = claves.adicionales.has(clave);
      const exclusivo = claves.exclusivos.has(clave);
      const tarjeta = fragmentos.crear(fragmentos.desdeApi(fragmento, {
        insignia: adicional ? "Solo en Top-5" : exclusivo ? "Solo en Top-3" : "Presente en ambas",
        destacado: adicional || exclusivo
      }));
      const puesto = nucleo.crear("span", "puesto", String(indice + 1).padStart(2, "0"));
      tarjeta.querySelector(".fragmento-cabecera").prepend(puesto);
      tarjeta.classList.toggle("adicional", adicional || exclusivo);
      panel.append(tarjeta);
    });
    return panel;
  }

  function vacioComparacion() {
    const comparacion = nucleo.crear("div", "comparacion");
    ["Top-3", "Top-5"].forEach(function (titulo) {
      const panel = nucleo.crear("section", "panel columna-eval");
      panel.append(
        nucleo.crear("h3", "", titulo),
        nucleo.crear("p", "vacio", "Cuando compares una pregunta, el ranking y los fragmentos aparecerán aquí. No se muestran mediciones de ejemplo.")
      );
      comparacion.append(panel);
    });
    return comparacion;
  }

  function pintar(contenedor, evaluacion) {
    nucleo.limpiar(contenedor);
    if (!evaluacion) {
      contenedor.append(vacioComparacion());
      return;
    }
    const comunes = contratos.fragmentosComunes(evaluacion.top3.fragmentos, evaluacion.top5.fragmentos);
    const soloCinco = contratos.fragmentosExclusivos(evaluacion.top5.fragmentos, evaluacion.top3.fragmentos);
    const soloTres = contratos.fragmentosExclusivos(evaluacion.top3.fragmentos, evaluacion.top5.fragmentos);
    const resumen = nucleo.crear("div", "resumen-comparacion");
    [
      ["Fragmentos comunes", comunes.length],
      ["Exclusivos de Top-3", soloTres.length],
      ["Exclusivos de Top-5", soloCinco.length]
    ].forEach(function (par) {
      const dato = nucleo.crear("div", "dato");
      dato.append(nucleo.crear("span", "", par[0]), nucleo.crear("strong", "", String(par[1])));
      resumen.append(dato);
    });
    contenedor.append(resumen, nucleo.crear("p", "nota", "Un fragmento que solo aparece en Top-5 no se considera relevante por ello. La diferencia de tiempo no depende solo del número de fragmentos."));
    const maximo = escalaComun(evaluacion);
    const comparacion = nucleo.crear("div", "comparacion");
    comparacion.append(
      columna("Top-3", evaluacion.top3, { adicionales: new Set(), exclusivos: new Set(soloTres.map(function (item) { return item.documento_id + ":" + item.numero; })) }, maximo),
      columna("Top-5", evaluacion.top5, { adicionales: new Set(soloCinco.map(function (item) { return item.documento_id + ":" + item.numero; })), exclusivos: new Set() }, maximo)
    );
    contenedor.append(comparacion);
  }

  function valorMetrica(valor) {
    return typeof valor === "number" ? valor.toFixed(3) : "—";
  }

  function tarjetaMetrica(etiqueta, ayuda, valor) {
    const tarjeta = nucleo.crear("article", "dato golden-tarjeta");
    tarjeta.tabIndex = 0;
    const globo = nucleo.crear("span", "globo", ayuda);
    globo.setAttribute("role", "tooltip");
    tarjeta.append(nucleo.icono("metrica"), nucleo.crear("span", "", etiqueta), nucleo.crear("strong", "", valor), globo);
    return tarjeta;
  }

  function metricas(contenedor, ejecucion) {
    const panel = nucleo.crear("section", "golden-set");
    const metricasEjecucion = ejecucion && ejecucion.metricas ? ejecucion.metricas : {};
    const fidelidad = ejecucion && ejecucion.fidelidad_semantica && ejecucion.fidelidad_semantica.estado === "pendiente"
      ? "Pendiente"
      : "—";
    panel.append(
      nucleo.crear("h3", "", "Golden set"),
      nucleo.crear("p", "nota", "Propuesta asistida pendiente de revisión humana. Los juicios de relevancia no están validados por evaluadores independientes. La fidelidad semántica permanece pendiente; no se publica una puntuación inventada.")
    );
    const fila = nucleo.crear("div", "golden");
    [
      ["Preguntas evaluadas", "Casos respondibles incluidos en el promedio. Los no respondibles no se insertan como cero."],
      ["Precision@K", "Relevantes recuperados divididos por K, aunque haya menos resultados.", "precision"],
      ["Recall@K", "Relevantes recuperados divididos por los relevantes del caso. Excluye preguntas sin respuesta.", "recall"],
      ["MRR", "Inverso de la posición del primer relevante dentro de K. Cero si no aparece.", "mrr"],
      ["nDCG", "Ganancia 2^rel-1 dividida por el ranking ideal. La similitud no es relevancia.", "ndcg"],
      ["Fidelidad", "Pendiente. No hay un método semántico validado; la cobertura léxica no se muestra como fidelidad."]
    ].forEach(function (par) {
      const valor = par[0] === "Preguntas evaluadas"
        ? (ejecucion ? String(ejecucion.respondibles) : "—")
        : par[0] === "Fidelidad"
          ? fidelidad
          : valorMetrica(par[2] ? metricasEjecucion[par[2]] : null);
      fila.append(tarjetaMetrica(par[0], par[1], valor));
    });
    panel.append(fila);
    contenedor.append(panel);
  }

  function montar(raizNodo, estado) {
    nucleo.limpiar(raizNodo);
    const titulo = nucleo.crear("h2", "", "Evaluación RAG");
    titulo.id = "titulo-evaluacion";
    const contexto = nucleo.crear("p", "nota", "");
    const formulario = nucleo.crear("form", "formulario-eval");
    const campo = document.createElement("textarea");
    campo.maxLength = contratos.MAX_CARACTERES;
    campo.required = true;
    campo.rows = 2;
    campo.placeholder = "Pregunta para comparar Top-3 y Top-5";
    campo.setAttribute("aria-label", "Pregunta para comparar Top-3 y Top-5");
    const enviar = nucleo.crear("button", "principal", "Comparar Top-3 y Top-5");
    enviar.type = "submit";
    const error = nucleo.crear("p", "error");
    error.hidden = true;
    const sugerencias = nucleo.crear("div", "sugerencias");
    formulario.append(
      nucleo.crear("p", "control-etiqueta", "Comparación Top-3 y Top-5"),
      campo,
      sugerencias,
      enviar,
      error
    );
    const resultado = nucleo.crear("div", "");
    const reserva = nucleo.crear("div", "");
    const laboratorio = nucleo.crear("section", "panel laboratorio-golden");
    const selectorK = document.createElement("select");
    selectorK.setAttribute("aria-label", "Configuración Top-K de la evaluación");
    [3, 4, 5].forEach(function (valor) {
      const opcion = document.createElement("option");
      opcion.value = String(valor);
      opcion.textContent = "Top-" + valor;
      if (valor === 3) {
        opcion.selected = true;
      }
      selectorK.append(opcion);
    });
    const evaluarRecuperacion = nucleo.crear("button", "principal", "Evaluar recuperación");
    evaluarRecuperacion.type = "button";
    const evaluarGeneracion = nucleo.crear("button", "", "Evaluar generación");
    evaluarGeneracion.type = "button";
    const errorGolden = nucleo.crear("p", "error");
    errorGolden.hidden = true;
    const detalleGolden = nucleo.crear("div", "");
    laboratorio.append(
      nucleo.crear("h3", "", "Laboratorio del Golden Set"),
      nucleo.crear("p", "nota", "La recuperación no llama a Gemini. La generación muestra antes el máximo de llamadas y exige confirmación."),
      nucleo.crear("label", "control-etiqueta", "Top-K"),
      selectorK,
      evaluarRecuperacion,
      evaluarGeneracion,
      errorGolden,
      detalleGolden
    );
    laboratorio.querySelector("label").append(document.createTextNode(" "));
    laboratorio.querySelector("label").append(selectorK);
    raizNodo.append(
      nucleo.crear("div", "encabezado-seccion", ""),
      nucleo.crear("p", "intro-texto", "Analiza la calidad de la recuperación semántica y la fidelidad de las respuestas generadas."),
      contexto,
      formulario,
      resultado,
      laboratorio,
      reserva
    );
    raizNodo.querySelector(".encabezado-seccion").append(titulo);
    function pintarContexto() {
      const empresa = (estado.empresas || []).find(function (item) { return item.id === estado.empresaId; });
      const cifras = estado.estadisticas[estado.empresaId];
      let texto = "Empresa: " + (empresa ? empresa.nombre : "seleccionada en la cabecera");
      if (cifras && typeof cifras.documentos === "number" && typeof cifras.fragmentos === "number") {
        texto += ". Documentos: " + cifras.documentos + ". Fragmentos: " + cifras.fragmentos + ".";
      }
      contexto.textContent = texto;
      nucleo.limpiar(sugerencias);
      contratos.sugerenciasEmpresa(estado.empresaId).forEach(function (textoSugerido) {
        const boton = nucleo.crear("button", "", textoSugerido);
        boton.type = "button";
        boton.addEventListener("click", function () {
          campo.value = textoSugerido;
          campo.focus();
        });
        sugerencias.append(boton);
      });
    }
    function ejecucionVisible() {
      const lista = (estado.evaluacionesGolden && estado.evaluacionesGolden[estado.empresaId]) || [];
      const configuracion = Number(selectorK.value);
      return lista.find(function (item) { return item.configuracion === configuracion; }) || lista[lista.length - 1] || null;
    }
    function pintarGolden() {
      nucleo.limpiar(reserva);
      nucleo.limpiar(detalleGolden);
      const ejecucion = ejecucionVisible();
      metricas(reserva, ejecucion);
      if (!ejecucion) {
        detalleGolden.append(nucleo.crear("p", "vacio", "Todavía no hay una ejecución de esta empresa. Las tarjetas permanecen en —."));
        return;
      }
      const tabla = document.createElement("table");
      tabla.className = "tabla-metricas";
      const cabecera = document.createElement("tr");
      ["Configuración", "Precision@K", "Recall@K", "MRR", "nDCG", "Gemini"].forEach(function (texto) {
        cabecera.append(nucleo.crear("th", "", texto));
      });
      tabla.append(cabecera);
      ((estado.evaluacionesGolden && estado.evaluacionesGolden[estado.empresaId]) || []).forEach(function (item) {
        const fila = document.createElement("tr");
        [ "Top-" + item.configuracion, valorMetrica(item.metricas && item.metricas.precision), valorMetrica(item.metricas && item.metricas.recall), valorMetrica(item.metricas && item.metricas.mrr), valorMetrica(item.metricas && item.metricas.ndcg), String(item.llamadas_gemini || 0) ].forEach(function (texto) {
          fila.append(nucleo.crear("td", "", texto));
        });
        tabla.append(fila);
      });
      detalleGolden.append(nucleo.crear("h3", "", "Comparación de configuraciones reales"), tabla);
      (ejecucion.casos_detalle || []).forEach(function (caso) {
        const articulo = nucleo.crear("article", "caso-evaluacion");
        const boton = nucleo.crear("button", "boton-texto", caso.id + " · " + caso.pregunta);
        boton.type = "button";
        boton.setAttribute("aria-expanded", "false");
        const detalle = nucleo.crear("div", "detalle-caso");
        detalle.hidden = true;
        detalle.append(
          nucleo.crear("p", "", "Tipo: " + caso.tipo),
          nucleo.crear("p", "", "Precision@K " + valorMetrica(caso.metricas && caso.metricas.precision) + " · Recall@K " + valorMetrica(caso.metricas && caso.metricas.recall) + " · MRR " + valorMetrica(caso.metricas && caso.metricas.mrr) + " · nDCG " + valorMetrica(caso.metricas && caso.metricas.ndcg))
        );
        if (caso.cobertura_lexica) {
          detalle.append(nucleo.crear("p", "nota", "Cobertura léxica " + valorMetrica(caso.cobertura_lexica.valor) + ". No es fidelidad semántica."));
        }
        if (caso.abstencion_correcta !== null && caso.abstencion_correcta !== undefined) {
          detalle.append(nucleo.crear("p", "", "Abstención correcta: " + (caso.abstencion_correcta ? "sí" : "no")));
        }
        (caso.recuperados || []).forEach(function (pieza) {
          detalle.append(nucleo.crear("p", "meta", "Puesto " + pieza.posicion + " · " + pieza.documento_id + " #" + pieza.numero + " · relevancia " + pieza.relevancia));
        });
        boton.addEventListener("click", function () {
          detalle.hidden = !detalle.hidden;
          boton.setAttribute("aria-expanded", detalle.hidden ? "false" : "true");
        });
        articulo.append(boton, detalle);
        detalleGolden.append(articulo);
      });
    }
    async function lanzarEvaluacion(modo) {
      errorGolden.hidden = true;
      if (!contratos.empresaAdmitida(estado.empresaId)) {
        errorGolden.hidden = false;
        errorGolden.textContent = "La empresa no es válida.";
        return;
      }
      const empresaId = estado.empresaId;
      const configuracion = Number(selectorK.value);
      if (![3, 4, 5].includes(configuracion)) {
        errorGolden.hidden = false;
        errorGolden.textContent = "Top-K debe ser 3, 4 o 5.";
        return;
      }
      if (modo === "generacion") {
        const plan = await nucleo.solicitar("/api/evaluacion/plan?empresa_id=" + empresaId, {}, null);
        const maximo = plan && plan.llamadas_maximas_por_configuracion;
        const aceptado = globalThis.confirm("Se llamará a Gemini como máximo " + maximo + " veces para Top-" + configuracion + ". ¿Confirmas la evaluación de generación?");
        if (!aceptado) {
          return;
        }
      }
      const marca = estado.epoca;
      evaluarRecuperacion.disabled = true;
      evaluarGeneracion.disabled = true;
      const control = nucleo.registrar(estado, new AbortController());
      try {
        const datos = await nucleo.solicitar("/api/evaluacion/" + modo, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(modo === "generacion"
            ? { empresa_id: empresaId, configuracion: configuracion, confirmar: true }
            : { empresa_id: empresaId, configuracion: configuracion })
        }, control.signal);
        if (!nucleo.vigente(estado, marca, empresaId) || !datos || datos.empresa_id !== empresaId) {
          return;
        }
        estado.evaluacionesGolden = estado.evaluacionesGolden || {};
        const previas = (estado.evaluacionesGolden[empresaId] || []).filter(function (item) {
          return !(item.configuracion === datos.configuracion && item.modo === datos.modo);
        });
        estado.evaluacionesGolden[empresaId] = previas.concat([datos]);
        nucleo.anunciar("Evaluación actualizada.");
      } catch (fallo) {
        if (!(fallo && fallo.name === "AbortError") && nucleo.vigente(estado, marca, empresaId)) {
          errorGolden.hidden = false;
          errorGolden.textContent = nucleo.mensajeError(fallo);
        }
      } finally {
        nucleo.liberar(estado, control);
        evaluarRecuperacion.disabled = false;
        evaluarGeneracion.disabled = false;
        if (nucleo.vigente(estado, marca, empresaId)) {
          pintarGolden();
        }
      }
    }
    evaluarRecuperacion.addEventListener("click", function () { lanzarEvaluacion("recuperacion"); });
    evaluarGeneracion.addEventListener("click", function () { lanzarEvaluacion("generacion"); });
    selectorK.addEventListener("change", pintarGolden);
    pintarGolden();
    formulario.addEventListener("submit", async function (evento) {
      evento.preventDefault();
      error.hidden = true;
      if (!contratos.empresaAdmitida(estado.empresaId) || !contratos.preguntaValida(campo.value)) {
        error.hidden = false;
        error.textContent = "La pregunta o la empresa no son válidas.";
        return;
      }
      const empresaId = estado.empresaId;
      const marca = estado.epoca;
      const pregunta = campo.value.trim();
      enviar.disabled = true;
      const control = nucleo.registrar(estado, new AbortController());
      const proceso = nucleo.estadoProceso("Comparando recuperaciones. No se llama a Gemini.");
      resultado.replaceChildren(proceso.nodo);
      const detener = nucleo.cronometro(proceso.reloj);
      try {
        const respuestas = await Promise.all([3, 5].map(function (topK) {
          return nucleo.solicitar("/api/recuperacion", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ empresa_id: empresaId, pregunta: pregunta, top_k: topK })
          }, control.signal);
        }));
        if (!nucleo.vigente(estado, marca, empresaId)) {
          return;
        }
        if (!respuestas.every(function (datos, indice) { return contratos.recuperacionPropia(datos, empresaId, indice === 0 ? 3 : 5); })) {
          error.hidden = false;
          error.textContent = "La respuesta del servidor no es válida.";
          return;
        }
        estado.evaluaciones[empresaId] = { pregunta: pregunta, top3: respuestas[0], top5: respuestas[1] };
        nucleo.anunciar("Comparación de recuperación actualizada.");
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
          pintar(resultado, estado.evaluaciones[empresaId]);
        }
      }
    });
    pintarContexto();
    pintar(resultado, estado.evaluaciones[estado.empresaId]);
    return { render: function () {
      pintarContexto();
      pintar(resultado, estado.evaluaciones[estado.empresaId]);
      pintarGolden();
    } };
  }

  raiz.EvaluacionRAG = { montar: montar };
})(typeof globalThis !== "undefined" ? globalThis : this);
