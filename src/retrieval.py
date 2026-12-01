"""Búsqueda vectorial semántica limitada a una empresa.

La consulta usa la distancia coseno exacta de pgvector, el join normalizado de
documentos y fragmentos, y el mismo contrato vectorial que la ingesta. No llama
a Gemini ni a ningún servicio externo de embeddings. Si el contrato persistido
falta o no coincide, no se atribuye una identidad a los vectores ni se busca.

Seguridad: ``empresa_id`` debe proceder, en producción, de una identidad
autenticada por el servidor. No se deduce de la pregunta ni de un modelo de
lenguaje. La selección manual de las cinco búsquedas de ``main`` es solo
demostrativa. Este módulo no abre la conexión administrativa, no desactiva RLS
y mantiene además el filtro explícito por ``empresa_id``.
"""

from __future__ import annotations

import math
import sys
import time
from decimal import Decimal
from dataclasses import dataclass
from typing import Any

import numpy as np
import psycopg
from pgvector import Vector

from src.config import ConfiguracionError, rol_de_empresa
from src.database import ErrorConexion, conexion_empresa
from src.embeddings import EMBEDDING_DIM, ContratoVectorial, contrato_vectorial, generate_embedding
from src.ingest import EMPRESAS_ESPERADAS
from src.instrumentacion import RegistroEtapas, anotar

# La estructura está fijada por el contrato de búsqueda. Los valores llegan
# como parámetros; no se concatena la pregunta ni el identificador.
CONSULTA_CONTRATO = """
SELECT id, modelo, revision, dimensiones, longitud_maxima,
       tipo_datos, normalizacion
FROM public.contrato_vectorial
ORDER BY id
"""

CONSULTA_BUSQUEDA = """
SELECT
    f.empresa_id,
    f.documento_id,
    d.titulo,
    f.numero_fragmento,
    f.texto,
    1 - (f.embedding <=> %s) AS similitud
FROM public.fragmentos AS f
JOIN public.documentos AS d
  ON d.empresa_id = f.empresa_id
 AND d.documento_id = f.documento_id
WHERE f.empresa_id = %s
ORDER BY f.embedding <=> %s, f.id
LIMIT %s
"""

TOP_K_PREDETERMINADO = 3

# Preguntas de la prueba. El identificador no se extrae del texto.
BUSQUEDAS_DEMOSTRACION = (
    (1, "¿Cuántos días de vacaciones tengo?"),
    (2, "¿Cuántos días de vacaciones tengo?"),
    (3, "¿Cuántos días de vacaciones tengo?"),
    (1, "¿La empresa me ayuda a pagar la guardería de mi hijo?"),
    (2, "¿La empresa me ayuda a pagar la guardería de mi hijo?"),
)


class RecuperacionError(RuntimeError):
    """La búsqueda no puede devolver resultados sin romper el aislamiento."""


@dataclass(frozen=True, slots=True)
class ResultadoBusqueda:
    """Fragmento recuperado, ya interpretado y atribuido a una empresa."""

    empresa_id: int
    documento_id: str
    titulo: str
    numero: int
    texto: str
    similitud: float


