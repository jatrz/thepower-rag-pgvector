"""Lecturas documentales de una sola empresa.

Usa exclusivamente ``conexion_empresa``. No abre la conexión administrativa,
no escribe y no devuelve embeddings. Los metadatos ausentes permanecen nulos.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Sequence

from src.config import (
    BASE_DATOS_ESPERADA,
    BASES_DATOS_PROHIBIDAS,
    ConfiguracionError,
    rol_de_empresa,
)
from src.database import ErrorConexion, conexion_empresa

CONSULTA_IDENTIDAD = "SELECT current_user, current_database()"

CONSULTA_LISTADO = """
SELECT
    d.empresa_id,
    d.documento_id,
    d.titulo,
    d.version,
    d.categoria,
    d.formato,
    d.origen,
    d.numero_paginas,
    count(f.id) AS fragmentos
FROM public.documentos AS d
LEFT JOIN public.fragmentos AS f
  ON f.empresa_id = d.empresa_id
 AND f.documento_id = d.documento_id
WHERE d.empresa_id = %s
GROUP BY
    d.empresa_id,
    d.documento_id,
    d.titulo,
    d.version,
    d.categoria,
    d.formato,
    d.origen,
    d.numero_paginas
ORDER BY d.documento_id
"""

CONSULTA_DOCUMENTO = """
SELECT
    d.empresa_id,
    d.documento_id,
    d.titulo,
    d.version,
    d.categoria,
    d.formato,
    d.origen,
    d.numero_paginas
FROM public.documentos AS d
WHERE d.empresa_id = %s
  AND d.documento_id = %s
"""

CONSULTA_FRAGMENTOS = """
SELECT
    f.empresa_id,
    f.chunk_id,
    f.numero_fragmento,
    f.seccion,
    f.pagina_inicio,
    f.pagina_fin,
    f.texto,
    f.texto_embedding,
    f.tokens_texto,
    f.tokens_embedding,
    f.tokens_solapamiento
FROM public.fragmentos AS f
WHERE f.empresa_id = %s
  AND f.documento_id = %s
ORDER BY f.numero_seccion, f.numero_fragmento, f.id
"""

CONSULTA_METADATOS = """
SELECT
    f.empresa_id,
    f.documento_id,
    f.numero_fragmento,
    f.seccion,
    f.pagina_inicio,
    f.pagina_fin,
    d.version,
    d.categoria,
    d.formato,
    d.numero_paginas
FROM public.fragmentos AS f
JOIN public.documentos AS d
  ON d.empresa_id = f.empresa_id
 AND d.documento_id = f.documento_id
WHERE f.empresa_id = %s
  AND (f.documento_id, f.numero_fragmento) IN (
      SELECT * FROM unnest(%s::text[], %s::integer[])
  )
"""

CONSULTA_IDENTIFICADORES = """
SELECT f.empresa_id, f.documento_id, f.numero_fragmento, f.chunk_id
FROM public.fragmentos AS f
WHERE f.empresa_id = %s
  AND f.chunk_id = ANY(%s::text[])
"""

CONSULTA_HUELLAS = """
SELECT documento_id, version, sha256
FROM public.documentos
WHERE empresa_id = %s
ORDER BY documento_id
"""

CONSULTA_CONTEO_DOCUMENTOS = """
SELECT count(*)
FROM public.documentos
WHERE empresa_id = %s
"""

CONSULTA_CONTEO_FRAGMENTOS = """
SELECT count(*)
FROM public.fragmentos
WHERE empresa_id = %s
"""

CONSULTA_FORMATOS = """
SELECT formato, count(*)
FROM public.documentos
WHERE empresa_id = %s
GROUP BY formato
ORDER BY formato
"""

CONSULTA_CATEGORIAS = """
SELECT categoria, count(*)
FROM public.documentos
WHERE empresa_id = %s
GROUP BY categoria
ORDER BY categoria
"""

CONSULTA_TOKENS = """
SELECT
    min(tokens_texto),
    max(tokens_texto),
    avg(tokens_texto)::float8,
    min(tokens_embedding),
    max(tokens_embedding),
    avg(tokens_embedding)::float8,
    min(tokens_solapamiento),
    max(tokens_solapamiento),
    avg(tokens_solapamiento)::float8
