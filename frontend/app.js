"use strict";

(function () {
  const contratos = window.ContratosRAG;
  const nucleo = window.NucleoRAG;
  const estado = nucleo.crearEstado();
  const RUTAS_API = {
    consulta: "/api/consulta",
    recuperacion: "/api/recuperacion",
    documentos: "/api/documentos",
    estadisticas: "/api/estadisticas",
    aislamiento: "/api/aislamiento",
    health: "/api/health",
    empresas: "/api/empresas"
  };
  window.RutasAPI = RUTAS_API;
  const secciones = {
    chat: document.getElementById("seccion-chat"),
    conocimiento: document.getElementById("seccion-conocimiento"),
    pipeline: document.getElementById("seccion-pipeline"),
    evaluacion: document.getElementById("seccion-evaluacion")
  };
  const botones = Array.from(document.querySelectorAll(".nav-principal button"));
  const menu = document.getElementById("boton-menu");
  const navegacion = document.getElementById("navegacion-principal");
  const tema = document.getElementById("boton-tema");
  const vistas = {};

  document.getElementById("logotipo").append(nucleo.icono("logo"));
  document.querySelectorAll("[data-icono]").forEach(function (nodo) {
    nodo.append(nucleo.icono(nodo.dataset.icono));
  });

  function ajustarCabecera() {
    const cabecera = document.querySelector(".cabecera");
    if (cabecera) {
      document.documentElement.style.setProperty("--alto-cabecera", cabecera.offsetHeight + "px");
    }
  }

  function mostrar(nombre) {
    estado.seccion = nombre;
    Object.keys(secciones).forEach(function (clave) {
      secciones[clave].hidden = clave !== nombre;
    });
    ajustarCabecera();
    window.requestAnimationFrame(function () {
      const destino = secciones[nombre];
      const alto = document.querySelector(".cabecera").offsetHeight;
      const arriba = destino.getBoundingClientRect().top + window.scrollY - alto - 8;
      window.scrollTo({ top: Math.max(0, arriba), left: 0, behavior: "auto" });
    });
    botones.forEach(function (boton) {
      if (boton.dataset.seccion === nombre) {
        boton.setAttribute("aria-current", "page");
      } else {
        boton.removeAttribute("aria-current");
      }
    });
    if (nombre === "conocimiento") {
      vistas.conocimiento.cargar();
    }
    if (nombre === "pipeline") {
      vistas.pipeline.render();
    }
    if (nombre === "evaluacion") {
      vistas.evaluacion.render();
    }
    if (window.FragmentosRAG) {
      window.FragmentosRAG.cerrarPreview(false);
    }
    nucleo.anunciar("Sección " + nombre + " activa.");
  }

  ajustarCabecera();
  window.addEventListener("resize", ajustarCabecera);
  vistas.chat = window.ChatRAG.montar(secciones.chat, estado, {
    abrirDocumento: function (documentoId, numero) {
      estado.documentoActivo[estado.empresaId] = documentoId;
      estado.fragmentoDestacado[estado.empresaId] = documentoId + ":" + numero;
      mostrar("conocimiento");
      vistas.conocimiento.abrir(documentoId);
    },
    verPipeline: function (entrada) {
      vistas.pipeline.abrir(entrada);
      mostrar("pipeline");
    }
  });
  vistas.conocimiento = window.CatalogoRAG.montar(secciones.conocimiento, estado);
  vistas.pipeline = window.PipelineRAG.montar(secciones.pipeline, estado);
  vistas.evaluacion = window.EvaluacionRAG.montar(secciones.evaluacion, estado, {
    verPipeline: function (entrada) {
      vistas.pipeline.abrir(entrada);
      mostrar("pipeline");
    }
  });
  botones.forEach(function (boton) {
    boton.addEventListener("click", function () {
      mostrar(boton.dataset.seccion);
      if (navegacion) {
        navegacion.classList.remove("abierta");
      }
      if (menu) {
        menu.setAttribute("aria-expanded", "false");
      }
    });
  });
  if (menu && navegacion) {
    menu.addEventListener("click", function () {
      const abierta = navegacion.classList.toggle("abierta");
      menu.setAttribute("aria-expanded", abierta ? "true" : "false");
    });
  }
  const selectoresEmpresa = Array.from(document.querySelectorAll(".selector-empresa-control"));
  nucleo.sincronizarTema(tema);
  tema.addEventListener("click", function () { nucleo.alternarTema(tema); });

  function poblarEmpresas(empresas) {
    selectoresEmpresa.forEach(function (selector) {
      nucleo.limpiar(selector);
      empresas.forEach(function (empresa) {
        const opcion = document.createElement("option");
        opcion.value = String(empresa.id);
        opcion.textContent = empresa.nombre;
        selector.append(opcion);
      });
    });
  }

  function sincronizarSelectores(empresaId) {
    selectoresEmpresa.forEach(function (selector) {
      selector.value = String(empresaId);
    });
  }

  selectoresEmpresa.forEach(function (selector) {
    selector.addEventListener("change", cambiarEmpresa);
  });

  function cambiarEmpresa() {
    const empresaId = Number(this.value);
    if (!contratos.empresaAdmitida(empresaId) || empresaId === estado.empresaId) {
      return;
    }
    nucleo.cambiarEmpresa(estado, empresaId);
    sincronizarSelectores(empresaId);
    vistas.chat.render();
    vistas.pipeline.render();
    vistas.evaluacion.render();
    if (estado.seccion === "conocimiento") {
      vistas.conocimiento.cargar();
    }
    nucleo.anunciar("Empresa cambiada. Las respuestas pendientes de otra empresa no se muestran.");
  }

  function saludValida(salud) {
    return contratos.esObjeto(salud)
      && (salud.estado === "ok" || salud.estado === "no_disponible")
      && contratos.esObjeto(salud.postgresql)
      && typeof salud.postgresql.conectado === "boolean"
      && salud.postgresql.administrador === false
      && salud.gemini_comprobado === false
      && typeof salud.aviso === "string";
  }

  async function arrancar() {
    const control = nucleo.registrar(estado, new AbortController());
    const saludNodo = document.getElementById("estado-salud");
    try {
      const [salud, empresas] = await Promise.all([
        nucleo.solicitar(RUTAS_API.health, {}, control.signal),
        nucleo.solicitar(RUTAS_API.empresas, {}, control.signal)
      ]);
      if (!saludValida(salud) || !contratos.esObjeto(empresas) || !Array.isArray(empresas.empresas)) {
        throw new Error("invalida");
      }
      const apiOk = salud.estado === "ok" && salud.postgresql.conectado === true;
      saludNodo.textContent = apiOk ? "API local disponible" : "API local no disponible";
      saludNodo.className = "estado-conexion " + (apiOk ? "salud-ok" : "salud-error");
      estado.empresas = empresas.empresas.filter(function (empresa) {
        return contratos.empresaAdmitida(empresa.id) && typeof empresa.nombre === "string";
      });
      poblarEmpresas(estado.empresas);
      if (estado.empresas.length) {
        nucleo.cambiarEmpresa(estado, estado.empresas[0].id);
        sincronizarSelectores(estado.empresaId);
        vistas.chat.render();
      }
    } catch (fallo) {
      if (fallo && fallo.name === "AbortError") {
        return;
      }
      saludNodo.textContent = nucleo.mensajeError(fallo);
      saludNodo.className = "estado-conexion salud-error";
    } finally {
      nucleo.liberar(estado, control);
    }
  }

  const dialogo = document.getElementById("dialogo-aislamiento");
  const panel = document.getElementById("contenido-aislamiento");
  const formulario = nucleo.crear("form", "formulario");
  const ejecutar = nucleo.crear("button", "principal", "Ejecutar demostración");
  ejecutar.type = "submit";
  const salida = nucleo.crear("div", "");
  formulario.append(
    nucleo.crear("p", "nota", "Compara las empresas 1 y 2 con la pregunta fijada por el servidor. El navegador no envía esa pregunta ni autentica al usuario."),
    ejecutar
  );
  panel.append(formulario, salida);
  document.getElementById("boton-aislamiento").addEventListener("click", function () {
    if (typeof dialogo.showModal === "function") {
      dialogo.showModal();
    }
  });
  formulario.addEventListener("submit", async function (evento) {
    evento.preventDefault();
    ejecutar.disabled = true;
    nucleo.limpiar(salida);
    salida.append(nucleo.crear("p", "cargando", "Comprobando aislamiento. Este texto no simula etapas internas."));
    const control = nucleo.registrar(estado, new AbortController());
    try {
      const datos = await nucleo.solicitar(RUTAS_API.aislamiento, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}"
      }, control.signal);
      nucleo.limpiar(salida);
      if (!contratos.esObjeto(datos) || typeof datos.pregunta !== "string" || !Array.isArray(datos.empresas) || typeof datos.aislamiento_verificado !== "boolean" || typeof datos.resultado_global !== "string" || typeof datos.duracion_s !== "number") {
        throw new Error("invalida");
      }
      salida.append(
        nucleo.crear("p", "nota", "Pregunta ejecutada por el servidor: " + datos.pregunta),
        nucleo.crear("p", "meta", "Aislamiento verificado: " + (datos.aislamiento_verificado ? "sí" : "no")),
        nucleo.crear("p", "meta", "Resultado global: " + datos.resultado_global),
        nucleo.crear("p", "meta", "Duración medida: " + nucleo.formatearDuracion(datos.duracion_s))
      );
      datos.empresas.forEach(function (resultado) {
        if (!contratos.esObjeto(resultado)) {
          return;
        }
        const ficha = nucleo.crear("article", "fragmento");
        ficha.append(
          nucleo.crear("h3", "", resultado.nombre_empresa || "Empresa"),
          nucleo.crear("p", "texto-largo", typeof resultado.respuesta === "string" ? resultado.respuesta : ""),
          nucleo.crear("p", "meta", "Propios: " + resultado.fragmentos_propios + " · Ajenos: " + resultado.fragmentos_ajenos)
        );
        salida.append(ficha);
      });
    } catch (fallo) {
      if (fallo && fallo.name === "AbortError") {
        return;
      }
      nucleo.limpiar(salida);
      salida.append(nucleo.crear("p", "error", nucleo.mensajeError(fallo)));
    } finally {
      nucleo.liberar(estado, control);
      ejecutar.disabled = false;
    }
  });

  mostrar("chat");
  arrancar();
})();