def buscar(
    empresa_id: int,
    pregunta: str,
    top_k: int = TOP_K_PREDETERMINADO,
    *,
    registro: RegistroEtapas | None = None,
) -> list[ResultadoBusqueda]:
    """Recupera los fragmentos más próximos de una sola empresa.

    Args:
        empresa_id: Empresa cuyas políticas RLS y credenciales se usan.
            En producción debe llegar de una identidad autenticada por el
            servidor, nunca de la pregunta ni del LLM.
        pregunta: Texto de la consulta. No se usa para elegir la empresa.
        top_k: Número máximo de fragmentos. El predeterminado es 3.

    Returns:
        Fragmentos de esa empresa, de mayor a menor similitud coseno.
        No se aplica ningún umbral de similitud.

    Raises:
        RecuperacionError: Si los parámetros no son válidos, el contrato
            vectorial falta o no coincide, el origen normalizado no se puede
            interpretar o algún fragmento no pertenece a la empresa
            solicitante. En ese último caso no se devuelve ningún resultado.
        ConfiguracionError: Si ``empresa_id`` no tiene un rol conocido.
        ErrorConexion: Si falla la conexión de esa empresa. No se reintenta
            con el rol administrativo.
    """
    inicio_validacion = time.perf_counter()
    pregunta_valida = _validar_parametros(empresa_id, pregunta, top_k)
    rol_esperado = rol_de_empresa(empresa_id)
    esperado = _contrato_esperado()
    with conexion_empresa(empresa_id) as conexion:
        # La inferencia puede tardar. No retiene la instantánea ni impide que
        # otra sesión confirme un contrato nuevo mientras se calcula el vector.
        _comprobar_sesion_y_contrato(conexion, rol_esperado, esperado)
        anotar(registro, "validacion_contrato", inicio_validacion)
        inicio_embedding = time.perf_counter()
        vector = _embedding_de_pregunta(pregunta_valida)
        if vector.dimensions() != esperado.dimensiones:
            anotar(registro, "embedding_pregunta", inicio_embedding)
            raise RecuperacionError(
                "El embedding de la pregunta no coincide con el contrato vectorial. "
                "No se realiza la búsqueda."
            )
        anotar(registro, "embedding_pregunta", inicio_embedding)
        # La comprobación definitiva y la búsqueda comparten una instantánea.
        # REPEATABLE READ impide ver un contrato nuevo y vectores antiguos, o
        # al revés, si la ingesta confirma ambos cambios en otra transacción.
        inicio_busqueda = time.perf_counter()
        with conexion.cursor() as cursor:
            cursor.execute(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
            )
            _exigir_rol_de_empresa(cursor, rol_esperado)
            _exigir_contrato_compatible(cursor, esperado)
            cursor.execute(
                CONSULTA_BUSQUEDA,
                (vector, empresa_id, vector, top_k),
            )
            filas = cursor.fetchall()
        resultados = _resultados_de_la_empresa(empresa_id, filas)
        anotar(registro, "recuperacion_postgresql", inicio_busqueda)
        return resultados


