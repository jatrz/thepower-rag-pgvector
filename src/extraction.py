"""Extracción y normalización del corpus documental.

Lee el manifiesto de data/corpus y devuelve documentos tipados, sin fragmentar
ni calcular embeddings. No abre PostgreSQL, no consulta variables de entorno y
no llama a Gemini ni a Vertex AI.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from types import MappingProxyType

from pypdf import PdfReader
from pypdf.errors import (
    EmptyFileError,
    FileNotDecryptedError,
    ParseError,
    PdfReadError,
    PdfStreamError,
    PyPdfError,
    WrongPasswordError,
)

RAIZ_PROYECTO = Path(__file__).resolve().parent.parent
DIRECTORIO_CORPUS = RAIZ_PROYECTO / "data" / "corpus"
MANIFIESTO_PREDETERMINADO = DIRECTORIO_CORPUS / "manifest.json"

EMPRESAS = MappingProxyType(
    {
        1: "Hornos Alba",
        2: "Clínica Sonrisa",
        3: "Ruta Norte",
    }
)
FORMATOS = MappingProxyType(
    {
        "pdf": ".pdf",
        "markdown": ".md",
        "txt": ".txt",
    }
)
ORIGENES = frozenset({"existente", "nuevo"})
CAMPOS_MANIFIESTO = frozenset(
    {
        "empresa_id",
        "empresa_nombre",
        "documento_id",
        "titulo",
        "version",
        "categoria",
        "formato",
        "ruta",
        "origen",
    }
)

# Coordenadas y tamaños que escribe scripts/build_corpus.py. No se usan para
# inventar títulos: solo para separar cabecera, pie y metadatos del cuerpo.
_Y_CABECERA = 770.0
_Y_PIE = 50.0
_TAM_TITULO = (15.0, 18.0)
_TAM_SECCION = (11.5, 14.0)
_TAM_CUERPO = (10.0, 11.4)
_SEPARACION_PARRAFO = 16.5

_META_MD = re.compile(
    r"^[-*]\s+\*\*(Empresa|Identificador|Versión|Categoría|Naturaleza):\*\*\s*(.*?)\s*$"
)
_TITULO_MD = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_META_TXT = re.compile(
    r"^(EMPRESA|TITULO|IDENTIFICADOR|VERSION|CATEGORIA|NATURALEZA):\s*(.*?)\s*$"
)
_SECCION_TXT = re.compile(r"^(\d+)\.\s+(\S.*)$")
_SECCION_PDF = re.compile(r"^\d+\.\s+\S")
_CABECERA_PDF = re.compile(r"^Identificador\s+(\S+)\s+·\s+Versión\s+(\S+)$")
_PIE_PDF = re.compile(
    r"^(\S+)\s+·\s+versión\s+(\S+)\s+·\s+documento interno ficticio(?:\s+\d+/\d+)?$"
)
_PAGINA_PDF = re.compile(r"^\d+/\d+$")
_PREFIJOS_PDF = (
    ("Empresa:", "empresa_nombre"),
    ("Identificador documental:", "documento_id"),
    ("Versión documental:", "version"),
    ("Categoría:", "categoria"),
    ("Naturaleza:", None),
)
_CLAVES_MD = {
    "Empresa": "empresa_nombre",
    "Identificador": "documento_id",
    "Versión": "version",
    "Categoría": "categoria",
}
_CLAVES_TXT = {
    "EMPRESA": "empresa_nombre",
    "TITULO": "titulo",
    "IDENTIFICADOR": "documento_id",
    "VERSION": "version",
    "CATEGORIA": "categoria",
}


class ExtraccionError(ValueError):
    """Manifiesto, ruta o documento que no se puede normalizar con seguridad."""


@dataclass(frozen=True, slots=True)
class MetadatosDocumento:
    """Identidad documental tomada del manifiesto, no del cuerpo."""

    empresa_id: int
    empresa_nombre: str
    documento_id: str
    titulo: str
    version: str
    categoria: str
    formato: str
    ruta: str
    origen: str


@dataclass(frozen=True, slots=True)
class SeccionDocumento:
    """Sección reconocida en el formato de origen.

    pagina_inicio y pagina_fin solo se informan cuando el extractor puede
    determinarlas. No se rellenan por aproximación.
    """

    titulo: str
    nivel: int
    texto: str
    pagina_inicio: int | None = None
    pagina_fin: int | None = None


@dataclass(frozen=True, slots=True)
class DocumentoNormalizado:
    """Documento listo para una fase posterior de fragmentación."""

    metadatos: MetadatosDocumento
    texto: str
    secciones: tuple[SeccionDocumento, ...]
    numero_paginas: int | None
    sha256: str


@dataclass(frozen=True, slots=True)
class _LineaPdf:
    pagina: int
    orden: int
    y: float
    tamano: float
    fuente: str
    texto: str


def cargar_manifiesto(ruta: Path = MANIFIESTO_PREDETERMINADO) -> tuple[MetadatosDocumento, ...]:
    """Valida el manifiesto y comprueba que cada archivo es legible y seguro.

    La ruta predeterminada se resuelve desde este módulo, no desde el
    directorio de trabajo. Una ruta relativa explícita se resuelve desde la
    raíz del proyecto.
    """
    ruta_manifiesto = _resolver_manifiesto(ruta)
    base = _directorio_autorizado(ruta_manifiesto)
    datos = _leer_json(ruta_manifiesto)
    if not isinstance(datos, list) or not datos:
        raise ExtraccionError(f"{ruta_manifiesto.name} debe contener una lista no vacía.")

    documentos: list[MetadatosDocumento] = []
    vistos: set[str] = set()
    rutas: set[str] = set()
    for indice, entrada in enumerate(datos):
        contexto = f"{ruta_manifiesto.name}[{indice}]"
        metadatos = _metadatos_desde_entrada(entrada, contexto)
        if metadatos.documento_id in vistos:
            raise ExtraccionError(f"Identificador documental duplicado: {metadatos.documento_id}")
        if metadatos.ruta in rutas:
            raise ExtraccionError(f"Ruta documental duplicada: {metadatos.ruta}")
        vistos.add(metadatos.documento_id)
        rutas.add(metadatos.ruta)
        _resolver_documento(base, metadatos.ruta, metadatos.formato)
        documentos.append(metadatos)
    return tuple(documentos)


def extraer_documento(
    metadatos: MetadatosDocumento,
    directorio: Path | None = None,
) -> DocumentoNormalizado:
    """Extrae y normaliza un documento ya descrito por el manifiesto."""
    if not isinstance(metadatos, MetadatosDocumento):
        raise ExtraccionError("Los metadatos deben ser MetadatosDocumento.")
    _validar_metadatos(metadatos)
    base = DIRECTORIO_CORPUS if directorio is None else _directorio_existente(directorio)
    ruta = _resolver_documento(base, metadatos.ruta, metadatos.formato)
    firma = hashlib.sha256(ruta.read_bytes()).hexdigest()
    if metadatos.formato == "pdf":
        texto, secciones, paginas = _extraer_pdf(ruta, metadatos)
    elif metadatos.formato == "markdown":
        texto, secciones = _extraer_markdown(ruta, metadatos)
        paginas = None
    else:
        texto, secciones = _extraer_txt(ruta, metadatos)
        paginas = None
    texto = normalizar_texto(texto)
    if not texto:
        raise ExtraccionError(f"{metadatos.documento_id} no contiene texto extraíble.")
    return DocumentoNormalizado(
        metadatos=metadatos,
        texto=texto,
        secciones=tuple(secciones),
        numero_paginas=paginas,
        sha256=firma,
    )


def normalizar_texto(texto: str) -> str:
    """Aplica una normalización conservadora sin resumir ni reformular.

    Unifica Unicode a NFC y los finales de línea, colapsa espacios
    horizontales redundantes y conserva los límites de párrafo.
    """
    if not isinstance(texto, str):
        raise ExtraccionError("El texto a normalizar debe ser una cadena.")
    normalizado = unicodedata.normalize("NFC", texto)
    normalizado = normalizado.replace("\r\n", "\n").replace("\r", "\n")
    lineas = [re.sub(r"[^\S\n]+", " ", linea).strip() for linea in normalizado.split("\n")]
    bloques: list[str] = []
    actual: list[str] = []
    for linea in lineas:
        if linea:
            actual.append(linea)
        elif actual:
            bloques.append("\n".join(actual))
            actual = []
    if actual:
        bloques.append("\n".join(actual))
    return "\n\n".join(bloques)


def cargar_corpus(
    ruta: Path = MANIFIESTO_PREDETERMINADO,
    empresa_id: int | None = None,
) -> tuple[DocumentoNormalizado, ...]:
    """Extrae todo el manifiesto y, si se indica, filtra por empresa autorizada.

    Un documento inválido aborta la carga. No se omite ni se reasigna.
    """
    if empresa_id is not None and (type(empresa_id) is not int or empresa_id not in EMPRESAS):
        raise ExtraccionError("empresa_id debe ser 1, 2 o 3.")
    ruta_manifiesto = _resolver_manifiesto(ruta)
    metadatos = cargar_manifiesto(ruta_manifiesto)
    base = _directorio_autorizado(ruta_manifiesto)
    documentos = tuple(extraer_documento(documento, base) for documento in metadatos)
    if empresa_id is None:
        return documentos
    return tuple(documento for documento in documentos if documento.metadatos.empresa_id == empresa_id)


def _resolver_manifiesto(ruta: Path) -> Path:
    if not isinstance(ruta, Path):
        raise ExtraccionError("La ruta del manifiesto debe ser Path.")
    candidato = ruta if ruta.is_absolute() else RAIZ_PROYECTO / ruta
    if candidato.is_symlink():
        raise ExtraccionError("El manifiesto no puede ser un enlace simbólico.")
    if not candidato.is_file():
        raise ExtraccionError(f"No existe el manifiesto: {candidato}")
    return candidato


def _directorio_autorizado(ruta_manifiesto: Path) -> Path:
    base = ruta_manifiesto.parent.resolve()
    if not base.is_dir():
        raise ExtraccionError(f"No existe el directorio del manifiesto: {base}")
    return base


def _directorio_existente(directorio: Path) -> Path:
    if not isinstance(directorio, Path):
        raise ExtraccionError("El directorio del corpus debe ser Path.")
    if directorio.is_symlink():
        raise ExtraccionError("El directorio autorizado no puede ser un enlace simbólico.")
    resuelto = directorio.resolve()
    if not resuelto.is_dir():
        raise ExtraccionError(f"No existe el directorio del corpus: {directorio}")
    return resuelto


def _leer_json(ruta: Path) -> object:
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ExtraccionError(f"{ruta.name} no contiene JSON válido.") from error
    except UnicodeError as error:
        raise ExtraccionError(f"{ruta.name} no está codificado en UTF-8.") from error


def _metadatos_desde_entrada(entrada: object, contexto: str) -> MetadatosDocumento:
    if not isinstance(entrada, dict):
        raise ExtraccionError(f"{contexto} debe ser un objeto.")
    claves = set(entrada)
    if claves != CAMPOS_MANIFIESTO:
        faltan = sorted(CAMPOS_MANIFIESTO - claves)
        sobran = sorted(claves - CAMPOS_MANIFIESTO)
        raise ExtraccionError(
            f"{contexto}: claves inválidas. Faltan: {faltan or '-'}. Sobran: {sobran or '-'}."
        )
    metadatos = MetadatosDocumento(
        empresa_id=entrada["empresa_id"],
        empresa_nombre=entrada["empresa_nombre"],
        documento_id=entrada["documento_id"],
        titulo=entrada["titulo"],
        version=entrada["version"],
        categoria=entrada["categoria"],
        formato=entrada["formato"],
        ruta=entrada["ruta"],
        origen=entrada["origen"],
    )
    try:
        _validar_metadatos(metadatos)
    except ExtraccionError as error:
        raise ExtraccionError(f"{contexto}: {error}") from error
    return MetadatosDocumento(
        empresa_id=metadatos.empresa_id,
        empresa_nombre=EMPRESAS[metadatos.empresa_id],
        documento_id=_texto_obligatorio(metadatos.documento_id, "documento_id"),
        titulo=_texto_obligatorio(metadatos.titulo, "titulo"),
        version=_texto_obligatorio(metadatos.version, "version"),
        categoria=_texto_obligatorio(metadatos.categoria, "categoria"),
        formato=metadatos.formato,
        ruta=metadatos.ruta,
        origen=metadatos.origen,
    )


def _validar_metadatos(metadatos: MetadatosDocumento) -> None:
    if type(metadatos.empresa_id) is not int or metadatos.empresa_id not in EMPRESAS:
        raise ExtraccionError("empresa_id no autorizado.")
    nombre = _texto_obligatorio(metadatos.empresa_nombre, "empresa_nombre")
    if unicodedata.normalize("NFC", nombre) != EMPRESAS[metadatos.empresa_id]:
        raise ExtraccionError(
            f"empresa_id {metadatos.empresa_id} no corresponde a {nombre!r}."
        )
    _texto_obligatorio(metadatos.documento_id, "documento_id")
    _texto_obligatorio(metadatos.titulo, "titulo")
    _texto_obligatorio(metadatos.version, "version")
    _texto_obligatorio(metadatos.categoria, "categoria")
    if metadatos.formato not in FORMATOS:
        raise ExtraccionError(f"Formato no admitido: {metadatos.formato!r}.")
    if metadatos.origen not in ORIGENES:
        raise ExtraccionError(f"Origen no admitido: {metadatos.origen!r}.")
    _partes_de_ruta(metadatos.ruta)
    if not metadatos.ruta.endswith(FORMATOS[metadatos.formato]):
        raise ExtraccionError(
            f"La extensión de {metadatos.ruta!r} no corresponde a {metadatos.formato}."
        )


def _texto_obligatorio(valor: object, campo: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise ExtraccionError(f"{campo} debe ser una cadena no vacía.")
    if "\n" in valor or "\r" in valor or "\x00" in valor:
        raise ExtraccionError(f"{campo} contiene caracteres no permitidos.")
    return unicodedata.normalize("NFC", valor.strip())


def _partes_de_ruta(ruta: str) -> tuple[str, ...]:
    if not isinstance(ruta, str) or not ruta.strip():
        raise ExtraccionError("La ruta documental debe ser una cadena relativa no vacía.")
    if "\x00" in ruta or ruta.startswith(("/", "\\")):
        raise ExtraccionError(f"Ruta no permitida: {ruta!r}.")
    if (
        Path(ruta).is_absolute()
        or Path(ruta).drive
        or PurePosixPath(ruta).is_absolute()
        or PureWindowsPath(ruta).is_absolute()
    ):
        raise ExtraccionError(f"Ruta absoluta no permitida: {ruta!r}.")
    posix = ruta.replace("\\", "/")
    partes = tuple(parte for parte in posix.split("/") if parte != "")
    if not partes or any(parte in {".", ".."} for parte in partes):
        raise ExtraccionError(f"Ruta con traversal no permitida: {ruta!r}.")
    return partes


def _resolver_documento(base: Path, ruta: str, formato: str) -> Path:
    if formato not in FORMATOS:
        raise ExtraccionError(f"Formato no admitido: {formato!r}.")
    partes = _partes_de_ruta(ruta)
    if not ruta.endswith(FORMATOS[formato]):
        raise ExtraccionError(f"La extensión de {ruta!r} no corresponde a {formato}.")
    actual = base.resolve()
    for parte in partes:
        actual = actual / parte
        if actual.is_symlink():
            destino = actual.resolve()
            if not _esta_dentro(base, destino):
                raise ExtraccionError(f"Enlace simbólico fuera del corpus: {ruta}")
            actual = destino
    if not actual.exists():
        raise ExtraccionError(f"No existe el documento: {ruta}")
    if actual.is_symlink():
        destino = actual.resolve()
        if not _esta_dentro(base, destino):
            raise ExtraccionError(f"Enlace simbólico fuera del corpus: {ruta}")
        actual = destino
    final = actual.resolve()
    if not _esta_dentro(base, final) or not final.is_file():
        raise ExtraccionError(f"Documento fuera del directorio autorizado: {ruta}")
    if final.stat().st_size == 0:
        raise ExtraccionError(f"Documento vacío: {ruta}")
    return final


def _esta_dentro(base: Path, candidato: Path) -> bool:
    try:
        candidato.resolve().relative_to(base.resolve())
    except ValueError:
        return False
    return True


def _leer_utf8(ruta: Path) -> str:
    try:
        return ruta.read_text(encoding="utf-8-sig")
    except UnicodeError as error:
        raise ExtraccionError(f"{ruta.name} no está codificado en UTF-8.") from error


def _exigir_coherencia(metadatos: MetadatosDocumento, internos: dict[str, str]) -> None:
    esperados = {
        "empresa_nombre": metadatos.empresa_nombre,
        "documento_id": metadatos.documento_id,
        "titulo": metadatos.titulo,
        "version": metadatos.version,
        "categoria": metadatos.categoria,
    }
    for campo, esperado in esperados.items():
        if campo not in internos:
            continue
        obtenido = unicodedata.normalize("NFC", internos[campo]).strip()
        if obtenido != esperado:
            raise ExtraccionError(
                f"{metadatos.documento_id}: metadatos internos contradictorios en {campo}."
            )


def _registrar(internos: dict[str, str], campo: str | None, valor: str) -> None:
    if not campo:
        return
    limpio = unicodedata.normalize("NFC", valor).strip()
    if not limpio:
        raise ExtraccionError(f"Metadato interno vacío: {campo}.")
    previo = internos.get(campo)
    if previo is not None and previo != limpio:
        raise ExtraccionError(f"Metadatos internos repetidos y distintos en {campo}.")
    internos[campo] = limpio


def _extraer_pdf(
    ruta: Path,
    metadatos: MetadatosDocumento,
) -> tuple[str, tuple[SeccionDocumento, ...], int]:
    lineas, paginas = _lineas_pdf(ruta)
    if paginas < 1:
        raise ExtraccionError(f"PDF sin páginas: {ruta.name}")
    generado = _es_pdf_generado(lineas)
    internos: dict[str, str] = {}
    utiles: list[_LineaPdf] = []
    for linea in lineas:
        if generado and _ruido_pdf(linea, internos):
            continue
        texto = linea.texto.strip()
        if texto and not _PAGINA_PDF.match(texto):
            utiles.append(
                _LineaPdf(linea.pagina, linea.orden, linea.y, linea.tamano, linea.fuente, texto)
            )
    _exigir_coherencia(metadatos, internos)
    if generado:
        preambulo, secciones = _secciones_pdf(utiles)
        texto = _texto_compuesto(preambulo, secciones)
    else:
        secciones = ()
        texto = "\n".join(linea.texto for linea in utiles)
    if not normalizar_texto(texto):
        raise ExtraccionError(f"PDF sin texto extraíble: {ruta.name}")
    return texto, secciones, paginas


def _lineas_pdf(ruta: Path) -> tuple[list[_LineaPdf], int]:
    try:
        lector = PdfReader(str(ruta))
        if lector.is_encrypted:
            raise ExtraccionError(f"PDF cifrado: {ruta.name}")
        paginas = lector.pages
        total = len(paginas)
    except ExtraccionError:
        raise
    except (WrongPasswordError, FileNotDecryptedError) as error:
        raise ExtraccionError(f"PDF cifrado: {ruta.name}") from error
    except (EmptyFileError, PdfReadError, PdfStreamError, ParseError, PyPdfError) as error:
        raise ExtraccionError(f"PDF inválido: {ruta.name}") from error
    except Exception as error:
        raise ExtraccionError(f"PDF inválido: {ruta.name}") from error

    lineas: list[_LineaPdf] = []
    orden = 0
    for numero, pagina in enumerate(paginas, start=1):
        capturas: list[tuple[float, float, str, str]] = []

        def visitante(
            texto: str,
            _cm: object,
            tm: list[float],
            font_dict: dict[str, object] | None,
            font_size: float,
            destino: list[tuple[float, float, str, str]] = capturas,
        ) -> None:
            if not texto or not texto.strip():
                return
            fuente = ""
            if font_dict:
                fuente = str(font_dict.get("/BaseFont", ""))
            try:
                posicion_y = float(tm[5])
                tamano = float(font_size)
            except (TypeError, ValueError, IndexError) as error:
                raise ExtraccionError(f"PDF inválido: {ruta.name}") from error
            destino.append((posicion_y, tamano, fuente, texto))

        try:
            pagina.extract_text(visitor_text=visitante)
        except ExtraccionError:
            raise
        except (WrongPasswordError, FileNotDecryptedError) as error:
            raise ExtraccionError(f"PDF cifrado: {ruta.name}") from error
        except (PdfReadError, PdfStreamError, ParseError, PyPdfError) as error:
            raise ExtraccionError(f"PDF inválido: {ruta.name}") from error
        for posicion_y, tamano, fuente, texto in capturas:
            lineas.append(_LineaPdf(numero, orden, posicion_y, tamano, fuente, texto))
            orden += 1
    return lineas, total


def _es_pdf_generado(lineas: list[_LineaPdf]) -> bool:
    for linea in lineas:
        texto = linea.texto.strip()
        if texto.startswith("Identificador documental:"):
            return True
        if linea.y >= 800 and abs(linea.tamano - 11.0) < 0.2 and "Bold" in linea.fuente:
            return True
    return False


def _ruido_pdf(linea: _LineaPdf, internos: dict[str, str]) -> bool:
    texto = linea.texto.strip()
    if not texto or _PAGINA_PDF.match(texto):
        return True
    cabecera = _CABECERA_PDF.match(texto)
    if cabecera:
        _registrar(internos, "documento_id", cabecera.group(1))
        _registrar(internos, "version", cabecera.group(2))
        return True
    pie = _PIE_PDF.match(texto)
    if pie:
        _registrar(internos, "documento_id", pie.group(1))
        _registrar(internos, "version", pie.group(2))
        return True
    if linea.y >= _Y_CABECERA or linea.y <= _Y_PIE or linea.tamano <= 8.5:
        if linea.y >= _Y_CABECERA and abs(linea.tamano - 11.0) < 0.3:
            _registrar(internos, "empresa_nombre", texto)
        elif linea.y >= _Y_CABECERA and abs(linea.tamano - 9.0) < 0.3:
            _registrar(internos, "titulo", texto)
        return True
    if _TAM_TITULO[0] <= linea.tamano <= _TAM_TITULO[1]:
        _registrar(internos, "titulo", texto)
        return True
    for prefijo, campo in _PREFIJOS_PDF:
        if texto.startswith(prefijo):
            if campo:
                _registrar(internos, campo, texto[len(prefijo) :])
            return True
    return False


def _secciones_pdf(lineas: list[_LineaPdf]) -> tuple[list[str], tuple[SeccionDocumento, ...]]:
    secciones: list[SeccionDocumento] = []
    preambulo: list[str] = []
    titulo: str | None = None
    nivel = 1
    pagina_inicio: int | None = None
    pagina_fin: int | None = None
    parrafos: list[str] = []
    actual: list[str] = []
    ultima: _LineaPdf | None = None

    def destino() -> list[str]:
        return parrafos if titulo is not None else preambulo

    def cerrar_parrafo() -> None:
        if actual:
            destino().append(" ".join(actual))
            actual.clear()

    def cerrar_seccion() -> None:
        nonlocal titulo, pagina_inicio, pagina_fin
        cerrar_parrafo()
        if titulo is None:
            return
        secciones.append(
            SeccionDocumento(
                titulo=titulo,
                nivel=nivel,
                texto=normalizar_texto("\n\n".join(parrafos)),
                pagina_inicio=pagina_inicio,
                pagina_fin=pagina_fin,
            )
        )
        titulo = None
        pagina_inicio = None
        pagina_fin = None
        parrafos.clear()

    for linea in lineas:
        if _es_titulo_seccion_pdf(linea):
            if titulo is not None and _continua_titulo(ultima, linea):
                titulo = f"{titulo} {linea.texto}".strip()
                pagina_fin = linea.pagina
                ultima = linea
                continue
            cerrar_seccion()
            titulo = linea.texto
            pagina_inicio = linea.pagina
            pagina_fin = linea.pagina
            ultima = linea
            continue
        if ultima is not None and not _es_titulo_seccion_pdf(ultima):
            if linea.pagina == ultima.pagina and ultima.y - linea.y > _SEPARACION_PARRAFO:
                cerrar_parrafo()
        actual.append(linea.texto)
        if titulo is not None:
            pagina_fin = linea.pagina
        ultima = linea
    cerrar_seccion()
    return preambulo, tuple(secciones)


def _es_titulo_seccion_pdf(linea: _LineaPdf) -> bool:
    if not (_TAM_SECCION[0] <= linea.tamano <= _TAM_SECCION[1]):
        return False
    return "Bold" in linea.fuente or _SECCION_PDF.match(linea.texto) is not None


def _continua_titulo(anterior: _LineaPdf | None, linea: _LineaPdf) -> bool:
    if anterior is None or not _es_titulo_seccion_pdf(anterior):
        return False
    if linea.pagina != anterior.pagina or _SECCION_PDF.match(linea.texto):
        return False
    return 0 < anterior.y - linea.y <= 18
def _extraer_markdown(
    ruta: Path,
    metadatos: MetadatosDocumento,
) -> tuple[str, tuple[SeccionDocumento, ...]]:
    internos: dict[str, str] = {}
    secciones: list[SeccionDocumento] = []
    preambulo: list[str] = []
    titulo: str | None = None
    nivel = 0
    parrafos: list[str] = []
    actual: list[str] = []

    def cerrar_parrafo(destino: list[str]) -> None:
        if actual:
            destino.append("\n".join(actual))
            actual.clear()

    def cerrar_seccion() -> None:
        nonlocal titulo, nivel
        cerrar_parrafo(parrafos)
        if titulo is None:
            return
        secciones.append(
            SeccionDocumento(
                titulo=titulo,
                nivel=nivel,
                texto=normalizar_texto("\n\n".join(parrafos)),
            )
        )
        titulo = None
        nivel = 0
        parrafos.clear()

    for linea in _leer_utf8(ruta).split("\n"):
        limpia = linea.strip()
        meta = _META_MD.match(limpia)
        if meta:
            cerrar_parrafo(preambulo if titulo is None else parrafos)
            campo = _CLAVES_MD.get(meta.group(1))
            _registrar(internos, campo, meta.group(2))
            continue
        encabezado = _TITULO_MD.match(limpia)
        if encabezado:
            marcas = len(encabezado.group(1))
            nombre = encabezado.group(2).strip()
            if marcas == 1:
                cerrar_seccion()
                _registrar(internos, "titulo", nombre)
                continue
            cerrar_seccion()
            titulo = nombre
            nivel = marcas
            continue
        if not limpia:
            cerrar_parrafo(preambulo if titulo is None else parrafos)
            continue
        actual.append(limpia)
    cerrar_seccion()
    cerrar_parrafo(preambulo)
    _exigir_coherencia(metadatos, internos)
    return _texto_compuesto(preambulo, secciones), tuple(secciones)


def _extraer_txt(
    ruta: Path,
    metadatos: MetadatosDocumento,
) -> tuple[str, tuple[SeccionDocumento, ...]]:
    internos: dict[str, str] = {}
    secciones: list[SeccionDocumento] = []
    preambulo: list[str] = []
    titulo: str | None = None
    parrafos: list[str] = []
    actual: list[str] = []

    def cerrar_parrafo(destino: list[str]) -> None:
        if actual:
            destino.append("\n".join(actual))
            actual.clear()

    def cerrar_seccion() -> None:
        nonlocal titulo
        cerrar_parrafo(parrafos)
        if titulo is None:
            return
        secciones.append(
            SeccionDocumento(
                titulo=titulo,
                nivel=1,
                texto=normalizar_texto("\n\n".join(parrafos)),
            )
        )
        titulo = None
        parrafos.clear()

    for linea in _leer_utf8(ruta).split("\n"):
        limpia = linea.strip()
        meta = _META_TXT.match(limpia)
        if meta and titulo is None and not parrafos and not actual:
            campo = _CLAVES_TXT.get(meta.group(1))
            _registrar(internos, campo, meta.group(2))
            continue
        if _es_encabezado_txt(limpia):
            cerrar_seccion()
            titulo = limpia
            continue
        if not limpia:
            cerrar_parrafo(preambulo if titulo is None else parrafos)
            continue
        actual.append(limpia)
    cerrar_seccion()
    cerrar_parrafo(preambulo)
    _exigir_coherencia(metadatos, internos)
    return _texto_compuesto(preambulo, secciones), tuple(secciones)


def _es_encabezado_txt(linea: str) -> bool:
    coincidencia = _SECCION_TXT.match(linea)
    if not coincidencia:
        return False
    letras = [caracter for caracter in coincidencia.group(2) if caracter.isalpha()]
    return bool(letras) and all(caracter.isupper() for caracter in letras)


def _texto_compuesto(
    preambulo: list[str],
    secciones: tuple[SeccionDocumento, ...] | list[SeccionDocumento],
) -> str:
    partes = list(preambulo)
    for seccion in secciones:
        partes.append(seccion.titulo)
        if seccion.texto:
            partes.append(seccion.texto)
    return "\n\n".join(partes)
