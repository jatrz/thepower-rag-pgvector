"""Validaciones puras de Corrective RAG.

Los documentos y los extractos web son datos. Estas funciones no llaman a
Gemini, PostgreSQL ni a ningún proveedor.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from urllib.parse import urlsplit

from src.crag.estado import (
    EvaluacionFragmento,
    FragmentoEstado,
    FuenteExterna,
    FuenteInterna,
    ResultadoExternoEstado,
)
from src.rag import SIN_INFORMACION

_PALABRA = re.compile(r"[0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+(?:[.\-][0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+)*")
_FUNCIONALES = frozenset(
    """
    a al algo alguna algunas alguno algunos ante aunque bajo cada como con contra
    cual cuales cuál cuáles cualquier cualquiera cuando cuándo cuyo cuya de del
    desde donde dónde durante el ella ellas ello ellos en entre es esa esas ese
    esos esta estas este estos ha hacia hasta hay la las le les lo los mas más me
    mediante mi mis mismo misma mientras muy no nos o otra otro otras otros para
    pero por porque puede pueden que qué se según segun ser si sin solo son sobre
    su sus tambien también te tiene tienen tras tu tus un una unas unos y ya the of
    """.split()
)
_MAX_EXTRACTO = 2000
_MAX_URL = 500
_PRIVADO = re.compile(
    r"(tvly-[A-Za-z0-9]|postgres(?:ql)?://|password\s*=|api[_-]?key|"
    r"BEGIN PRIVATE KEY|RAG_EMPRESA_\d+_PASSWORD|POSTGRES_PASSWORD|"
    r"<<<FRAGMENTO>>>|<<<WEB>>>|://[^/\s]+:[^/\s]+@)",
    re.IGNORECASE,
)
_TERMINOS_BUSQUEDA = frozenset(
    {
        "politica", "politicas", "condicion", "condiciones", "requisito", "requisitos",
        "norma", "normas", "normativa", "reglamento", "informacion", "oficial", "oficiales",
        "publica", "publico", "publicado", "publicada", "vigente", "actual", "consulta",
        "buscar", "busqueda", "fuente", "fuentes", "documento", "documentos", "servicio",
        "servicios", "transporte", "web", "pagina", "sitio", "horario", "horarios",
        "precio", "coste", "importe", "tarifa", "acceso", "accesos", "entrada", "entradas",
        "ubicacion", "direccion", "localizacion", "emplazamiento", "estacion", "apeadero",
        "parada", "linea", "lineas", "plano", "mapa", "apertura", "aperturas",
        "devolucion", "devoluciones", "reembolso", "reembolsos", "reintegro",
    }
)
_SUFIJOS = (
    "ciones", "cion", "siones", "sion", "idades", "idad", "mente",
    "arse", "erse", "irse",
    "iendo", "ando", "ados", "adas", "idos", "idas", "ado", "ada", "ido", "ida",
    "tud", "es", "ar", "er", "ir", "s",
)
_IDENTIFICADOR_INTERNO = re.compile(r"\b(?:eh|evt)-[a-z0-9][\w-]*", re.IGNORECASE)
_SINONIMOS = {
    "precio": frozenset({"coste", "importe", "tarifa", "precio"}),
    "cuesta": frozenset({"precio", "coste", "importe", "tarifa", "cuesta"}),
    "cuanto": frozenset({"precio", "coste", "importe", "tarifa"}),
    "entrada": frozenset({"acceso", "taquilla", "entrada", "entradas", "devolucion", "reembolso"}),
    "entradas": frozenset({"acceso", "taquilla", "entrada", "entradas", "devolucion", "reembolso"}),
    "devolucion": frozenset({"reembolso", "reembolsos", "reintegro", "devoluciones", "devolucion"}),
    "reembolso": frozenset({"devolucion", "devoluciones", "reintegro", "reembolso"}),
    "horario": frozenset({"horarios", "horario", "apertura", "aperturas"}),
    "horarios": frozenset({"horario", "horarios", "apertura", "aperturas"}),
    "acceso": frozenset({"entrada", "accesos", "acceso"}),
    "accesos": frozenset({"entrada", "acceso", "accesos"}),
    "prohibido": frozenset({"prohibidos", "prohibicion", "restriccion", "restricciones", "prohibido"}),
    "prohibidos": frozenset({"prohibido", "prohibicion", "restriccion", "prohibidos"}),
    "ubicacion": frozenset({"direccion", "localizacion", "emplazamiento", "ubicacion"}),
    "direccion": frozenset({"ubicacion", "localizacion", "emplazamiento", "direccion"}),
    "donde": frozenset({"ubicacion", "direccion", "localizacion"}),
    "estacion": frozenset({"apeadero", "parada", "estacion"}),
    "apeadero": frozenset({"estacion", "parada", "apeadero"}),
    "linea": frozenset({"lineas", "linea"}),
    "plano": frozenset({"mapa", "plano"}),
    "oficial": frozenset({"vigente", "oficial"}),
    "accesible": frozenset({"accesibilidad", "accesible"}),
    "accesibilidad": frozenset({"accesible", "accesibilidad"}),
    "antelacion": frozenset({"plazo", "anticipacion", "antelacion"}),
    "dura": frozenset({"duracion", "vigencia", "dura"}),
    "reemision": frozenset({"reemitir", "reemision"}),
    "descuenta": frozenset({"descuento", "descuenta"}),

}


class ValidacionCragError(ValueError):
    """La salida no puede aceptarse sin inventar evidencia."""


def fragmento_desde_objeto(valor: object) -> FragmentoEstado:
    """Acepta el resultado de recuperación o un diccionario de prueba."""
    if isinstance(valor, Mapping):
        datos = valor
    else:
        datos = {
            "empresa_id": getattr(valor, "empresa_id", None),
            "documento_id": getattr(valor, "documento_id", None),
            "titulo": getattr(valor, "titulo", None),
            "numero": getattr(valor, "numero", None),
            "texto": getattr(valor, "texto", None),
            "similitud": getattr(valor, "similitud", None),
        }
    empresa_id = datos.get("empresa_id")
    documento_id = datos.get("documento_id")
    titulo = datos.get("titulo")
    numero = datos.get("numero")
    texto = datos.get("texto")
    similitud = datos.get("similitud")
    if type(empresa_id) is not int or not isinstance(documento_id, str) or not documento_id.strip():
        raise ValidacionCragError("Un fragmento recuperado no identifica su empresa y documento.")
    if not isinstance(titulo, str) or not titulo.strip():
        raise ValidacionCragError("Un fragmento recuperado no tiene título.")
    if type(numero) is not int or isinstance(numero, bool) or numero < 1:
        raise ValidacionCragError("Un fragmento recuperado no tiene un número válido.")
    if not isinstance(texto, str) or not texto.strip():
        raise ValidacionCragError("Un fragmento recuperado no tiene texto.")
    if isinstance(similitud, bool) or not isinstance(similitud, (int, float)):
        raise ValidacionCragError("Un fragmento recuperado no tiene similitud numérica.")
    return {
        "empresa_id": empresa_id,
        "documento_id": documento_id.strip(),
        "titulo": titulo.strip(),
        "numero": numero,
        "texto": texto,
        "similitud": float(similitud),
    }


def validar_evaluaciones(
    datos: object,
    fragmentos: Sequence[FragmentoEstado],
) -> tuple[EvaluacionFragmento, ...]:
    """Exige exactamente una clasificación booleana por fragmento recuperado."""
    if not isinstance(datos, Mapping):
        raise ValidacionCragError("La evaluación estructurada no es un objeto.")
    crudas = datos.get("evaluaciones")
    if not isinstance(crudas, list):
        raise ValidacionCragError("La evaluación estructurada no contiene la lista esperada.")
    if len(crudas) != len(fragmentos):
        raise ValidacionCragError("La evaluación no cubre exactamente los fragmentos recuperados.")
    esperadas = {(fragmento["documento_id"], fragmento["numero"]) for fragmento in fragmentos}
    vistas: set[tuple[str, int]] = set()
    evaluaciones: list[EvaluacionFragmento] = []
    for cruda in crudas:
        if not isinstance(cruda, Mapping):
            raise ValidacionCragError("Una evaluación individual no es un objeto.")
        documento_id = cruda.get("documento_id")
        numero = cruda.get("numero")
        relevante = cruda.get("relevante")
        if not isinstance(documento_id, str) or type(numero) is not int or isinstance(numero, bool):
            raise ValidacionCragError("Una evaluación no identifica un fragmento recuperado.")
        if type(relevante) is not bool:
            raise ValidacionCragError("La relevancia debe ser un valor booleano explícito.")
        clave = (documento_id, numero)
        if clave not in esperadas or clave in vistas:
            raise ValidacionCragError("La evaluación repite, omite o inventa un fragmento.")
        vistas.add(clave)
        evaluaciones.append(
            {"documento_id": documento_id, "numero": numero, "relevante": relevante}
        )
    if vistas != esperadas:
        raise ValidacionCragError("La evaluación no cubre exactamente los fragmentos recuperados.")
    return tuple(evaluaciones)


def abstencion_de_reescritura(consulta: str) -> bool:
    """La frase fija es abstención, no una consulta ni un fallo del validador."""
    return consulta.strip().casefold() == SIN_INFORMACION.casefold()


def reescritura_valida(pregunta: str, consulta: str) -> bool:
    """Admite paráfrasis y términos genéricos, no hechos ni entidades nuevas."""
    if not consulta_externa_permitida(consulta) or abstencion_de_reescritura(consulta):
        return False
    if _identificadores_internos(consulta) - _identificadores_internos(pregunta):
        return False
    if not set(re.findall(r"\d+", consulta)) <= set(re.findall(r"\d+", pregunta)):
        return False
    pregunta_terminos = _terminos(pregunta)
    permitidos = _cierre_lexico(pregunta) | _FUNCIONALES | _TERMINOS_BUSQUEDA
    return all(_termino_fundamentado(termino, pregunta_terminos, permitidos) for termino in _terminos(consulta))


def consulta_externa_permitida(consulta: str) -> bool:
    """Rechaza secretos, documentos internos y consultas que no son texto de búsqueda."""
    if not isinstance(consulta, str) or not consulta.strip() or len(consulta) > 400:
        return False
    minusculas = consulta.casefold()
    if "http://" in minusculas or "https://" in minusculas or "www." in minusculas:
        return False
    return _PRIVADO.search(consulta) is None


def validar_resultados_web(crudos: object) -> tuple[ResultadoExternoEstado, ...]:
    """Acepta solo resultados con URL propia. No rellena ausencias."""
    if not isinstance(crudos, Sequence) or isinstance(crudos, (str, bytes)):
        raise ValidacionCragError("El proveedor no devolvió una secuencia de resultados.")
    vistos: set[str] = set()
    validos: list[ResultadoExternoEstado] = []
    for crudo in crudos:
        titulo = getattr(crudo, "titulo", None)
        url = getattr(crudo, "url", None)
        extracto = getattr(crudo, "extracto", None)
        if isinstance(crudo, Mapping):
            titulo = crudo.get("titulo")
            url = crudo.get("url")
            extracto = crudo.get("extracto")
        if not isinstance(titulo, str) or not titulo.strip():
            raise ValidacionCragError("Un resultado externo no tiene título.")
        if not isinstance(url, str) or not _url_http(url):
            raise ValidacionCragError("Un resultado externo no tiene una URL utilizable.")
        if not isinstance(extracto, str) or not extracto.strip() or len(extracto) > _MAX_EXTRACTO:
            raise ValidacionCragError("Un resultado externo no tiene un extracto utilizable.")
        canonica = _url_canonica(url)
        if canonica in vistos:
            continue
        vistos.add(canonica)
        item: ResultadoExternoEstado = {
            "titulo": titulo.strip(),
            "url": url.strip(),
            "extracto": extracto.strip(),
        }
        contenido = getattr(crudo, "contenido", None)
        puntuacion = getattr(crudo, "puntuacion", None)
        if isinstance(crudo, Mapping):
            contenido = crudo.get("contenido", contenido)
            puntuacion = crudo.get("puntuacion", puntuacion)
        if isinstance(contenido, str) and contenido.strip() and len(contenido) <= _MAX_EXTRACTO:
            item["contenido"] = contenido.strip()
        if isinstance(puntuacion, (int, float)) and not isinstance(puntuacion, bool):
            item["puntuacion"] = float(puntuacion)
        validos.append(item)
    return tuple(validos)


def interpretar_generacion(
    datos: object,
    relevantes: Sequence[FragmentoEstado],
    externos: Sequence[ResultadoExternoEstado],
    empresa_id: int,
) -> tuple[str, tuple[FuenteInterna, ...], tuple[FuenteExterna, ...]]:
    """Acepta solo citas presentes en la evidencia de esta ejecución."""
    if not isinstance(datos, Mapping):
        raise ValidacionCragError("La generación estructurada no es un objeto.")
    respuesta = datos.get("respuesta")
    internas = datos.get("fuentes_internas")
    externas = datos.get("fuentes_externas")
    if not isinstance(respuesta, str) or not respuesta.strip():
        raise ValidacionCragError("La generación no devolvió una respuesta.")
    if not isinstance(internas, list) or not isinstance(externas, list):
        raise ValidacionCragError("La generación no devolvió las listas de fuentes.")
    respuesta_limpia = respuesta.strip()
    if respuesta_limpia == SIN_INFORMACION:
        return SIN_INFORMACION, (), ()
    fuentes_internas = _citas_internas(internas, relevantes, empresa_id)
    fuentes_externas = _citas_externas(externas, externos)
    if not fuentes_internas and not fuentes_externas:
        raise ValidacionCragError("La respuesta no cita evidencia disponible.")
    return respuesta_limpia, fuentes_internas, fuentes_externas


def decision_de_evaluacion(
    fragmentos: Sequence[FragmentoEstado],
    evaluaciones: Sequence[EvaluacionFragmento],
) -> tuple[str, str]:
    """Decide la ruta sin usar la similitud coseno."""
    if not fragmentos:
        return "correctiva", "correctiva: no se recuperaron fragmentos"
    if len(evaluaciones) == len(fragmentos) and all(item["relevante"] is True for item in evaluaciones):
        return "directa", "directa: todos los fragmentos recuperados son relevantes"
    return "correctiva", "correctiva: hay fragmentos irrelevantes o la cobertura no es completa"


def _citas_internas(
    citas: Sequence[object],
    relevantes: Sequence[FragmentoEstado],
    empresa_id: int,
) -> tuple[FuenteInterna, ...]:
    indice = {(fragmento["documento_id"], fragmento["numero"]): fragmento for fragmento in relevantes}
    fuentes: list[FuenteInterna] = []
    vistas: set[tuple[str, int]] = set()
    for cita in citas:
        if not isinstance(cita, Mapping):
            raise ValidacionCragError("Una cita interna no tiene la estructura esperada.")
        documento_id = cita.get("documento_id")
        numero = cita.get("numero")
        if not isinstance(documento_id, str) or type(numero) is not int or isinstance(numero, bool):
            raise ValidacionCragError("Una cita interna no identifica un fragmento relevante.")
        fragmento = indice.get((documento_id, numero))
        if fragmento is None or fragmento["empresa_id"] != empresa_id:
            raise ValidacionCragError("Una cita interna no pertenece a la evidencia relevante.")
        clave = (documento_id, numero)
        if clave in vistas:
            continue
        vistas.add(clave)
        fuentes.append(
            FuenteInterna(
                empresa_id=empresa_id,
                documento_id=documento_id,
                titulo=fragmento["titulo"],
                numero=numero,
            )
        )
    return tuple(fuentes)


def _citas_externas(
    citas: Sequence[object],
    externos: Sequence[ResultadoExternoEstado],
) -> tuple[FuenteExterna, ...]:
    indice = {resultado["url"]: resultado for resultado in externos}
    fuentes: list[FuenteExterna] = []
    vistas: set[str] = set()
    for cita in citas:
        if not isinstance(cita, Mapping):
            raise ValidacionCragError("Una cita externa no tiene la estructura esperada.")
        url = cita.get("url")
        if not isinstance(url, str) or url not in indice:
            raise ValidacionCragError("Una cita externa no pertenece a los resultados recuperados.")
        if url in vistas:
            continue
        vistas.add(url)
        fuentes.append(FuenteExterna(titulo=indice[url]["titulo"], url=url))
    return tuple(fuentes)


def _terminos(texto: str) -> set[str]:
    return {_sin_acentos(coincidencia.group(0).casefold()) for coincidencia in _PALABRA.finditer(texto)}


def _sin_acentos(texto: str) -> str:
    return "".join(
        caracter
        for caracter in unicodedata.normalize("NFKD", texto)
        if not unicodedata.combining(caracter)
    )


def url_externa_valida(url: str) -> bool:
    """Solo admite HTTP(S) público, sin credenciales embebidas."""
    return _url_http(url)


def _url_http(url: str) -> bool:
    if not isinstance(url, str) or not url.strip() or len(url) > _MAX_URL or " " in url:
        return False
    partes = urlsplit(url.strip())
    host = (partes.hostname or "").casefold()
    if partes.scheme not in {"http", "https"} or not host or partes.username or partes.password:
        return False
    if host in {"localhost", "127.0.0.1", "0.0.0.0", "::1"} or host.endswith(".local"):
        return False
    return True


def _cierre_lexico(pregunta: str) -> set[str]:
    terminos = _terminos(pregunta)
    cierre = set(terminos)
    for termino in terminos:
        cierre.update(_SINONIMOS.get(termino, ()))
        cierre.update(_SINONIMOS.get(_raiz(termino), ()))
    return cierre


def _identificadores_internos(texto: str) -> set[str]:
    return {coincidencia.group(0).casefold() for coincidencia in _IDENTIFICADOR_INTERNO.finditer(texto)}


def _termino_fundamentado(termino: str, pregunta: set[str], permitidos: set[str]) -> bool:
    if termino in permitidos:
        return True
    return any(_variante(termino, base) for base in pregunta)


def _variante(termino: str, base: str) -> bool:
    if termino == base:
        return True
    raices = (_raiz(termino), _raiz(base))
    corto, largo = sorted(raices, key=len)
    if len(corto) < 5:
        return False
    if not largo.startswith(corto):
        return False
    return len(largo) - len(corto) <= 3


def _raiz(termino: str) -> str:
    actual = termino
    for _ in range(3):
        reducido = actual
        for sufijo in _SUFIJOS:
            if actual.endswith(sufijo) and len(actual) - len(sufijo) >= 5:
                reducido = actual[: -len(sufijo)]
                break
        if reducido == actual:
            break
        actual = reducido
    if len(actual) >= 6 and actual[-1] in "aeo":
        return actual[:-1]
    return actual


def _url_canonica(url: str) -> str:
    partes = urlsplit(url.strip())
    ruta = partes.path.rstrip("/") or "/"
    return f"{partes.scheme.casefold()}://{partes.netloc.casefold()}{ruta}?{partes.query}"