def main() -> None:
    """Ejecuta las cinco búsquedas demostrativas sin modificar datos."""
    print(
        "Prueba de recuperación. empresa_id se pasa de forma explícita; "
        "no se obtiene de la pregunta."
    )
    try:
        for empresa_id, pregunta in BUSQUEDAS_DEMOSTRACION:
            resultados = buscar(empresa_id, pregunta)
            _afirmar_aislamiento(empresa_id, resultados)
            _mostrar_busqueda(empresa_id, pregunta, resultados)
    except (RecuperacionError, ConfiguracionError, ErrorConexion, AssertionError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
    except Exception as exc:
        print(
            f"ERROR: fallo inesperado ({type(exc).__name__}). "
            "No se muestran detalles para evitar revelar secretos.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None


def _validar_parametros(empresa_id: object, pregunta: object, top_k: object) -> str:
    """Rechaza la búsqueda antes de calcular embeddings o abrir conexiones."""
    if type(empresa_id) is not int:
        raise RecuperacionError(
            "empresa_id debe ser un entero conocido, no un valor deducido de la pregunta."
        )
    if not isinstance(pregunta, str) or not pregunta.strip():
        raise RecuperacionError("La pregunta debe ser una cadena no vacía.")
    if type(top_k) is not int or top_k < 1:
        raise RecuperacionError("top_k debe ser un entero mayor o igual que 1.")
    return pregunta.strip()


def _contrato_esperado() -> ContratoVectorial:
    """Obtiene la identidad vectorial de la ingesta, no la de los datos almacenados."""
    try:
        return contrato_vectorial()
    except Exception as exc:
        raise RecuperacionError(
            "No se pudo determinar el contrato vectorial de la ingesta. "
            "No se atribuye una identidad a los fragmentos."
        ) from exc


def _comprobar_sesion_y_contrato(
    conexion: psycopg.Connection[tuple[Any, ...]],
    rol_esperado: str,
    esperado: ContratoVectorial,
) -> None:
    """Rechaza rol o contrato incompatible antes de calcular el embedding."""
    conexion.rollback()
    with conexion.cursor() as cursor:
        cursor.execute("SET TRANSACTION READ ONLY")
        _exigir_rol_de_empresa(cursor, rol_esperado)
        _exigir_contrato_compatible(cursor, esperado)
    conexion.rollback()


def _exigir_contrato_compatible(
    cursor: psycopg.Cursor[tuple[Any, ...]],
    esperado: ContratoVectorial,
) -> None:
    """Aborta antes de generar o buscar si el singleton no es el de la ingesta."""
    cursor.execute(CONSULTA_CONTRATO)
    filas = cursor.fetchall()
    if len(filas) != 1:
        raise RecuperacionError(
            "No hay un contrato vectorial único. No se atribuye una identidad "
            "a los fragmentos ni se realiza la búsqueda."
        )
    fila = filas[0]
    if len(fila) != 7:
        raise RecuperacionError(
            "El contrato vectorial persistido está incompleto. No se realiza la búsqueda."
        )
    actual = (
        _texto_de_contrato(fila[1]),
        _texto_de_contrato(fila[2]),
        _entero_de_contrato(fila[3]),
        _entero_de_contrato(fila[4]),
        _texto_de_contrato(fila[5]),
        _texto_de_contrato(fila[6]),
    )
    referencia = (
        esperado.modelo,
        esperado.revision,
        int(esperado.dimensiones),
        int(esperado.longitud_maxima),
        esperado.tipo_datos,
        esperado.normalizacion,
    )
    diferentes = [
        nombre
        for nombre, valor, referencia_campo in zip(
            ("modelo", "revision", "dimensiones", "longitud_maxima", "tipo_datos", "normalizacion"),
            actual,
            referencia,
            strict=True,
        )
        if valor != referencia_campo
    ]
    if _entero_de_contrato(fila[0]) != 1:
        diferentes.insert(0, "id")
    if diferentes:
        campos = ", ".join(diferentes) if diferentes else "id"
        raise RecuperacionError(
            "El contrato vectorial almacenado no coincide "
            f"({campos}). No se atribuye una identidad a los fragmentos "
            "ni se realiza la búsqueda."
        )


def _texto_de_contrato(valor: object) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise RecuperacionError(
            "El contrato vectorial persistido no es interpretable. "
            "No se realiza la búsqueda."
        )
    return valor


def _entero_de_contrato(valor: object) -> int:
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise RecuperacionError(
            "El contrato vectorial persistido no es interpretable. "
            "No se realiza la búsqueda."
        )
    return valor


def _embedding_de_pregunta(pregunta: str) -> Vector:
    """Genera el vector local con el mismo contrato que la ingesta."""
    vector = generate_embedding(pregunta)
    if vector.shape != (EMBEDDING_DIM,) or vector.dtype != np.float32:
        raise RecuperacionError(
            f"La pregunta debe producir un embedding float32 de {EMBEDDING_DIM} dimensiones."
        )
    if not np.isfinite(vector).all():
        raise RecuperacionError("El embedding de la pregunta contiene valores no finitos.")
    return Vector(np.ascontiguousarray(vector, dtype=np.float32))


def _exigir_rol_de_empresa(
    cursor: psycopg.Cursor[tuple[Any, ...]],
    rol_esperado: str,
) -> None:
    """Comprueba que la sesión no es el administrador ni otra empresa."""
    cursor.execute("SELECT current_user")
    fila = cursor.fetchone()
    if fila is None or fila[0] != rol_esperado:
        usuario = None if fila is None else fila[0]
        raise RecuperacionError(
            "La conexión efectiva no corresponde al rol de la empresa solicitante "
            f"({rol_esperado}); se obtuvo {usuario!r}. "
            "No se usa la conexión administrativa como alternativa."
        )


def _resultados_de_la_empresa(
    empresa_id: int,
    filas: list[tuple[object, ...]],
) -> list[ResultadoBusqueda]:
    """Interpreta el origen y aborta si cualquier fila es de otra empresa."""
    resultados: list[ResultadoBusqueda] = []
    for fila in filas:
        if len(fila) != 6:
            raise RecuperacionError(
                "La consulta devolvió una fila incompleta. No se devuelven resultados."
            )
        empresa_fila, documento_id, titulo, numero, texto, similitud = fila
        if empresa_fila != empresa_id:
            raise RecuperacionError(
                "Se recuperó un fragmento de otra empresa "
                f"(solicitante={empresa_id}, propietario={empresa_fila}). "
                "No se devuelve ningún resultado."
            )
        documento_id, numero, titulo = _interpretar_origen(documento_id, numero, titulo)
        if not isinstance(texto, str) or not texto.strip():
            raise RecuperacionError(
                "Un fragmento recuperado no tiene texto. No se devuelven resultados."
            )
        similitud_float = _similitud(similitud)
        resultados.append(
            ResultadoBusqueda(
                empresa_id=empresa_id,
                documento_id=documento_id,
                titulo=titulo,
                numero=numero,
                texto=texto,
                similitud=similitud_float,
            )
        )
    if any(resultado.empresa_id != empresa_id for resultado in resultados):
        raise RecuperacionError(
            "La verificación final encontró un fragmento de otra empresa. "
            "No se devuelve ningún resultado."
        )
    for anterior, siguiente in zip(resultados, resultados[1:], strict=False):
        if siguiente.similitud > anterior.similitud:
            raise RecuperacionError(
                "Los fragmentos no llegaron ordenados por similitud descendente."
            )
    return resultados


def _interpretar_origen(
    documento_id: object,
    numero: object,
    titulo: object,
) -> tuple[str, int, str]:
    """Usa las columnas normalizadas. No reconstruye el formato documental antiguo."""
    if not isinstance(documento_id, str) or not documento_id.strip():
        raise RecuperacionError(
            "El documento de origen no está identificado. No se devuelven resultados."
        )
    if not isinstance(titulo, str) or not titulo.strip():
        raise RecuperacionError(
            "El título del documento no está identificado. No se devuelven resultados."
        )
    if isinstance(numero, bool) or not isinstance(numero, int) or numero < 1:
        raise RecuperacionError(
            "El número de fragmento almacenado no es válido. "
            "No se devuelven resultados."
        )
    return documento_id, numero, titulo


def _similitud(valor: object) -> float:
    """Convierte la similitud coseno sin aplicar un umbral de descarte."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float, Decimal)):
        raise RecuperacionError("La similitud devuelta por PostgreSQL no es numérica.")
    similitud = float(valor)
    if not math.isfinite(similitud):
        raise RecuperacionError("La similitud devuelta no es un valor finito.")
    return similitud


def _afirmar_aislamiento(empresa_id: int, resultados: list[ResultadoBusqueda]) -> None:
    """Falla la prueba si alguna fila no pertenece a la empresa solicitante."""
    assert all(resultado.empresa_id == empresa_id for resultado in resultados), (
        "Un fragmento recuperado pertenece a una empresa distinta de la solicitante."
    )
    assert all(resultado.numero >= 1 for resultado in resultados)
    assert all(resultado.documento_id and resultado.titulo and resultado.texto for resultado in resultados)


def _mostrar_busqueda(
    empresa_id: int,
    pregunta: str,
    resultados: list[ResultadoBusqueda],
) -> None:
    print()
    print(f"Empresa solicitante: {_etiqueta_empresa(empresa_id)}")
    print(f"Pregunta: {pregunta}")
    print(f"Número de fragmentos recuperados: {len(resultados)}")
    for indice, resultado in enumerate(resultados, start=1):
        print(f"Fragmento {indice}:")
        print(f"  Empresa propietaria: {_etiqueta_empresa(resultado.empresa_id)}")
        print(f"  Documento de origen: {resultado.documento_id} — {resultado.titulo}")
        print(f"  Número de fragmento: {resultado.numero}")
        print(f"  Similitud coseno: {resultado.similitud:.6f}")
        print("  Texto recuperado:")
        print(resultado.texto)


def _etiqueta_empresa(empresa_id: int) -> str:
    nombre = EMPRESAS_ESPERADAS.get(empresa_id)
    if nombre is None:
        return str(empresa_id)
    return f"{empresa_id} ({nombre})"


if __name__ == "__main__":
    main()
