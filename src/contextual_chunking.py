"""Fragmentación contextual del corpus ya normalizado.

No sustituye a src/chunking.py ni escribe en PostgreSQL. No calcula embeddings.
El presupuesto se mide con el tokenizador real, truncation=False, e incluye
encabezado, separadores y tokens especiales.

El identificador es SHA-256 hexadecimal de un bloque UTF-8 canónico:

    esquema=contextual-v1
    empresa_id, empresa_nombre, documento_id, version
    sha256_documento
    seccion, numero_seccion, numero_fragmento
    max_tokens, overlap_tokens
    texto

Así cambian la empresa, el documento, la versión, el contenido, la posición
y la configuración de fragmentación.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from typing import Protocol, Sequence

from .extraction import EMPRESAS, DocumentoNormalizado, cargar_corpus

MAX_TOKENS = 110
OVERLAP_TOKENS = 15
LIMITE_MODELO_ESPERADO = 128
_ESQUEMA_ID = "contextual-v1"

_PATRON_PARRAFO = re.compile(r"\n\s*\n")
_PATRON_FRASE = re.compile(r"(?<=[.!?])\s+(?=[¿¡A-ZÁÉÍÓÚÜÑ])")
_PATRON_CLAUSULA = re.compile(r"(?<=[;:])\s+")
_PATRON_PALABRA = re.compile(r"\s+")
_PATRONES_CORTE = (_PATRON_PARRAFO, _PATRON_FRASE, _PATRON_CLAUSULA, _PATRON_PALABRA)


class ChunkingError(ValueError):
    """Presupuesto, solapamiento o cobertura que no puede resolverse sin truncar."""


class Tokenizador(Protocol):
    """Cuenta tokens sin truncar e informa el límite efectivo del modelo."""

    especiales: int
    limite: int

    def contar(self, texto: str) -> int:
        """Tokens del texto, incluidos los especiales."""


@dataclass(frozen=True, slots=True)
class FragmentoContextual:
    """Fragmento de una sola empresa, documento y sección.

    texto conserva el contenido documental. encabezado_contextual aporta
    metadatos semánticos. texto_embedding es la concatenación de ambos.
    """

    chunk_id: str
    empresa_id: int
    empresa_nombre: str
    documento_id: str
    titulo: str
    version: str
    categoria: str
    formato: str
    ruta: str
    sha256_documento: str
    seccion: str
    numero_seccion: int
    numero_fragmento: int
    pagina_inicio: int | None
    pagina_fin: int | None
    texto: str
    encabezado_contextual: str
    texto_embedding: str
    tokens_texto: int
    tokens_embedding: int
    tokens_solapamiento: int


@dataclass(frozen=True, slots=True)
class _Unidad:
    numero: int
    titulo: str
    texto: str
    pagina_inicio: int | None
    pagina_fin: int | None


@dataclass(frozen=True, slots=True)
class _TokenizadorModelo:
    """Adaptador perezoso del tokenizador ya usado por src/embeddings.py."""

    _modelo: object
    _contar: object
    especiales: int
    limite: int

    def contar(self, texto: str) -> int:
        return int(self._contar(self._modelo, texto))


_tokenizador_compartido: Tokenizador | None = None


def construir_encabezado_contextual(
    empresa_nombre: str,
    titulo: str,
    version: str,
    seccion: str | None = None,
) -> str:
    """Construye el encabezado compacto, sin rutas, hashes ni ids técnicos."""
    if not isinstance(empresa_nombre, str) or not empresa_nombre.strip():
        raise ChunkingError("El encabezado necesita el nombre de la empresa.")
    if not isinstance(titulo, str) or not titulo.strip():
        raise ChunkingError("El encabezado necesita el título documental.")
    if not isinstance(version, str) or not version.strip():
        raise ChunkingError("El encabezado necesita la versión documental.")
    lineas = [
        f"Empresa: {empresa_nombre.strip()}",
        f"Documento: {titulo.strip()}",
        f"Versión: {version.strip()}",
    ]
    if seccion is not None and seccion.strip():
        lineas.append(f"Sección: {seccion.strip()}")
    return "\n".join(lineas)


def fragmentar_documento(
    documento: DocumentoNormalizado,
    *,
    tokenizador: Tokenizador | None = None,
    max_tokens: int = MAX_TOKENS,
    overlap_tokens: int = OVERLAP_TOKENS,
) -> tuple[FragmentoContextual, ...]:
    """Fragmenta un documento normalizado sin mezclar sus secciones."""
    if not isinstance(documento, DocumentoNormalizado):
        raise ChunkingError("El documento debe proceder de la extracción normalizada.")
    contador = tokenizador or tokenizador_por_defecto()
    _validar_parametros(contador, max_tokens, overlap_tokens)
    unidades = _unidades_documentales(documento)
    fragmentos: list[FragmentoContextual] = []
    numero_fragmento = 1
    for unidad in unidades:
        trozos = _fragmentar_unidad(
            documento,
            unidad,
            contador,
            max_tokens,
            overlap_tokens,
            numero_fragmento,
        )
        fragmentos.extend(trozos)
        numero_fragmento += len(trozos)
    if not fragmentos:
        raise ChunkingError(f"{documento.metadatos.documento_id} no produjo fragmentos.")
    return tuple(fragmentos)


def fragmentar_corpus(
    documentos: Sequence[DocumentoNormalizado] | None = None,
    *,
    tokenizador: Tokenizador | None = None,
    max_tokens: int = MAX_TOKENS,
    overlap_tokens: int = OVERLAP_TOKENS,
) -> tuple[FragmentoContextual, ...]:
    """Fragmenta el corpus y valida el conjunto completo."""
    origen = tuple(documentos) if documentos is not None else cargar_corpus()
    if not origen:
        raise ChunkingError("No hay documentos para fragmentar.")
    contador = tokenizador or tokenizador_por_defecto()
    _validar_parametros(contador, max_tokens, overlap_tokens)
    fragmentos: list[FragmentoContextual] = []
    for documento in origen:
        fragmentos.extend(
            fragmentar_documento(
                documento,
                tokenizador=contador,
                max_tokens=max_tokens,
                overlap_tokens=overlap_tokens,
            )
        )
    resultado = tuple(fragmentos)
    validar_fragmentos(
        resultado,
        origen,
        tokenizador=contador,
        max_tokens=max_tokens,
        overlap_tokens=overlap_tokens,
    )
    return resultado


def validar_fragmentos(
    fragmentos: Sequence[FragmentoContextual],
    documentos: Sequence[DocumentoNormalizado],
    *,
    tokenizador: Tokenizador | None = None,
    max_tokens: int = MAX_TOKENS,
    overlap_tokens: int = OVERLAP_TOKENS,
) -> None:
    """Comprueba identidad, presupuesto, orden, solapamiento y cobertura."""
    if not isinstance(fragmentos, Sequence) or isinstance(fragmentos, str):
        raise ChunkingError("Los fragmentos deben ser una secuencia.")
    if not fragmentos:
        raise ChunkingError("No hay fragmentos que validar.")
    contador = tokenizador or tokenizador_por_defecto()
    _validar_parametros(contador, max_tokens, overlap_tokens)
    por_documento = {documento.metadatos.documento_id: documento for documento in documentos}
    if len(por_documento) != len(tuple(documentos)):
        raise ChunkingError("Hay documentos con identificador repetido.")
    vistos: set[str] = set()
    agrupados: dict[str, list[FragmentoContextual]] = {}
    ultimo_documento: str | None = None
    documentos_vistos: set[str] = set()
    for fragmento in fragmentos:
        if not isinstance(fragmento, FragmentoContextual):
            raise ChunkingError("Hay un elemento que no es FragmentoContextual.")
        if fragmento.chunk_id in vistos:
            raise ChunkingError(f"chunk_id duplicado: {fragmento.chunk_id}")
        vistos.add(fragmento.chunk_id)
        documento = por_documento.get(fragmento.documento_id)
        if documento is None:
            raise ChunkingError(f"Fragmento sin documento de origen: {fragmento.documento_id}")
        if fragmento.documento_id != ultimo_documento:
            if fragmento.documento_id in documentos_vistos:
                raise ChunkingError(f"Fragmentos intercalados de {fragmento.documento_id}.")
            documentos_vistos.add(fragmento.documento_id)
            ultimo_documento = fragmento.documento_id
        _validar_correspondencia(fragmento, documento, contador, max_tokens, overlap_tokens)
        agrupados.setdefault(fragmento.documento_id, []).append(fragmento)

    if set(agrupados) != set(por_documento):
        faltan = sorted(set(por_documento) - set(agrupados))
        raise ChunkingError(f"Documentos sin fragmentos: {faltan}")
    for documento_id, grupo in agrupados.items():
        _validar_orden_y_cobertura(
            por_documento[documento_id],
            grupo,
            contador,
            overlap_tokens,
        )


def tokenizador_por_defecto() -> Tokenizador:
    """Reutiliza una sola instancia del tokenizador local del modelo."""
    global _tokenizador_compartido
    if _tokenizador_compartido is not None:
        return _tokenizador_compartido
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    from . import embeddings as embeddings

    try:
        modelo = embeddings._obtener_modelo()
        limite = embeddings._longitud_maxima(modelo)
        especiales = int(modelo.tokenizer.num_special_tokens_to_add(pair=False))
    except ChunkingError:
        raise
    except Exception as error:
        raise ChunkingError(
            "El tokenizador local del modelo no está disponible. No se descargará ni se instalará."
        ) from error
    if limite != LIMITE_MODELO_ESPERADO:
        raise ChunkingError(
            f"El límite efectivo del modelo es {limite}, no {LIMITE_MODELO_ESPERADO}."
        )
    _tokenizador_compartido = _TokenizadorModelo(
        _modelo=modelo,
        _contar=embeddings._contar_tokens,
        especiales=especiales,
        limite=limite,
    )
    return _tokenizador_compartido


def _validar_parametros(tokenizador: Tokenizador, max_tokens: int, overlap_tokens: int) -> None:
    if type(max_tokens) is not int or type(overlap_tokens) is not int:
        raise ChunkingError("max_tokens y overlap_tokens deben ser enteros.")
    limite = tokenizador.limite
    especiales = tokenizador.especiales
    if type(limite) is not int or type(especiales) is not int or limite < 1 or especiales < 0:
        raise ChunkingError("El tokenizador no declara un límite utilizable.")
    if max_tokens < 1 or max_tokens > limite:
        raise ChunkingError(
            f"max_tokens={max_tokens} no es compatible con el límite del modelo ({limite})."
        )
    if max_tokens <= especiales:
        raise ChunkingError("max_tokens no deja espacio para contenido junto a los tokens especiales.")
    if overlap_tokens < 0 or overlap_tokens >= max_tokens - especiales:
        raise ChunkingError(
            "El solapamiento impide avanzar: debe ser menor que el presupuesto de contenido."
        )


def _unidades_documentales(documento: DocumentoNormalizado) -> tuple[_Unidad, ...]:
    secciones = documento.secciones
    if not secciones:
        if not _sustantivo(documento.texto):
            raise ChunkingError(f"{documento.metadatos.documento_id} no tiene contenido sustantivo.")
        return (_Unidad(1, "", documento.texto, None, None),)

    reconstruido = _reconstruir_secciones(secciones)
    texto = documento.texto
    preambulo = ""
    if texto == reconstruido:
        preambulo = ""
    elif reconstruido and texto.endswith("\n\n" + reconstruido):
        preambulo = texto[: -(len(reconstruido) + 2)]
    else:
        raise ChunkingError(
            f"{documento.metadatos.documento_id} tiene contenido que no coincide con sus secciones. "
            "No se descarta en silencio."
        )
    unidades: list[_Unidad] = []
    numero = 1
    if _sustantivo(preambulo):
        unidades.append(_Unidad(numero, "", preambulo, None, None))
        numero += 1
    for seccion in secciones:
        if not _sustantivo(seccion.texto):
            continue
        unidades.append(
            _Unidad(
                numero,
                seccion.titulo.strip(),
                seccion.texto,
                seccion.pagina_inicio,
                seccion.pagina_fin,
            )
        )
        numero += 1
    if not unidades:
        raise ChunkingError(f"{documento.metadatos.documento_id} no tiene contenido sustantivo.")
    return tuple(unidades)


def _reconstruir_secciones(secciones: Sequence[object]) -> str:
    partes: list[str] = []
    for seccion in secciones:
        titulo = getattr(seccion, "titulo", "")
        texto = getattr(seccion, "texto", "")
        if titulo:
            partes.append(titulo)
        if texto:
            partes.append(texto)
    return "\n\n".join(partes)


def _fragmentar_unidad(
    documento: DocumentoNormalizado,
    unidad: _Unidad,
    tokenizador: Tokenizador,
    max_tokens: int,
    overlap_tokens: int,
    numero_inicial: int,
) -> tuple[FragmentoContextual, ...]:
    metadatos = documento.metadatos
    encabezado = construir_encabezado_contextual(
        metadatos.empresa_nombre,
        metadatos.titulo,
        metadatos.version,
        unidad.titulo or None,
    )
    _exigir_hueco_para_contenido(tokenizador, encabezado, max_tokens, metadatos.documento_id)
    fragmentos: list[FragmentoContextual] = []
    cursor = 0
    texto = unidad.texto
    limite_iteraciones = len(texto) + 2
    while cursor < len(texto):
        if len(fragmentos) > limite_iteraciones:
            raise ChunkingError(f"La fragmentación de {metadatos.documento_id} no termina.")
        solape = ""
        if fragmentos:
            solape = _solape_que_permite_avanzar(
                tokenizador,
                encabezado,
                fragmentos[-1].texto,
                texto[cursor:],
                max_tokens,
                overlap_tokens,
            )
        corte = _corte_que_cabe(tokenizador, encabezado, solape, texto[cursor:], max_tokens)
        if corte <= 0:
            raise ChunkingError(
                f"No se puede avanzar en {metadatos.documento_id} sin truncar contenido."
            )
        cuerpo = solape + texto[cursor : cursor + corte]
        nuevo = texto[cursor : cursor + corte]
        if not nuevo.strip():
            raise ChunkingError(f"Fragmento sin contenido nuevo en {metadatos.documento_id}.")
        fragmentos.append(
            _crear_fragmento(
                documento,
                unidad,
                encabezado,
                cuerpo,
                solape,
                numero_inicial + len(fragmentos),
                tokenizador,
                max_tokens,
                overlap_tokens,
            )
        )
        cursor += corte
    return tuple(fragmentos)


def _crear_fragmento(
    documento: DocumentoNormalizado,
    unidad: _Unidad,
    encabezado: str,
    cuerpo: str,
    solape: str,
    numero_fragmento: int,
    tokenizador: Tokenizador,
    max_tokens: int,
    overlap_tokens: int,
) -> FragmentoContextual:
    metadatos = documento.metadatos
    texto_embedding = f"{encabezado}\n\n{cuerpo}"
    tokens_embedding = tokenizador.contar(texto_embedding)
    if tokens_embedding > max_tokens or tokens_embedding > tokenizador.limite:
        raise ChunkingError(
            f"{metadatos.documento_id} produjo un fragmento de {tokens_embedding} tokens. "
            "No se trunca."
        )
    tokens_solape = _tokens_contenido(tokenizador, solape) if solape else 0
    if tokens_solape > overlap_tokens:
        raise ChunkingError(f"El solapamiento real supera el máximo en {metadatos.documento_id}.")
    fragmento = FragmentoContextual(
        chunk_id="",
        empresa_id=metadatos.empresa_id,
        empresa_nombre=metadatos.empresa_nombre,
        documento_id=metadatos.documento_id,
        titulo=metadatos.titulo,
        version=metadatos.version,
        categoria=metadatos.categoria,
        formato=metadatos.formato,
        ruta=metadatos.ruta,
        sha256_documento=documento.sha256,
        seccion=unidad.titulo,
        numero_seccion=unidad.numero,
        numero_fragmento=numero_fragmento,
        pagina_inicio=unidad.pagina_inicio,
        pagina_fin=unidad.pagina_fin,
        texto=cuerpo,
        encabezado_contextual=encabezado,
        texto_embedding=texto_embedding,
        tokens_texto=tokenizador.contar(cuerpo),
        tokens_embedding=tokens_embedding,
        tokens_solapamiento=tokens_solape,
    )
    identificador = _chunk_id(fragmento, max_tokens, overlap_tokens)
    return FragmentoContextual(
        chunk_id=identificador,
        empresa_id=fragmento.empresa_id,
        empresa_nombre=fragmento.empresa_nombre,
        documento_id=fragmento.documento_id,
        titulo=fragmento.titulo,
        version=fragmento.version,
        categoria=fragmento.categoria,
        formato=fragmento.formato,
        ruta=fragmento.ruta,
        sha256_documento=fragmento.sha256_documento,
        seccion=fragmento.seccion,
        numero_seccion=fragmento.numero_seccion,
        numero_fragmento=fragmento.numero_fragmento,
        pagina_inicio=fragmento.pagina_inicio,
        pagina_fin=fragmento.pagina_fin,
        texto=fragmento.texto,
        encabezado_contextual=fragmento.encabezado_contextual,
        texto_embedding=fragmento.texto_embedding,
        tokens_texto=fragmento.tokens_texto,
        tokens_embedding=fragmento.tokens_embedding,
        tokens_solapamiento=fragmento.tokens_solapamiento,
    )


def _chunk_id(fragmento: FragmentoContextual, max_tokens: int, overlap_tokens: int) -> str:
    bloque = "\n".join(
        (
            f"esquema={_ESQUEMA_ID}",
            f"empresa_id={fragmento.empresa_id}",
            f"empresa_nombre={fragmento.empresa_nombre}",
            f"documento_id={fragmento.documento_id}",
            f"version={fragmento.version}",
            f"sha256_documento={fragmento.sha256_documento}",
            f"seccion={fragmento.seccion}",
            f"numero_seccion={fragmento.numero_seccion}",
            f"numero_fragmento={fragmento.numero_fragmento}",
            f"max_tokens={max_tokens}",
            f"overlap_tokens={overlap_tokens}",
            f"texto={fragmento.texto}",
        )
    )
    return hashlib.sha256(bloque.encode("utf-8")).hexdigest()


def _exigir_hueco_para_contenido(
    tokenizador: Tokenizador,
    encabezado: str,
    max_tokens: int,
    documento_id: str,
) -> None:
    if tokenizador.contar(f"{encabezado}\n\nX") > max_tokens:
        raise ChunkingError(
            f"El encabezado de {documento_id} no deja espacio suficiente para contenido."
        )


def _solape_que_permite_avanzar(
    tokenizador: Tokenizador,
    encabezado: str,
    texto_anterior: str,
    resto: str,
    max_tokens: int,
    overlap_tokens: int,
) -> str:
    presupuesto = overlap_tokens
    while presupuesto >= 0:
        solape = _sufijo_solape(tokenizador, texto_anterior, presupuesto)
        if _corte_que_cabe(tokenizador, encabezado, solape, resto, max_tokens) > 0:
            return solape
        presupuesto -= 1
    raise ChunkingError("El solapamiento impide avanzar incluso reducido a cero.")


def _sufijo_solape(tokenizador: Tokenizador, texto: str, max_contenido: int) -> str:
    if max_contenido <= 0 or not texto:
        return ""
    bajo = 1
    alto = len(texto)
    mejor = 0
    while bajo <= alto:
        medio = (bajo + alto) // 2
        if _tokens_contenido(tokenizador, texto[-medio:]) <= max_contenido:
            mejor = medio
            bajo = medio + 1
        else:
            alto = medio - 1
    if mejor == 0:
        return ""
    inicio = len(texto) - mejor
    if inicio > 0 and not texto[inicio - 1].isspace():
        espacio = texto.find(" ", inicio)
        salto = texto.find("\n", inicio)
        candidatos = [pos for pos in (espacio, salto) if pos != -1]
        if not candidatos:
            return ""
        inicio = min(candidatos) + 1
    solape = texto[inicio:]
    while solape and _tokens_contenido(tokenizador, solape) > max_contenido:
        corte = solape.find(" ")
        if corte == -1:
            return ""
        solape = solape[corte + 1 :]
    if not solape.strip():
        return ""
    return solape


def _corte_que_cabe(
    tokenizador: Tokenizador,
    encabezado: str,
    solape: str,
    resto: str,
    max_tokens: int,
) -> int:
    if not resto:
        return 0
    maximo = _maximo_nuevo(tokenizador, encabezado, solape, resto, max_tokens)
    if maximo <= 0:
        return 0
    if maximo == len(resto):
        return maximo
    for patron in _PATRONES_CORTE:
        cortes = [coincidencia.end() for coincidencia in patron.finditer(resto[:maximo])]
        for corte in sorted((corte for corte in cortes if corte > 0), reverse=True):
            if resto[:corte].strip() and _cabe(
                tokenizador, encabezado, solape + resto[:corte], max_tokens
            ):
                return corte
    return maximo


def _maximo_nuevo(
    tokenizador: Tokenizador,
    encabezado: str,
    solape: str,
    resto: str,
    max_tokens: int,
) -> int:
    if not _cabe(tokenizador, encabezado, solape + resto[:1], max_tokens):
        return 0
    if _cabe(tokenizador, encabezado, solape + resto, max_tokens):
        return len(resto)
    bajo = 1
    alto = len(resto)
    mejor = 0
    while bajo <= alto:
        medio = (bajo + alto) // 2
        if _cabe(tokenizador, encabezado, solape + resto[:medio], max_tokens):
            mejor = medio
            bajo = medio + 1
        else:
            alto = medio - 1
    return mejor


def _cabe(tokenizador: Tokenizador, encabezado: str, cuerpo: str, max_tokens: int) -> bool:
    if not cuerpo.strip():
        return False
    return tokenizador.contar(f"{encabezado}\n\n{cuerpo}") <= max_tokens


def _tokens_contenido(tokenizador: Tokenizador, texto: str) -> int:
    if not texto:
        return 0
    return max(0, tokenizador.contar(texto) - tokenizador.especiales)


def _sustantivo(texto: str) -> bool:
    return bool(re.search(r"\w", texto, flags=re.UNICODE))


def _validar_correspondencia(
    fragmento: FragmentoContextual,
    documento: DocumentoNormalizado,
    tokenizador: Tokenizador,
    max_tokens: int,
    overlap_tokens: int,
) -> None:
    metadatos = documento.metadatos
    if fragmento.empresa_id != metadatos.empresa_id or fragmento.empresa_nombre != metadatos.empresa_nombre:
        raise ChunkingError(f"Empresa incoherente en {fragmento.documento_id}.")
    if EMPRESAS.get(fragmento.empresa_id) != fragmento.empresa_nombre:
        raise ChunkingError(f"Empresa no autorizada en {fragmento.documento_id}.")
    esperados = {
        "documento_id": metadatos.documento_id,
        "titulo": metadatos.titulo,
        "version": metadatos.version,
        "categoria": metadatos.categoria,
        "formato": metadatos.formato,
        "ruta": metadatos.ruta,
        "sha256_documento": documento.sha256,
    }
    for campo, esperado in esperados.items():
        if getattr(fragmento, campo) != esperado:
            raise ChunkingError(f"{campo} no coincide en {fragmento.documento_id}.")
    if not fragmento.texto.strip():
        raise ChunkingError(f"Texto vacío en {fragmento.documento_id}.")
    if fragmento.texto_embedding != f"{fragmento.encabezado_contextual}\n\n{fragmento.texto}":
        raise ChunkingError(f"texto_embedding incoherente en {fragmento.documento_id}.")
    if fragmento.sha256_documento in fragmento.texto_embedding or fragmento.ruta in fragmento.texto_embedding:
        raise ChunkingError(f"Metadatos técnicos filtrados al embedding en {fragmento.documento_id}.")
    valores_encabezado = {
        linea.split(": ", 1)[1]
        for linea in fragmento.encabezado_contextual.splitlines()
        if ": " in linea
    }
    tecnicos = {fragmento.documento_id, fragmento.ruta, fragmento.sha256_documento}
    if valores_encabezado & tecnicos:
        raise ChunkingError(f"Identificador técnico incluido en el encabezado de {fragmento.documento_id}.")
    encabezado = construir_encabezado_contextual(
        fragmento.empresa_nombre,
        fragmento.titulo,
        fragmento.version,
        fragmento.seccion or None,
    )
    if fragmento.encabezado_contextual != encabezado:
        raise ChunkingError(f"Encabezado incoherente en {fragmento.documento_id}.")
    if fragmento.seccion:
        if not fragmento.encabezado_contextual.endswith(f"Sección: {fragmento.seccion}"):
            raise ChunkingError(f"La sección no está en el encabezado de {fragmento.documento_id}.")
    elif "Sección:" in fragmento.encabezado_contextual:
        raise ChunkingError(f"Se inventó una sección en {fragmento.documento_id}.")
    if fragmento.tokens_embedding != tokenizador.contar(fragmento.texto_embedding):
        raise ChunkingError(f"tokens_embedding no coincide en {fragmento.documento_id}.")
    if fragmento.tokens_texto != tokenizador.contar(fragmento.texto):
        raise ChunkingError(f"tokens_texto no coincide en {fragmento.documento_id}.")
    if fragmento.tokens_embedding > max_tokens or fragmento.tokens_embedding > tokenizador.limite:
        raise ChunkingError(f"Presupuesto superado en {fragmento.documento_id}.")
    if fragmento.tokens_embedding <= tokenizador.especiales:
        raise ChunkingError(f"Fragmento sin contenido tokenizado en {fragmento.documento_id}.")
    if fragmento.tokens_solapamiento < 0 or fragmento.tokens_solapamiento > overlap_tokens:
        raise ChunkingError(f"Solapamiento inválido en {fragmento.documento_id}.")
    identificador = _chunk_id(fragmento, max_tokens, overlap_tokens)
    if fragmento.chunk_id != identificador:
        raise ChunkingError(f"chunk_id no reproducible en {fragmento.documento_id}.")


def _validar_orden_y_cobertura(
    documento: DocumentoNormalizado,
    fragmentos: Sequence[FragmentoContextual],
    tokenizador: Tokenizador,
    overlap_tokens: int,
) -> None:
    numeros = [fragmento.numero_fragmento for fragmento in fragmentos]
    if numeros != list(range(1, len(fragmentos) + 1)):
        raise ChunkingError(f"Numeración no consecutiva en {documento.metadatos.documento_id}.")
    unidades = _unidades_documentales(documento)
    por_seccion: dict[int, list[FragmentoContextual]] = {}
    for fragmento in fragmentos:
        por_seccion.setdefault(fragmento.numero_seccion, []).append(fragmento)
    if set(por_seccion) != {unidad.numero for unidad in unidades}:
        raise ChunkingError(f"Las secciones fragmentadas no coinciden en {documento.metadatos.documento_id}.")
    for unidad in unidades:
        grupo = por_seccion[unidad.numero]
        if any(fragmento.seccion != unidad.titulo for fragmento in grupo):
            raise ChunkingError(f"Título de sección alterado en {documento.metadatos.documento_id}.")
        if any(
            fragmento.pagina_inicio != unidad.pagina_inicio or fragmento.pagina_fin != unidad.pagina_fin
            for fragmento in grupo
        ):
            raise ChunkingError(f"Referencia de página alterada en {documento.metadatos.documento_id}.")
        if len(grupo) == 1 and grupo[0].tokens_solapamiento != 0:
            raise ChunkingError(f"Solapamiento innecesario en {documento.metadatos.documento_id}.")
        if grupo[0].tokens_solapamiento != 0:
            raise ChunkingError(f"La sección empieza con solapamiento en {documento.metadatos.documento_id}.")
        _validar_cobertura_unidad(unidad, grupo, tokenizador, overlap_tokens, documento.metadatos.documento_id)


def _validar_cobertura_unidad(
    unidad: _Unidad,
    fragmentos: Sequence[FragmentoContextual],
    tokenizador: Tokenizador,
    overlap_tokens: int,
    documento_id: str,
) -> None:
    nuevos: list[str] = []
    anterior = ""
    for indice, fragmento in enumerate(fragmentos):
        if indice == 0:
            if fragmento.tokens_solapamiento != 0:
                raise ChunkingError(f"La sección empieza con solapamiento en {documento_id}.")
            if fragmento.texto != unidad.texto[: len(fragmento.texto)]:
                raise ChunkingError(f"El primer fragmento no conserva el inicio de {documento_id}.")
            nuevos.append(fragmento.texto)
            anterior = fragmento.texto
            continue
        nuevo = _contenido_nuevo(anterior, fragmento, tokenizador, overlap_tokens, documento_id)
        nuevos.append(nuevo)
        anterior = fragmento.texto
    reconstruido = "".join(nuevos)
    if reconstruido != unidad.texto and not _solo_difiere_en_espacios(reconstruido, unidad.texto):
        raise ChunkingError(f"Se perdió contenido documental en {documento_id}.")


def _contenido_nuevo(
    anterior: str,
    fragmento: FragmentoContextual,
    tokenizador: Tokenizador,
    overlap_tokens: int,
    documento_id: str,
) -> str:
    if fragmento.tokens_solapamiento == 0:
        return fragmento.texto
    if fragmento.tokens_solapamiento > overlap_tokens:
        raise ChunkingError(f"Solapamiento excesivo en {documento_id}.")
    maximo = min(len(anterior), len(fragmento.texto))
    candidatos = [
        fragmento.texto[:longitud]
        for longitud in range(1, maximo + 1)
        if anterior.endswith(fragmento.texto[:longitud])
        and _tokens_contenido(tokenizador, fragmento.texto[:longitud]) == fragmento.tokens_solapamiento
    ]
    if not candidatos:
        raise ChunkingError(f"Solapamiento no reconocible en {documento_id}.")
    solape = max(candidatos, key=len)
    nuevo = fragmento.texto[len(solape) :]
    if not nuevo.strip():
        raise ChunkingError(f"Fragmento sin contenido nuevo en {documento_id}.")
    return nuevo


def _solo_difiere_en_espacios(obtenido: str, esperado: str) -> bool:
    if re.sub(r"\s+", "", obtenido) != re.sub(r"\s+", "", esperado):
        return False
    return obtenido.split() == esperado.split()
