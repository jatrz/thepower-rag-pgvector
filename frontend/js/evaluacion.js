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

  function montar(raizNodo, estado, acciones) {
    nucleo.limpiar(raizNodo);
    const titulo = nucleo.crear("h2", "", "Evaluación comparativa: RAG básico vs. Corrective RAG");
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
    const comparativa = nucleo.crear("section", "panel comparativa-sistemas");
    const diagnostico = document.createElement("details");
    diagnostico.className = "tecnico diagnostico-avanzado";
    const sumarioDiagnostico = document.createElement("summary");
    sumarioDiagnostico.textContent = "Diagnóstico avanzado de recuperación";
    diagnostico.append(
      sumarioDiagnostico,
      nucleo.crear("p", "nota", "Evaluación RAG de recuperación anterior. Precision@K, Recall@K, MRR, nDCG y fidelidad no son las métricas de la comparativa entre RAG básico y Corrective RAG. No se reutilizan resultados incompatibles."),
      contexto,
      formulario,
      resultado,
      laboratorio,
      reserva
    );
    const reranking = nucleo.crear("section", "panel");
    raizNodo.append(
      nucleo.crear("div", "encabezado-seccion", ""),
      nucleo.crear("p", "intro-texto", "La comparativa de los dos sistemas es el contenido principal. Top-K 4 en ambos. Una ejecución pendiente no se muestra como cero."),
      comparativa,
      reranking,
      diagnostico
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
    let comparativaEnCurso = false;
    let comparativaSeleccionada = "";
    let filtroCategoria = "todas";
    let filtroEstado = "todos";
    let modoValoracion = "asistida";
    function valorJuicio(valor) {
      if (valor === "pendiente" || valor === null || valor === undefined) {
        return "—";
      }
      return String(valor);
    }
    function etiquetaCategoria(valor) {
      if (valor === "interna") {
        return "Interna";
      }
      if (valor === "externa") {
        return "Externa";
      }
      if (valor === "ambigua") {
        return "Ambigua";
      }
      return "Sin categoría";
    }
    function etiquetaEjecucion(valor) {
      if (valor === "persistida") {
        return "Ejecución persistida";
      }
      if (valor === "incompleta") {
        return "Ejecución incompleta";
      }
      if (valor === "pendiente") {
        return "Pendiente de ejecución";
      }
      return "Pendiente de ejecución";
    }
    function contar(casos, sistema, predicado) {
      return casos.filter(function (caso) {
        return predicado(caso[sistema] || {}, caso);
      }).length;
    }
    function campoVisible(juicio, campo) {
      return contratos.valoracionVisible(juicio, campo, modoValoracion);
    }
    function resumenCampo(casos, sistema, campo) {
      const si = contar(casos, sistema, function (juicio) { return campoVisible(juicio, campo) === "si"; });
      const no = contar(casos, sistema, function (juicio) { return campoVisible(juicio, campo) === "no"; });
      const pendientes = contar(casos, sistema, function (juicio) { return campoVisible(juicio, campo) === "pendiente"; });
      if (si + no === 0) {
        return pendientes ? "Pendiente · " + pendientes + " pendientes" : "Pendiente";
      }
      return si + " / " + (si + no) + (pendientes ? " · " + pendientes + " pendientes" : "");
    }
    function valorSistema(datos, sistema, campo) {
      if (!datos || datos.ejecucion_real !== true) {
        return campo === "tiempo" ? "—" : "Pendiente";
      }
      const casos = datos.casos || [];
      const total = casos.length || 0;
      if (campo === "evaluadas") {
        return contar(casos, sistema, function (juicio) { return typeof juicio.tiempo_s === "number"; }) + " / " + total;
      }
      if (campo === "correctas" || campo === "citas" || campo === "alucinaciones") {
        const clave = campo === "correctas" ? "respuesta_correcta" : campo === "citas" ? "citacion_valida" : "informacion_inventada";
        return resumenCampo(casos, sistema, clave);
      }
      if (campo === "abstenciones") {
        const clave = sistema === "basico" ? "rag_basico" : "crag";
        const esperadas = casos.filter(function (caso) {
          return caso.contrato && caso.contrato[clave] === "abstencion";
        }).length;
        const justificadas = contar(casos, sistema, function (juicio) {
          return juicio.abstencion === true && contratos.cierreDeJuicio(juicio) !== "error" && campoVisible(juicio, "respuesta_correcta") === "si";
        });
        const errores = contar(casos, sistema, function (juicio) { return contratos.cierreDeJuicio(juicio) === "error"; });
        return "Justificadas: " + justificadas + " / " + esperadas + ". Terminaciones por error: " + errores;
      }
      const resumen = datos.tarjetas && datos.tarjetas[sistema];
      return resumen && typeof resumen.tiempo_medio_s === "number" ? nucleo.formatearDuracion(resumen.tiempo_medio_s) : "—";
    }
    function tarjetaDoble(titulo, ayuda, basico, crag) {
      const tarjeta = nucleo.crear("article", "golden-tarjeta");
      tarjeta.append(
        nucleo.crear("span", "", titulo),
        nucleo.crear("strong", "", "RAG básico: " + basico),
        nucleo.crear("strong", "", "CRAG: " + crag),
        nucleo.crear("p", "nota", ayuda)
      );
      return tarjeta;
    }
    function pintarComparativa(datos) {
      nucleo.limpiar(comparativa);
      comparativa.append(nucleo.crear("h3", "", "RAG básico frente a Corrective RAG"));
      const disponibles = datos && datos.disponibles || [];
      if (disponibles.length > 1) {
        const selectorEjecucion = document.createElement("select");
        selectorEjecucion.setAttribute("aria-label", "Seleccionar comparativa persistida");
        disponibles.forEach(function (item) {
          const opcion = document.createElement("option");
          opcion.value = item.id;
          const procedencia = item.procedencia && item.procedencia.tipo === "correccion_crag" ? "CRAG corregido" : "comparativa original";
          opcion.textContent = item.id + " — " + procedencia;
          opcion.selected = item.id === datos.id;
          selectorEjecucion.append(opcion);
        });
        selectorEjecucion.addEventListener("change", function () {
          comparativaSeleccionada = selectorEjecucion.value;
          cargarComparativa();
        });
        comparativa.append(selectorEjecucion);
      }
      if (datos && datos.procedencia && datos.procedencia.tipo === "correccion_crag") {
        comparativa.append(nucleo.crear(
          "p",
          "nota",
          "CRAG corregido. RAG básico reutilizado de " + datos.procedencia.referencia_id + " sin nuevas llamadas. Ejecución " + (datos.modo_ejecucion || "no indicada") + "."
        ));
      }
      if (!datos) {
        comparativa.append(nucleo.crear("p", "vacio", "Cargando la comparativa…"));
        return;
      }
      const distribucion = datos.distribucion || {};
      const total = (datos.casos || []).length;
      comparativa.append(nucleo.crear(
        "p",
        "meta",
        "Top-K " + (datos.top_k || 4) + " para ambos sistemas. " + total + " preguntas: " + (distribucion.interna || 0) + " internas, " + (distribucion.externa || 0) + " externas y " + (distribucion.ambigua || 0) + " ambiguas o fuera de tema. Golden Set " + (datos.version_golden || "no indicado") + ". Estado: " + etiquetaEjecucion(datos.estado) + ". Progreso: " + ((datos.progreso && datos.progreso.hechas) || 0) + " / " + ((datos.progreso && datos.progreso.total) || total * 2) + "."
      ));
      const completa = datos.estado === "persistida" && datos.progreso && datos.progreso.completa === true;
      const lanzar = nucleo.crear("button", "principal", completa ? "Comparativa ya persistida" : datos.estado === "incompleta" ? "Reanudar comparativa" : "Ejecutar comparativa real");
      lanzar.type = "button";
      lanzar.disabled = comparativaEnCurso || completa;
      lanzar.addEventListener("click", async function () {
        const casos = (datos.casos || []).length;
        const aceptado = globalThis.confirm("Se ejecutarán como máximo " + casos + " preguntas en RAG básico y " + casos + " en CRAG. Las ya persistidas no se repiten. Son llamadas reales a Gemini y, si procede, a búsqueda web. ¿Confirmas?");
        if (!aceptado) {
          return;
        }
        comparativaEnCurso = true;
        lanzar.disabled = true;
        try {
          const respuesta = await nucleo.solicitar("/api/evaluacion/comparativa", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ empresa_id: estado.empresaId, confirmar: true })
          }, null);
          pintarComparativa(respuesta);
          nucleo.anunciar("Comparativa persistida.");
        } catch (fallo) {
          comparativa.append(nucleo.crear("p", "error", nucleo.mensajeError(fallo)));
        } finally {
          comparativaEnCurso = false;
          if (lanzar.isConnected) {
            lanzar.disabled = completa;
          }
        }
      });
      comparativa.append(lanzar, nucleo.crear("p", "nota", datos.aviso || "Los estados pendientes no equivalen a cero."));
      comparativa.append(nucleo.segmento([
        { valor: "asistida", texto: "Revisión asistida" },
        { valor: "automatica", texto: "Evaluación automática" }
      ], modoValoracion, function (valor) {
        modoValoracion = valor;
        pintarComparativa(datos);
      }, "Modo de valoración"));
      comparativa.append(nucleo.crear(
        "p",
        "nota",
        modoValoracion === "asistida"
          ? "Revisión asistida, no validación humana independiente. Los pendientes se conservan y no se convierten en negativos."
          : "Evaluación automática original. No modifica ni sustituye las valoraciones de la revisión asistida."
      ));
      const tarjetas = nucleo.crear("div", "golden");
      const ayudaModo = modoValoracion === "asistida"
        ? "Usa la revisión asistida. Un pendiente no es un no."
        : "Usa la evaluación automática original.";
      [
        ["Preguntas evaluadas", "Solo cuenta una ejecución real. Antes de ejecutarla permanece pendiente.", "evaluadas"],
        ["Respuestas correctas", ayudaModo, "correctas"],
        ["Citación válida", "No aplicable no entra en el denominador. " + ayudaModo, "citas"],
        ["Información inventada", "No se publica un cero si el campo sigue pendiente. " + ayudaModo, "alucinaciones"],
        ["Abstenciones", "Una terminación por error no cuenta como abstención justificada.", "abstenciones"],
        ["Tiempo medio", "Solo existe si hay una ejecución real persistida.", "tiempo"]
      ].forEach(function (par) {
        tarjetas.append(tarjetaDoble(par[0], par[1], valorSistema(datos, "basico", par[2]), valorSistema(datos, "crag", par[2])));
      });
      comparativa.append(tarjetas);
      const filtros = nucleo.crear("div", "filtros-comparativa");
      const selectorCategoria = document.createElement("select");
      selectorCategoria.setAttribute("aria-label", "Filtrar por categoría");
      [["todas", "Todas las categorías"], ["interna", "Interna"], ["externa", "Externa"], ["ambigua", "Ambigua"]].forEach(function (par) {
        const opcion = document.createElement("option");
        opcion.value = par[0];
        opcion.textContent = par[1];
        opcion.selected = filtroCategoria === par[0];
        selectorCategoria.append(opcion);
      });
      const selectorEstado = document.createElement("select");
      selectorEstado.setAttribute("aria-label", "Filtrar por estado");
      [["todos", "Todos los estados"], ["pendiente", "Pendiente"], ["resuelta", "Con juicio automático"], ["error", "Error"]].forEach(function (par) {
        const opcion = document.createElement("option");
        opcion.value = par[0];
        opcion.textContent = par[1];
        opcion.selected = filtroEstado === par[0];
        selectorEstado.append(opcion);
      });
      selectorCategoria.addEventListener("change", function () {
        filtroCategoria = selectorCategoria.value;
        pintarComparativa(datos);
      });
      selectorEstado.addEventListener("change", function () {
        filtroEstado = selectorEstado.value;
        pintarComparativa(datos);
      });
      filtros.append(selectorCategoria, selectorEstado);
      comparativa.append(filtros);
      const contenedorTabla = nucleo.crear("div", "tabla-contenedor");
      const tabla = document.createElement("table");
      tabla.className = "tabla-metricas tabla-comparativa";
      const cabecera = document.createElement("thead");
      const grupos = document.createElement("tr");
      ["ID", "Categoría", "Pregunta"].forEach(function (texto) {
        const celda = document.createElement("th");
        celda.textContent = texto;
        celda.rowSpan = 2;
        grupos.append(celda);
      });
      ["RAG básico", "Corrective RAG"].forEach(function (texto) {
        const celda = document.createElement("th");
        celda.textContent = texto;
        celda.colSpan = 3;
        grupos.append(celda);
      });
      const subgrupos = document.createElement("tr");
      ["Correcta", "Cita válida", "Información inventada", "Correcta", "Cita válida", "Información inventada"].forEach(function (texto) {
        subgrupos.append(nucleo.crear("th", "", texto));
      });
      cabecera.append(grupos, subgrupos);
      tabla.append(cabecera);
      const cuerpo = document.createElement("tbody");
      (datos.casos || []).filter(function (caso) {
        if (filtroCategoria !== "todas" && caso.categoria !== filtroCategoria) {
          return false;
        }
        const juicios = [caso.basico || {}, caso.crag || {}];
        if (filtroEstado === "pendiente") {
          return juicios.some(function (juicio) {
            return campoVisible(juicio, "respuesta_correcta") === "pendiente"
              || campoVisible(juicio, "citacion_valida") === "pendiente"
              || campoVisible(juicio, "informacion_inventada") === "pendiente";
          });
        }
        if (filtroEstado === "resuelta") {
          return juicios.some(function (juicio) {
            return campoVisible(juicio, "respuesta_correcta") === "si" || campoVisible(juicio, "respuesta_correcta") === "no";
          });
        }
        if (filtroEstado === "error") {
          return juicios.some(function (juicio) { return juicio.juicio === "error" || contratos.cierreDeJuicio(juicio) === "error"; });
        }
        return true;
      }).forEach(function (caso) {
        const fila = document.createElement("tr");
        [
          caso.id,
          etiquetaCategoria(caso.categoria),
          caso.pregunta || ""
        ].forEach(function (texto) {
          fila.append(nucleo.crear("td", "", texto));
        });
        ["basico", "crag"].forEach(function (sistema) {
          const juicio = caso[sistema] || {};
          ["respuesta_correcta", "citacion_valida", "informacion_inventada"].forEach(function (campo) {
            const celda = nucleo.crear("td", "");
            celda.append(document.createTextNode(contratos.etiquetaJuicio(campoVisible(juicio, campo))));
            if (campo === "respuesta_correcta") {
              const cierre = contratos.cierreDeJuicio(juicio);
              if (cierre === "error") {
                celda.append(nucleo.crear("p", "meta", "Terminación por error"));
              } else if (cierre === "abstencion") {
                celda.append(nucleo.crear("p", "meta", "Abstención justificada"));
              }
            }
            fila.append(celda);
          });
        });
        cuerpo.append(fila);
        const detalle = document.createElement("tr");
        const celda = document.createElement("td");
        celda.colSpan = 9;
        const boton = nucleo.crear("button", "boton-texto", "Detalle de " + caso.id);
        boton.type = "button";
        boton.setAttribute("aria-expanded", "false");
        const panel = nucleo.crear("div", "detalle-caso");
        panel.hidden = true;
        ["basico", "crag"].forEach(function (sistema) {
          const juicio = caso[sistema] || {};
          const clave = sistema === "basico" ? "rag_basico" : "crag";
          panel.append(nucleo.crear(
            "p",
            "",
            (sistema === "basico" ? "RAG básico" : "CRAG") + ": " + contratos.etiquetaContrato(caso.contrato && caso.contrato[clave]) + ". Abstención: " + (juicio.abstencion === true ? "Sí" : juicio.abstencion === false ? "No" : "Pendiente") + ". Duración: " + (typeof juicio.tiempo_s === "number" ? nucleo.formatearDuracion(juicio.tiempo_s) : "—") + "."
          ));
          if (juicio.respuesta) {
            panel.append(nucleo.crear("p", "texto-largo", juicio.respuesta));
          }
          const traza = juicio.instrumentacion && juicio.instrumentacion.traza;
          if (traza) {
            const errores = Array.isArray(traza.errores) ? traza.errores.length : 0;
            panel.append(nucleo.crear(
              "p",
              "meta",
              "Ruta: " + (traza.ruta || "no registrada") + ". Decisión: " + (traza.decision || "no registrada") + ". Gemini: " + (typeof traza.llamadas_gemini === "number" ? traza.llamadas_gemini : "no disponible") + ". Tavily: " + (sistema === "basico" ? "No aplicable" : (typeof traza.busquedas_externas === "number" ? traza.busquedas_externas : "no disponible")) + ". " + (traza.ruta === "error" || errores ? "Terminación por error, distinta de una abstención normal." : "Sin terminación por error.")
            ));
            const citas = [];
            (traza.citados_internos || []).forEach(function (fuente) {
              if (fuente && fuente.documento_id) {
                citas.push(fuente.documento_id + "#" + fuente.numero);
              }
            });
            (traza.citados_externos || []).forEach(function (url) {
              if (typeof url === "string") {
                citas.push(url);
              }
            });
            (juicio.fuentes || []).forEach(function (fuente) {
              const texto = fuente && fuente.url ? fuente.url : fuente && fuente.documento_id ? fuente.documento_id + "#" + fuente.numero : "";
              if (texto && citas.indexOf(texto) === -1) {
                citas.push(texto);
              }
            });
            panel.append(nucleo.crear("p", "meta", citas.length ? "Citas: " + citas.join(", ") : "Citas: ninguna registrada."));
          }
          if (juicio.revision && juicio.revision.estado === "revisada") {
            panel.append(nucleo.crear(
              "p",
              "nota",
              "Revisión asistida: correcta " + contratos.etiquetaJuicio(juicio.revision.respuesta_correcta) + ", cita " + contratos.etiquetaJuicio(juicio.revision.citacion_valida) + ", inventada " + contratos.etiquetaJuicio(juicio.revision.informacion_inventada) + ". " + (juicio.revision.observacion || "")
            ));
          } else if (typeof juicio.tiempo_s === "number") {
            panel.append(nucleo.crear("p", "nota", "Revisión semántica pendiente. El juicio automático no verifica la fidelidad de una respuesta generada."));
          }
          if (datos.ejecucion_real === true && acciones && typeof acciones.verPipeline === "function" && (typeof juicio.tiempo_s === "number" || typeof juicio.respuesta === "string")) {
            const casoMotor = {
              id: caso.id,
              pregunta: caso.pregunta,
              empresa_id: datos.empresa_id,
              basico: caso.basico,
              crag: caso.crag
            };
            const ejecucion = contratos.ejecucionDeEvaluacion(casoMotor, sistema);
            if (ejecucion) {
              const ver = nucleo.crear("button", "boton-texto", "Ver pipeline");
              ver.type = "button";
              ver.setAttribute("aria-label", "Ver pipeline de " + (sistema === "crag" ? "Corrective RAG" : "RAG básico") + " para " + caso.id);
              ver.addEventListener("click", function () {
                acciones.verPipeline(ejecucion);
              });
              panel.append(ver);
            }
          }
        });
        if (caso.respuesta_esperada) {
          panel.append(nucleo.crear("p", "nota", "Criterio esperado: " + caso.respuesta_esperada));
        }
        (caso.criterios_alucinacion || []).forEach(function (criterio) {
          panel.append(nucleo.crear("p", "nota", "Alucinación: " + criterio));
        });
        (caso.referencias_oficiales || []).forEach(function (ref) {
          if (!contratos.urlPublica(ref.url)) {
            return;
          }
          const enlace = document.createElement("a");
          enlace.href = ref.url;
          enlace.textContent = ref.url;
          enlace.rel = "noopener noreferrer";
          enlace.target = "_blank";
          panel.append(enlace);
        });
        boton.addEventListener("click", function () {
          panel.hidden = !panel.hidden;
          boton.setAttribute("aria-expanded", panel.hidden ? "false" : "true");
        });
        celda.append(boton, panel);
        detalle.append(celda);
        cuerpo.append(detalle);
      });
      tabla.append(cuerpo);
      contenedorTabla.append(tabla);
      comparativa.append(contenedorTabla);
    }
    async function cargarComparativa() {
      const empresaId = estado.empresaId;
      if (!contratos.empresaAdmitida(empresaId)) {
        return;
      }
      pintarComparativa(null);
      try {
        const consulta = comparativaSeleccionada ? "&comparativa_id=" + encodeURIComponent(comparativaSeleccionada) : "";
        const datos = await nucleo.solicitar("/api/evaluacion/comparativa?empresa_id=" + empresaId + consulta, {}, null);
        if (datos && datos.empresa_id === empresaId) {
          pintarComparativa(datos);
        }
      } catch (fallo) {
        nucleo.limpiar(comparativa);
        comparativa.append(nucleo.crear("p", "error", nucleo.mensajeError(fallo)));
      }
    }
    async function cargarReranking() {
      nucleo.limpiar(reranking);
      reranking.append(
        nucleo.crear("h3", "", "Reranking local"),
        nucleo.crear("p", "nota", "Revisión asistida de recuperación. No ejecuta consultas ni llama a Gemini o Tavily.")
      );
      try {
        const datos = await nucleo.solicitar("/api/evaluacion/reranking", {}, null);
        if (!datos || datos.estado !== "persistida" || !datos.resumen) {
          reranking.append(nucleo.crear("p", "vacio", "No hay una evaluación de reranking persistida. No se inventan métricas."));
          return;
        }
        const tabla = document.createElement("table");
        tabla.className = "tabla-metricas";
        const cabecera = document.createElement("tr");
        ["Sistema", "Precision@4", "Recall@4", "MRR@4", "nDCG@4"].forEach(function (texto) {
          cabecera.append(nucleo.crear("th", "", texto));
        });
        tabla.append(cabecera);
        ["coseno", "reranking"].forEach(function (sistema) {
          const metricas = datos.resumen[sistema] || {};
          const fila = document.createElement("tr");
          [sistema, metricas.precision_4, metricas.recall_4, metricas.mrr_4, metricas.ndcg_4].forEach(function (valor, indice) {
            fila.append(nucleo.crear("td", "", indice === 0 ? String(valor) : (typeof valor === "number" ? valor.toFixed(4) : "—")));
          });
          tabla.append(fila);
        });
        reranking.append(tabla);
        const recall = datos.resumen.recall_10_medio;
        reranking.append(nucleo.crear("p", "meta", "Recall@10 medio: " + (typeof recall === "number" ? recall.toFixed(4) : "—") + ". Una mejora de recuperación no demuestra mejores respuestas finales."));
      } catch (fallo) {
        reranking.append(nucleo.crear("p", "error", nucleo.mensajeError(fallo)));
      }
    }
    pintarContexto();
    pintar(resultado, estado.evaluaciones[estado.empresaId]);
    cargarComparativa();
    cargarReranking();
    return { render: function () {
      pintarContexto();
      pintar(resultado, estado.evaluaciones[estado.empresaId]);
      pintarGolden();
      cargarComparativa();
      cargarReranking();
    } };
  }

  raiz.EvaluacionRAG = { montar: montar };
})(typeof globalThis !== "undefined" ? globalThis : this);