FROM public.fragmentos
WHERE empresa_id = %s
"""

CONSULTA_CONTRATO = """
SELECT id, modelo, revision, dimensiones, longitud_maxima,
       tipo_datos, normalizacion
FROM public.contrato_vectorial
ORDER BY id
"""


class DocumentosError(RuntimeError):
    """La lectura no puede completarse sin romper el aislamiento."""


class DocumentoNoEncontrado(DocumentosError):
    """No hay un documento visible para la empresa. No revela otras empresas."""


class AislamientoDocumental(DocumentosError):
    """Una fila leída no pertenece a la empresa solicitante."""


@dataclass(frozen=True, slots=True)
class DocumentoResumen:
    empresa_id: int
    documento_id: str
    titulo: str
    version: str
    categoria: str
    formato: str
    origen: str
    numero_paginas: int | None
    fragmentos: int


@dataclass(frozen=True, slots=True)
class FragmentoDetalle:
    empresa_id: int
    chunk_id: str
    numero: int
    seccion: str | None
    pagina_inicio: int | None
    pagina_fin: int | None
    texto: str
    texto_embedding: str
    tokens_texto: int
    tokens_embedding: int
    tokens_solapamiento: int


@dataclass(frozen=True, slots=True)
class DocumentoDetalle:
    empresa_id: int
    documento_id: str
    titulo: str
    version: str
    categoria: str
    formato: str
    origen: str
    numero_paginas: int | None
    fragmentos: tuple[FragmentoDetalle, ...]


@dataclass(frozen=True, slots=True)
class MetadatosFragmento:
    version: str
    categoria: str
    seccion: str | None
    formato: str
    numero_paginas: int | None
    pagina_inicio: int | None
    pagina_fin: int | None


@dataclass(frozen=True, slots=True)
class RangoTokens:
    minimo: int | None
    maximo: int | None
    media: float | None


@dataclass(frozen=True, slots=True)
class Distribucion:
    clave: str
    documentos: int


@dataclass(frozen=True, slots=True)
class ContratoVisible:
    modelo: str
    revision: str
    dimensiones: int
    longitud_maxima: int
    tipo_datos: str
    normalizacion: str


@dataclass(frozen=True, slots=True)
class EstadisticasEmpresa:
    empresa_id: int
    documentos: int
    fragmentos: int
    por_formato: tuple[Distribucion, ...]
    por_categoria: tuple[Distribucion, ...]
    tokens_texto: RangoTokens
    tokens_embedding: RangoTokens
    tokens_solapamiento: RangoTokens
    contrato: ContratoVisible


def listar_documentos(empresa_id: int) -> tuple[DocumentoResumen, ...]:
    """Devuelve los documentos visibles para la empresa, sin rutas ni hashes."""
    with _lectura(empresa_id) as cursor:
        cursor.execute(CONSULTA_LISTADO, (empresa_id,))
        filas = cursor.fetchall()
    return tuple(_resumen(empresa_id, fila) for fila in filas)


def obtener_documento(empresa_id: int, documento_id: str) -> DocumentoDetalle:
    """Detalle y fragmentos ordenados. Ausente y ajeno producen el mismo error."""
    with _lectura(empresa_id) as cursor:
        cursor.execute(CONSULTA_DOCUMENTO, (empresa_id, documento_id))
        fila = cursor.fetchone()
        if fila is None:
            raise DocumentoNoEncontrado("Documento no encontrado.")
        documento = _documento(empresa_id, fila)
        cursor.execute(CONSULTA_FRAGMENTOS, (empresa_id, documento_id))
        fragmentos = tuple(
            _fragmento_detalle(empresa_id, pieza) for pieza in cursor.fetchall()
        )
    return DocumentoDetalle(
        empresa_id=documento[0],
        documento_id=documento[1],
        titulo=documento[2],
        version=documento[3],
        categoria=documento[4],
        formato=documento[5],
        origen=documento[6],
        numero_paginas=documento[7],
        fragmentos=fragmentos,
    )


def metadatos_de_fragmentos(
    empresa_id: int,
    claves: Sequence[tuple[str, int]],
) -> dict[tuple[str, int], MetadatosFragmento]:
    """Completa metadatos por clave compuesta. No inventa filas ausentes."""
    unicas = tuple(dict.fromkeys(claves))
    if not unicas:
        return {}
    documentos = [documento_id for documento_id, _numero in unicas]
    numeros = [numero for _documento_id, numero in unicas]
    with _lectura(empresa_id) as cursor:
        cursor.execute(CONSULTA_METADATOS, (empresa_id, documentos, numeros))
        filas = cursor.fetchall()
    encontrados: dict[tuple[str, int], MetadatosFragmento] = {}
    for fila in filas:
        if len(fila) != 10:
            raise DocumentosError("Los metadatos documentales están incompletos.")
        propietario = _entero(fila[0], "empresa_id")
        if propietario != empresa_id:
            raise AislamientoDocumental("Se leyó un fragmento de otra empresa.")
        documento_id = _texto(fila[1], "documento_id")
        numero = _entero(fila[2], "numero_fragmento")
        clave = (documento_id, numero)
        if clave not in unicas:
            raise AislamientoDocumental("Se leyó un fragmento no solicitado.")
        encontrados[clave] = MetadatosFragmento(
            version=_texto(fila[6], "version"),
            categoria=_texto(fila[7], "categoria"),
            seccion=_texto_opcional(fila[3], "seccion"),
            formato=_texto(fila[8], "formato"),
            numero_paginas=_entero_opcional(fila[9], "numero_paginas"),
            pagina_inicio=_entero_opcional(fila[4], "pagina_inicio"),
            pagina_fin=_entero_opcional(fila[5], "pagina_fin"),
        )
    return encontrados


def identificar_fragmentos(
    empresa_id: int,
    chunk_ids: Sequence[str],
) -> dict[str, tuple[str, int]]:
    """Traduce chunk_id estables a claves compuestas visibles para la empresa."""
    unicos = tuple(dict.fromkeys(chunk_ids))
    if not unicos:
        return {}
    with _lectura(empresa_id) as cursor:
        cursor.execute(CONSULTA_IDENTIFICADORES, (empresa_id, list(unicos)))
        filas = cursor.fetchall()
    encontrados: dict[str, tuple[str, int]] = {}
    for fila in filas:
        if len(fila) != 4:
            raise DocumentosError("La identificación de fragmentos está incompleta.")
        propietario = _entero(fila[0], "empresa_id")
        if propietario != empresa_id:
            raise AislamientoDocumental("Se identificó un fragmento de otra empresa.")
        chunk_id = _texto(fila[3], "chunk_id")
        if chunk_id not in unicos:
            raise AislamientoDocumental("Se identificó un fragmento no solicitado.")
        encontrados[chunk_id] = (
            _texto(fila[1], "documento_id"),
            _entero(fila[2], "numero_fragmento"),
        )
    return encontrados


def huellas_documentales(empresa_id: int) -> dict[str, tuple[str, str]]:
    """Devuelve versión y SHA-256 de los documentos visibles, sin su contenido."""
    with _lectura(empresa_id) as cursor:
        cursor.execute(CONSULTA_HUELLAS, (empresa_id,))
        filas = cursor.fetchall()
    huellas: dict[str, tuple[str, str]] = {}
    for fila in filas:
        if len(fila) != 3:
            raise DocumentosError("La huella documental está incompleta.")
        documento_id = _texto(fila[0], "documento_id")
        huellas[documento_id] = (
            _texto(fila[1], "version"),
            _texto(fila[2], "sha256"),
        )
    return huellas


def estadisticas(empresa_id: int) -> EstadisticasEmpresa:
    """Agrega solo las filas visibles para la empresa y el contrato persistido."""
    with _lectura(empresa_id) as cursor:
        documentos = _conteo(cursor, CONSULTA_CONTEO_DOCUMENTOS, empresa_id)
        fragmentos = _conteo(cursor, CONSULTA_CONTEO_FRAGMENTOS, empresa_id)
        cursor.execute(CONSULTA_FORMATOS, (empresa_id,))
        formatos = tuple(_distribucion(fila, "formato") for fila in cursor.fetchall())
        cursor.execute(CONSULTA_CATEGORIAS, (empresa_id,))
        categorias = tuple(_distribucion(fila, "categoria") for fila in cursor.fetchall())
        cursor.execute(CONSULTA_TOKENS, (empresa_id,))
        tokens = cursor.fetchone()
        cursor.execute(CONSULTA_CONTRATO)
        contrato_filas = cursor.fetchall()
    if tokens is None or len(tokens) != 9:
        raise DocumentosError("No se pudieron agregar los tokens de la empresa.")
    if len(contrato_filas) != 1:
        raise DocumentosError("No hay un contrato vectorial único visible.")
    return EstadisticasEmpresa(
        empresa_id=empresa_id,
        documentos=documentos,
        fragmentos=fragmentos,
        por_formato=formatos,
        por_categoria=categorias,
        tokens_texto=_rango(tokens[0], tokens[1], tokens[2]),
        tokens_embedding=_rango(tokens[3], tokens[4], tokens[5]),
        tokens_solapamiento=_rango(tokens[6], tokens[7], tokens[8]),
        contrato=_contrato(contrato_filas[0]),
    )


@contextmanager
def _lectura(empresa_id: int) -> Iterator[Any]:
    """Abre una transacción de solo lectura con el rol de la empresa."""
    rol = rol_de_empresa(empresa_id)
    try:
        with conexion_empresa(empresa_id) as conexion:
            conexion.rollback()
            with conexion.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
                cursor.execute(CONSULTA_IDENTIDAD)
                fila = cursor.fetchone()
                if (
                    fila is None
                    or len(fila) != 2
                    or fila[0] != rol
                    or fila[1] != BASE_DATOS_ESPERADA
                    or fila[1] in BASES_DATOS_PROHIBIDAS
                ):
                    raise DocumentosError(
                        "La sesión no corresponde a la empresa solicitada."
                    )
                yield cursor
    except (DocumentosError, ConfiguracionError, ErrorConexion):
        raise
    except Exception as exc:
        raise DocumentosError("No se pudo leer el catálogo de la empresa.") from exc


def _resumen(empresa_id: int, fila: tuple[Any, ...]) -> DocumentoResumen:
    if len(fila) != 9:
        raise DocumentosError("El listado documental está incompleto.")
    propietario = _entero(fila[0], "empresa_id")
    if propietario != empresa_id:
        raise AislamientoDocumental("Se listó un documento de otra empresa.")
    return DocumentoResumen(
        empresa_id=propietario,
        documento_id=_texto(fila[1], "documento_id"),
        titulo=_texto(fila[2], "titulo"),
        version=_texto(fila[3], "version"),
        categoria=_texto(fila[4], "categoria"),
        formato=_texto(fila[5], "formato"),
        origen=_texto(fila[6], "origen"),
        numero_paginas=_entero_opcional(fila[7], "numero_paginas"),
        fragmentos=_entero(fila[8], "fragmentos"),
    )


def _documento(empresa_id: int, fila: tuple[Any, ...]) -> tuple[Any, ...]:
    if len(fila) != 8:
        raise DocumentosError("El documento está incompleto.")
    propietario = _entero(fila[0], "empresa_id")
    if propietario != empresa_id:
        raise AislamientoDocumental("Se leyó un documento de otra empresa.")
    return (
        propietario,
        _texto(fila[1], "documento_id"),
        _texto(fila[2], "titulo"),
        _texto(fila[3], "version"),
        _texto(fila[4], "categoria"),
        _texto(fila[5], "formato"),
        _texto(fila[6], "origen"),
        _entero_opcional(fila[7], "numero_paginas"),
    )


def _fragmento_detalle(empresa_id: int, fila: tuple[Any, ...]) -> FragmentoDetalle:
    if len(fila) != 11:
        raise DocumentosError("Un fragmento documental está incompleto.")
    propietario = _entero(fila[0], "empresa_id")
    if propietario != empresa_id:
        raise AislamientoDocumental("Se leyó un fragmento de otra empresa.")
    return FragmentoDetalle(
        empresa_id=propietario,
        chunk_id=_texto(fila[1], "chunk_id"),
        numero=_entero(fila[2], "numero_fragmento"),
        seccion=_texto_opcional(fila[3], "seccion"),
        pagina_inicio=_entero_opcional(fila[4], "pagina_inicio"),
        pagina_fin=_entero_opcional(fila[5], "pagina_fin"),
        texto=_texto(fila[6], "texto"),
        texto_embedding=_texto(fila[7], "texto_embedding"),
        tokens_texto=_entero(fila[8], "tokens_texto"),
        tokens_embedding=_entero(fila[9], "tokens_embedding"),
        tokens_solapamiento=_entero(fila[10], "tokens_solapamiento"),
    )


def _conteo(cursor: Any, consulta: str, empresa_id: int) -> int:
    cursor.execute(consulta, (empresa_id,))
    fila = cursor.fetchone()
    if fila is None or len(fila) != 1:
        raise DocumentosError("No se pudo contar el catálogo de la empresa.")
    return _entero(fila[0], "count")


def _distribucion(fila: tuple[Any, ...], campo: str) -> Distribucion:
    if len(fila) != 2:
        raise DocumentosError("La distribución documental está incompleta.")
    return Distribucion(clave=_texto(fila[0], campo), documentos=_entero(fila[1], "count"))


def _rango(minimo: object, maximo: object, media: object) -> RangoTokens:
    return RangoTokens(
        minimo=_entero_opcional(minimo, "minimo"),
        maximo=_entero_opcional(maximo, "maximo"),
        media=_float_opcional(media, "media"),
    )


def _contrato(fila: tuple[Any, ...]) -> ContratoVisible:
    if len(fila) != 7 or _entero(fila[0], "id") != 1:
        raise DocumentosError("El contrato vectorial persistido no es interpretable.")
    return ContratoVisible(
        modelo=_texto(fila[1], "modelo"),
        revision=_texto(fila[2], "revision"),
        dimensiones=_entero(fila[3], "dimensiones"),
        longitud_maxima=_entero(fila[4], "longitud_maxima"),
        tipo_datos=_texto(fila[5], "tipo_datos"),
        normalizacion=_texto(fila[6], "normalizacion"),
    )


def _texto(valor: object, campo: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise DocumentosError(f"El campo {campo} no es interpretable.")
    return valor


def _texto_opcional(valor: object, campo: str) -> str | None:
    if valor is None:
        return None
    return _texto(valor, campo)


def _entero(valor: object, campo: str) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise DocumentosError(f"El campo {campo} no es interpretable.")
    return valor


def _entero_opcional(valor: object, campo: str) -> int | None:
    if valor is None:
        return None
    return _entero(valor, campo)


def _float_opcional(valor: object, campo: str) -> float | None:
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, (int, float, Decimal)):
        raise DocumentosError(f"El campo {campo} no es interpretable.")
    numero = float(valor)
    if not math.isfinite(numero):
        raise DocumentosError(f"El campo {campo} no es interpretable.")
    return numero
