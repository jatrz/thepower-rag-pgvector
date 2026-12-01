"""Lecturas documentales de una sola empresa.

Usa exclusivamente ``conexion_empresa``. No abre la conexión administrativa,
no escribe y no devuelve embeddings. Los metadatos ausentes permanecen nulos.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Sequence

from src.config import BASE_DATOS_ESPERADA, ConfiguracionError, rol_de_empresa
from src.database import ErrorConexion, conexion_empresa

CONSULTA_IDENTIDAD = "SELECT current_user, current_database()"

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


class DocumentosError(RuntimeError):
    """La lectura no puede completarse sin romper el aislamiento."""


class AislamientoDocumental(DocumentosError):
    """Una fila leída no pertenece a la empresa solicitante."""


@dataclass(frozen=True, slots=True)
class MetadatosFragmento:
    version: str
    categoria: str
    seccion: str | None
    formato: str
    numero_paginas: int | None
    pagina_inicio: int | None
    pagina_fin: int | None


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
                ):
                    raise DocumentosError(
                        "La sesión no corresponde a la empresa solicitada."
                    )
                yield cursor
    except (DocumentosError, ConfiguracionError, ErrorConexion):
        raise
    except Exception as exc:
        raise DocumentosError("No se pudo leer el catálogo de la empresa.") from exc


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
