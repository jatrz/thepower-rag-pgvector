"""Ingesta idempotente del corpus normalizado de Enterprise RAG v2.

Prepara documentos, fragmentos y embeddings en memoria. Solo después abre la
conexión administrativa y persiste en una única transacción. No busca, no
llama a Gemini y no desactiva RLS.

La segunda ejecución conserva filas idénticas, incluido su identificador,
chunk_id, embedding y created_at. Solo inserta lo nuevo, actualiza lo
modificado y elimina fragmentos obsoletos de los documentos procesados.
Un documento ausente del manifiesto no se borra. Las secuencias solo se
adelantan con ALTER SEQUENCE ... RESTART WITH si han quedado por detrás de
los identificadores existentes. No se fija last_value de forma directa ni se
retrocede. nextval no
se revierte con ROLLBACK y este módulo no promete lo contrario. Los bloqueos
no impiden que otra sesión administrativa consuma nextval directamente.

El contrato vectorial se registra en public.contrato_vectorial antes de
escribir empresas. Si no existe y no hay fragmentos, se inserta la fila id = 1.
Si ya existe y coincide, se conserva created_at y no se actualiza. Si difiere
en cualquier campo, se aborta aunque no haya fragmentos: cambiar modelo,
revisión o configuración exige una migración y reindexación explícitas. Si hay
fragmentos sin contrato, no se les atribuye una identidad.

El candado consultivo y SHARE ROW EXCLUSIVE, tomados en el orden
contrato_vectorial, empresas, documentos y fragmentos, protegen las escrituras
ordinarias y las ingestas concurrentes. No impiden que otra sesión
administrativa consuma nextval directamente. La ingesta presupone que ningún
otro proceso administrativo manipula las secuencias durante su ejecución.
"""

from __future__ import annotations

import hashlib
import sys
import time
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Any, Sequence

import numpy as np
import psycopg
from pgvector import Vector

from src.config import (
    BASE_DATOS_ESPERADA,
    BASES_DATOS_PROHIBIDAS,
    USUARIO_ADMIN,
    ids_empresa,
)
from src.contextual_chunking import (
    FragmentoContextual,
    construir_encabezado_contextual,
    fragmentar_corpus,
    validar_fragmentos,
)
from src.database import conexion_admin
from src.embeddings import EMBEDDING_DIM, ContratoVectorial, contrato_vectorial, generate_embeddings
from src.extraction import DocumentoNormalizado, cargar_corpus

EMPRESAS_ESPERADAS = MappingProxyType(
    {
        1: "EventHub",
        2: "Clínica Sonrisa",
        3: "Ruta Norte",
    }
)

# Diferencia absoluta máxima para considerar equivalente un float32 regenerado.
TOLERANCIA_EMBEDDING = 1e-5
_CANDADO_INGESTA = (645821, 40521)
_SECUENCIAS = MappingProxyType(
    {
        "empresas": "public.empresas_id_seq",
        "fragmentos": "public.fragmentos_id_seq",
    }
)
_FORMATOS = frozenset({"pdf", "markdown", "txt"})
_ORIGENES = frozenset({"existente", "nuevo"})


class IngestaError(RuntimeError):
    """El corpus o la verificación impiden confirmar la ingesta."""


@dataclass(frozen=True, slots=True)
class FilaDocumento:
    """Documento validado, sin identificadores generados por PostgreSQL."""

    empresa_id: int
    documento_id: str
    titulo: str
    version: str
    categoria: str
    formato: str
    ruta: str
    origen: str
    sha256: str
    numero_paginas: int | None


@dataclass(frozen=True, slots=True)
class FilaFragmento:
    """Fragmento validado y listo para sincronizarse, sin id ni created_at."""

    chunk_id: str
    empresa_id: int
    documento_id: str
    seccion: str | None
    numero_seccion: int
    numero_fragmento: int
    pagina_inicio: int | None
    pagina_fin: int | None
    texto: str
    texto_embedding: str
    tokens_texto: int
    tokens_embedding: int
    tokens_solapamiento: int
    embedding: Vector


@dataclass(frozen=True, slots=True)
class ConjuntoPreparado:
    """Resultado en memoria, calculado antes de abrir la transacción."""

    documentos: tuple[FilaDocumento, ...]
    filas: tuple[FilaFragmento, ...]
    pares: tuple[tuple[int, str], ...]
    contrato: ContratoVectorial


@dataclass(frozen=True, slots=True)
class CuentasIngesta:
    """Movimientos calculados dentro de la transacción, antes del COMMIT."""

    empresas_insertadas: int
    documentos_insertados: int
    documentos_actualizados: int
    documentos_conservados: int
    fragmentos_insertados: int
    fragmentos_actualizados: int
    fragmentos_eliminados: int
    fragmentos_conservados: int
    accion_contrato: str = ""


@dataclass(frozen=True, slots=True)
class ResumenIngesta:
    """Cifras devueltas solo después de que el COMMIT ha terminado."""

    empresas: int
    documentos: int
    documentos_insertados: int
    documentos_actualizados: int
    documentos_conservados: int
    fragmentos_generados: int
    fragmentos_insertados: int
    fragmentos_actualizados: int
    fragmentos_eliminados: int
    fragmentos_conservados: int
    embeddings: int
    dimensiones: int
    modelo: str
    revision: str
    accion_contrato: str
    fragmentos_por_empresa: tuple[tuple[int, str, int], ...]
    total_fragmentos: int
    duracion_segundos: float
    resultado_transaccion: str


@dataclass(slots=True)
class EstadoTransaccion:
    """Estado observable por main sin imprimir datos de conexión."""

    resultado: str = "no iniciada"


def ingerir(estado: EstadoTransaccion | None = None) -> ResumenIngesta:
    """Prepara el corpus y lo persiste en una sola transacción administrativa."""
    if estado is None:
        estado = EstadoTransaccion()
    inicio = time.perf_counter()
    try:
        preparado = preparar_conjunto()
    except Exception:
        estado.resultado = "fallida_antes_de_conectar"
        raise
    estado.resultado = "preparada"
    try:
        with conexion_admin() as conexion:
            estado.resultado = "abierta"
            cuentas = _persistir(conexion, preparado)
            estado.resultado = "verificada"
    except Exception:
        if estado.resultado == "verificada":
            estado.resultado = "confirmacion_incierta"
        elif estado.resultado == "abierta":
            estado.resultado = "revertida"
        else:
            estado.resultado = "fallida_antes_de_conectar"
        raise
    estado.resultado = "confirmada"
    return _resumen(
        preparado,
        cuentas,
        time.perf_counter() - inicio,
    )


def preparar_conjunto(
    documentos: Sequence[DocumentoNormalizado] | None = None,
    fragmentos: Sequence[FragmentoContextual] | None = None,
) -> ConjuntoPreparado:
    """Valida el corpus y genera embeddings sin abrir PostgreSQL."""
    origen = tuple(documentos) if documentos is not None else cargar_corpus()
    piezas = tuple(fragmentos) if fragmentos is not None else fragmentar_corpus(origen)
    validar_fragmentos(piezas, origen)
    _validar_conjunto(origen, piezas)
    contrato = contrato_vectorial()
    _validar_contrato(contrato)
    textos = [pieza.texto_embedding for pieza in piezas]
    vectores = generate_embeddings(textos)
    _validar_embeddings(vectores, len(piezas))
    filas_documento = tuple(_fila_documento(documento) for documento in origen)
    filas = tuple(
        _fila_fragmento(pieza, vector)
        for pieza, vector in zip(piezas, vectores, strict=True)
    )
    pares = tuple(sorted({(fila.empresa_id, fila.documento_id) for fila in filas_documento}))
    if len(pares) != len(filas_documento) or len(filas) != len(piezas):
        raise IngestaError("La preparación no conservó documentos y fragmentos.")
    return ConjuntoPreparado(
        documentos=filas_documento,
        filas=filas,
        pares=pares,
        contrato=contrato,
    )


def main() -> None:
    """Ejecuta la ingesta y muestra el resumen solo si el COMMIT terminó."""
    inicio = time.perf_counter()
    estado = EstadoTransaccion()
    try:
        resumen = ingerir(estado)
    except Exception as exc:
        duracion = time.perf_counter() - inicio
        print(f"Resultado de la transacción: {estado.resultado}")
        print(f"Tiempo total de ejecución: {duracion:.3f} s")
        print(f"ERROR: {_mensaje_sin_secreto(exc)}", file=sys.stderr)
        raise SystemExit(1) from None
    _mostrar_resumen(resumen)


def _validar_conjunto(
    documentos: Sequence[DocumentoNormalizado],
    fragmentos: Sequence[FragmentoContextual],
) -> None:
    """Comprueba empresas, metadatos, numeración, textos y páginas."""
    if tuple(ids_empresa()) != tuple(EMPRESAS_ESPERADAS):
        raise IngestaError(
            "Los identificadores configurados no coinciden con el corpus previsto."
        )
    if not documentos or not fragmentos:
        raise IngestaError("El corpus no contiene documentos y fragmentos.")

    pares: set[tuple[int, str]] = set()
    por_par: dict[tuple[int, str], DocumentoNormalizado] = {}
    for documento in documentos:
        if not isinstance(documento, DocumentoNormalizado):
            raise IngestaError("Hay un elemento que no es un documento normalizado.")
        meta = documento.metadatos
        if EMPRESAS_ESPERADAS.get(meta.empresa_id) != meta.empresa_nombre:
            raise IngestaError(
                f"La empresa de {meta.documento_id} no coincide con la configuración."
            )
        par = (meta.empresa_id, meta.documento_id)
        # La clave persistida es (empresa_id, documento_id). cargar_manifiesto
        # y validar_fragmentos exigen además unicidad global de documento_id;
        # esa restricción no se duplica aquí.
        if par in pares:
            raise IngestaError(
                f"Documento duplicado para la empresa {meta.empresa_id}: {meta.documento_id}."
            )
        pares.add(par)
        por_par[par] = documento
        _validar_documento(documento)
    if {meta.empresa_id for meta in (doc.metadatos for doc in documentos)} != set(EMPRESAS_ESPERADAS):
        raise IngestaError("Las empresas del corpus no coinciden con las configuradas.")

    chunk_ids: set[str] = set()
    numeros: dict[tuple[int, str], list[int]] = {}
    for pieza in fragmentos:
        if not isinstance(pieza, FragmentoContextual):
            raise IngestaError("Hay un elemento que no es un fragmento contextual.")
        par = (pieza.empresa_id, pieza.documento_id)
        documento = por_par.get(par)
        if documento is None:
            raise IngestaError(f"Fragmento sin documento de origen: {pieza.documento_id}.")
        if pieza.chunk_id in chunk_ids:
            raise IngestaError(f"chunk_id duplicado: {pieza.chunk_id}.")
        if len(pieza.chunk_id) != 64 or any(c not in "0123456789abcdef" for c in pieza.chunk_id):
            raise IngestaError(f"chunk_id no hexadecimal en {pieza.documento_id}.")
        chunk_ids.add(pieza.chunk_id)
        _validar_fragmento(pieza, documento)
        numeros.setdefault(par, []).append(pieza.numero_fragmento)
    if set(numeros) != pares:
        raise IngestaError("Algún documento del corpus no produjo fragmentos.")
    for (empresa_id, documento_id), serie in numeros.items():
        if sorted(serie) != list(range(1, len(serie) + 1)):
            raise IngestaError(
                f"Los fragmentos de {empresa_id}/{documento_id} no son continuos."
            )


def _validar_documento(documento: DocumentoNormalizado) -> None:
    meta = documento.metadatos
    if meta.formato not in _FORMATOS or meta.origen not in _ORIGENES:
        raise IngestaError(f"Formato u origen no admitido en {meta.documento_id}.")
    if len(documento.sha256) != 64 or any(c not in "0123456789abcdef" for c in documento.sha256):
        raise IngestaError(f"SHA-256 no válido en {meta.documento_id}.")
    if meta.formato == "pdf":
        if documento.numero_paginas is None or documento.numero_paginas < 1:
            raise IngestaError(f"El PDF {meta.documento_id} no informa sus páginas.")
    elif documento.numero_paginas is not None:
        raise IngestaError(f"{meta.documento_id} no es PDF y no debe tener páginas.")


def _validar_fragmento(
    pieza: FragmentoContextual,
    documento: DocumentoNormalizado,
) -> None:
    meta = documento.metadatos
    if pieza.sha256_documento != documento.sha256 or pieza.version != meta.version:
        raise IngestaError(f"Metadatos incoherentes en {pieza.documento_id}.")
    if not pieza.texto.strip() or not pieza.texto_embedding.strip():
        raise IngestaError(f"Texto vacío en {pieza.documento_id}.")
    encabezado = construir_encabezado_contextual(
        pieza.empresa_nombre,
        pieza.titulo,
        pieza.version,
        pieza.seccion or None,
    )
    if pieza.encabezado_contextual != encabezado:
        raise IngestaError(f"Encabezado incoherente en {pieza.documento_id}.")
    if pieza.texto_embedding != f"{encabezado}\n\n{pieza.texto}":
        raise IngestaError(f"texto_embedding incoherente en {pieza.documento_id}.")
    if (
        pieza.tokens_texto < 1
        or pieza.tokens_embedding < 1
        or pieza.tokens_embedding > 128
        or pieza.tokens_solapamiento < 0
        or pieza.tokens_solapamiento >= pieza.tokens_texto
    ):
        raise IngestaError(f"Tokens no válidos en {pieza.documento_id}.")
    if pieza.numero_seccion < 1 or pieza.numero_fragmento < 1:
        raise IngestaError(f"Numeración no válida en {pieza.documento_id}.")
    _validar_paginas(pieza, documento)


def _validar_paginas(pieza: FragmentoContextual, documento: DocumentoNormalizado) -> None:
    inicio, fin = pieza.pagina_inicio, pieza.pagina_fin
    if (inicio is None) != (fin is None):
        raise IngestaError(f"Páginas incompletas en {pieza.documento_id}.")
    if documento.metadatos.formato != "pdf":
        if inicio is not None:
            raise IngestaError(f"{pieza.documento_id} no es PDF y no debe citar páginas.")
        return
    if inicio is None:
        return
    if inicio < 1 or fin is None or fin < inicio:
        raise IngestaError(f"Rango de páginas no válido en {pieza.documento_id}.")
    if documento.numero_paginas is None or fin > documento.numero_paginas:
        raise IngestaError(f"Las páginas exceden el PDF {pieza.documento_id}.")


def _validar_contrato(contrato: ContratoVectorial) -> None:
    if (
        contrato.dimensiones != EMBEDDING_DIM
        or contrato.tipo_datos != "float32"
        or contrato.normalizacion != "l2"
        or contrato.longitud_maxima != 128
        or not contrato.modelo
        or not contrato.revision
    ):
        raise IngestaError("El contrato vectorial no es compatible con VECTOR(384).")


def _validar_embeddings(vectores: np.ndarray, cantidad: int) -> None:
    """Rechaza un lote que no pueda almacenarse en VECTOR(384)."""
    if vectores.shape != (cantidad, EMBEDDING_DIM):
        raise IngestaError(
            f"Se esperaban embeddings ({cantidad}, {EMBEDDING_DIM}); se obtuvieron {vectores.shape}."
        )
    if vectores.dtype != np.float32:
        raise IngestaError(f"Los embeddings deben ser float32, no {vectores.dtype}.")
    if not np.isfinite(vectores).all():
        raise IngestaError("Hay embeddings con valores no finitos.")
    normas = np.linalg.norm(vectores, axis=1)
    if np.any(normas == 0) or not np.allclose(normas, 1.0, rtol=0.0, atol=TOLERANCIA_EMBEDDING):
        raise IngestaError("Hay embeddings de norma nula o no normalizados.")


def _fila_documento(documento: DocumentoNormalizado) -> FilaDocumento:
    meta = documento.metadatos
    return FilaDocumento(
        empresa_id=meta.empresa_id,
        documento_id=meta.documento_id,
        titulo=meta.titulo,
        version=meta.version,
        categoria=meta.categoria,
        formato=meta.formato,
        ruta=meta.ruta,
        origen=meta.origen,
        sha256=documento.sha256,
        numero_paginas=documento.numero_paginas,
    )


def _fila_fragmento(pieza: FragmentoContextual, vector: np.ndarray) -> FilaFragmento:
    return FilaFragmento(
        chunk_id=pieza.chunk_id,
        empresa_id=pieza.empresa_id,
        documento_id=pieza.documento_id,
        seccion=pieza.seccion.strip() or None,
        numero_seccion=pieza.numero_seccion,
        numero_fragmento=pieza.numero_fragmento,
        pagina_inicio=pieza.pagina_inicio,
        pagina_fin=pieza.pagina_fin,
        texto=pieza.texto,
        texto_embedding=pieza.texto_embedding,
        tokens_texto=pieza.tokens_texto,
        tokens_embedding=pieza.tokens_embedding,
        tokens_solapamiento=pieza.tokens_solapamiento,
        embedding=Vector(np.ascontiguousarray(vector, dtype=np.float32)),
    )


def _persistir(
    conexion: psycopg.Connection[tuple[Any, ...]],
    preparado: ConjuntoPreparado,
) -> CuentasIngesta:
    """Sincroniza y verifica. El context manager confirma si no hay error."""
    with conexion.cursor() as cursor:
        _exigir_rol_administrativo(cursor)
        _bloquear_ingesta(cursor)
        estado_contrato = _registrar_contrato(cursor, preparado.contrato)
        empresas_insertadas = _registrar_empresas(cursor)
        ajenos_antes = _huellas_ajenas(cursor, preparado.pares)
        cuentas = replace(
            _sincronizar(cursor, preparado, empresas_insertadas),
            accion_contrato=estado_contrato.accion,
        )
        _verificar_antes_de_confirmar(
            cursor, preparado, cuentas, ajenos_antes, estado_contrato
        )
    return cuentas


def _exigir_rol_administrativo(cursor: psycopg.Cursor[tuple[Any, ...]]) -> None:
    """Impide ingerir con un rol de empresa o con una identidad suplantada."""
    cursor.execute(
        """
        SELECT current_user,
               session_user,
               current_database(),
               (
                   SELECT rolsuper OR rolbypassrls
                   FROM pg_roles
                   WHERE rolname = current_user
               )
        """
    )
    fila = cursor.fetchone()
    if fila is None:
        raise IngestaError("No se pudo identificar el rol de la conexión.")
    usuario, sesion, base_datos, puede_escribir = fila
    if base_datos in BASES_DATOS_PROHIBIDAS:
        raise IngestaError(
            "La ingesta solo puede ejecutarse con la identidad administrativa "
            "sobre la base de datos prevista. "
            f"{base_datos} pertenece a una infraestructura anterior y no hay fallback."
        )
    if (
        usuario != USUARIO_ADMIN
        or sesion != USUARIO_ADMIN
        or base_datos != BASE_DATOS_ESPERADA
    ):
        raise IngestaError(
            "La ingesta solo puede ejecutarse con la identidad administrativa "
            "sobre la base de datos prevista."
        )
    if puede_escribir is not True:
        raise IngestaError(
            "El rol administrativo no puede escribir con RLS forzado. "
            "No se utiliza un rol de empresa como alternativa."
        )


def _bloquear_ingesta(cursor: psycopg.Cursor[tuple[Any, ...]]) -> None:
    """Serializa ingestas y bloquea escrituras ordinarias durante la verificación.

    El candado consultivo y SHARE ROW EXCLUSIVE impiden inserciones,
    actualizaciones y borrados concurrentes, incluidas otras ingestas, y
    permiten lecturas. No impiden que otra sesión administrativa consuma
    nextval directamente. La ingesta presupone que ningún otro proceso
    administrativo manipula las secuencias durante su ejecución.
    """
    cursor.execute(
        "SELECT pg_advisory_xact_lock(%s, %s)",
        _CANDADO_INGESTA,
    )
    cursor.execute(
        """
        LOCK TABLE public.contrato_vectorial, public.empresas,
                   public.documentos, public.fragmentos
        IN SHARE ROW EXCLUSIVE MODE
        """
    )


@dataclass(frozen=True, slots=True)
class _EstadoContrato:
    accion: str
    created_at: object


def _registrar_contrato(
    cursor: psycopg.Cursor[tuple[Any, ...]],
    contrato: ContratoVectorial,
) -> _EstadoContrato:
    """Inserta el singleton solo si la tabla y los fragmentos están vacíos."""
    cursor.execute(
        """
        SELECT id, modelo, revision, dimensiones, longitud_maxima,
               tipo_datos, normalizacion, created_at
        FROM public.contrato_vectorial
        WHERE id = 1
        FOR UPDATE
        """
    )
    almacenado = cursor.fetchone()
    cursor.execute("SELECT COUNT(*) FROM public.contrato_vectorial")
    total = cursor.fetchone()
    if total is None or int(total[0]) > 1 or (almacenado is None and int(total[0]) != 0):
        raise IngestaError(
            "contrato_vectorial debe contener como máximo la fila id = 1."
        )
    if almacenado is None:
        cursor.execute("SELECT COUNT(*) FROM public.fragmentos")
        fragmentos = cursor.fetchone()
        if fragmentos is None or int(fragmentos[0]) != 0:
            raise IngestaError(
                "Hay fragmentos sin contrato vectorial. No se les atribuye "
                "una identidad ni se inserta un contrato."
            )
        cursor.execute(
            """
            INSERT INTO public.contrato_vectorial (
                id, modelo, revision, dimensiones, longitud_maxima,
                tipo_datos, normalizacion
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                1,
                contrato.modelo,
                contrato.revision,
                contrato.dimensiones,
                contrato.longitud_maxima,
                contrato.tipo_datos,
                contrato.normalizacion,
            ),
        )
        cursor.execute(
            """
            SELECT created_at
            FROM public.contrato_vectorial
            WHERE id = 1
            """
        )
        creado = cursor.fetchone()
        if creado is None:
            raise IngestaError("No se pudo leer el contrato recién registrado.")
        return _EstadoContrato("registrado", creado[0])

    if int(almacenado[0]) != 1:
        raise IngestaError("El contrato almacenado no usa el identificador 1.")
    esperado = (
        contrato.modelo,
        contrato.revision,
        int(contrato.dimensiones),
        int(contrato.longitud_maxima),
        contrato.tipo_datos,
        contrato.normalizacion,
    )
    actual = (
        str(almacenado[1]),
        str(almacenado[2]),
        int(almacenado[3]),
        int(almacenado[4]),
        str(almacenado[5]),
        str(almacenado[6]),
    )
    diferentes = [
        nombre
        for nombre, valor, referencia in zip(
            ("modelo", "revision", "dimensiones", "longitud_maxima", "tipo_datos", "normalizacion"),
            actual,
            esperado,
            strict=True,
        )
        if valor != referencia
    ]
    if diferentes:
        raise IngestaError(
            "El contrato vectorial almacenado difiere en "
            + ", ".join(diferentes)
            + ". Cambiar el modelo, la revisión o la configuración vectorial "
            "exige una migración y reindexación explícitas. "
            "No se actualiza el contrato existente."
        )
    return _EstadoContrato("conservado", almacenado[7])


def _registrar_empresas(cursor: psycopg.Cursor[tuple[Any, ...]]) -> int:
    """Inserta empresas ausentes y aborta ante cualquier conflicto id/nombre."""
    ids = list(EMPRESAS_ESPERADAS)
    nombres = list(EMPRESAS_ESPERADAS.values())
    cursor.execute(
        """
        SELECT id, nombre
        FROM public.empresas
        WHERE id = ANY(%s) OR nombre = ANY(%s)
        FOR UPDATE
        """,
        (ids, nombres),
    )
    existentes = cursor.fetchall()
    por_id = {int(empresa_id): str(nombre) for empresa_id, nombre in existentes}
    por_nombre = {str(nombre): int(empresa_id) for empresa_id, nombre in existentes}
    if len(por_id) != len(existentes) or len(por_nombre) != len(existentes):
        raise IngestaError("Hay identificadores o nombres de empresa duplicados.")
    pendientes: list[tuple[int, str]] = []
    for empresa_id, nombre in EMPRESAS_ESPERADAS.items():
        nombre_existente = por_id.get(empresa_id)
        if nombre_existente is not None and nombre_existente != nombre:
            raise IngestaError(f"El id {empresa_id} ya pertenece a otro nombre.")
        id_del_nombre = por_nombre.get(nombre)
        if id_del_nombre is not None and id_del_nombre != empresa_id:
            raise IngestaError(f"El nombre {nombre!r} ya pertenece a otro id.")
        if nombre_existente is None:
            pendientes.append((empresa_id, nombre))
    if pendientes:
        cursor.executemany(
            """
            INSERT INTO public.empresas (id, nombre)
            OVERRIDING SYSTEM VALUE
            VALUES (%s, %s)
            """,
            pendientes,
        )
    _adelantar_secuencia_si_esta_retrasada(cursor, "empresas")
    cursor.execute(
        """
        SELECT id, nombre
        FROM public.empresas
        WHERE id = ANY(%s)
        ORDER BY id
        """,
        (ids,),
    )
    registradas = [(int(empresa_id), str(nombre)) for empresa_id, nombre in cursor.fetchall()]
    if registradas != list(EMPRESAS_ESPERADAS.items()):
        raise IngestaError("Las empresas resultantes no coinciden con el corpus.")
    return len(pendientes)


def _adelantar_secuencia_si_esta_retrasada(
    cursor: psycopg.Cursor[tuple[Any, ...]],
    clave: str,
) -> None:
    """Adelanta la secuencia solo si el siguiente valor no superaría MAX(id).

    Usa ALTER SEQUENCE ... RESTART WITH y no fija last_value de forma directa.
    No retrocede ni se
    realinea si ya está por delante. ALTER SEQUENCE no consume nextval; un
    valor ya consumido por nextval no vuelve con ROLLBACK. El candado y los
    bloqueos de tabla no cubren un nextval administrativo directo.
    """
    nombre = _SECUENCIAS[clave]
    cursor.execute(f"SELECT last_value, is_called FROM {nombre}")
    fila = cursor.fetchone()
    if fila is None:
        raise IngestaError(f"No se pudo leer la secuencia de {clave}.")
    last_value, is_called = int(fila[0]), bool(fila[1])
    tabla = "public.empresas" if clave == "empresas" else "public.fragmentos"
    cursor.execute(f"SELECT MAX(id) FROM {tabla}")
    maximo = cursor.fetchone()
    max_id = None if maximo is None or maximo[0] is None else int(maximo[0])
    reinicio = reinicio_si_retrasada(last_value, is_called, max_id)
    if reinicio is None:
        return
    if type(reinicio) is not int or reinicio < 1:
        raise IngestaError(f"Reinicio no válido para la secuencia de {clave}.")
    cursor.execute(f"ALTER SEQUENCE {nombre} RESTART WITH {reinicio}")


def reinicio_si_retrasada(
    last_value: int,
    is_called: bool,
    max_id: int | None,
) -> int | None:
    """Devuelve el próximo valor seguro, o None si no hace falta adelantar."""
    if max_id is None:
        return None
    siguiente = last_value + 1 if is_called else last_value
    if siguiente <= max_id:
        return max_id + 1
    return None


def _sincronizar(
    cursor: psycopg.Cursor[tuple[Any, ...]],
    preparado: ConjuntoPreparado,
    empresas_insertadas: int,
) -> CuentasIngesta:
    almacenados_doc = _documentos_procesados(cursor, preparado.pares)
    almacenados_frag = _fragmentos_procesados(cursor, preparado.pares)
    _rechazar_chunk_ajeno(cursor, preparado)
    plan_doc = planificar_documentos(almacenados_doc, preparado.documentos)
    plan_frag = planificar_fragmentos(almacenados_frag, preparado.filas)
    _aplicar_documentos(cursor, plan_doc)
    _aplicar_fragmentos(cursor, preparado.pares, plan_frag)
    return CuentasIngesta(
        empresas_insertadas=empresas_insertadas,
        documentos_insertados=len(plan_doc.insertar),
        documentos_actualizados=len(plan_doc.actualizar),
        documentos_conservados=len(plan_doc.conservar),
        fragmentos_insertados=len(plan_frag.insertar),
        fragmentos_actualizados=len(plan_frag.actualizar),
        fragmentos_eliminados=len(plan_frag.eliminar),
        fragmentos_conservados=len(plan_frag.conservar),
    )


@dataclass(frozen=True, slots=True)
class PlanDocumentos:
    insertar: tuple[FilaDocumento, ...]
    actualizar: tuple[FilaDocumento, ...]
    conservar: tuple[FilaDocumento, ...]


@dataclass(frozen=True, slots=True)
class PlanFragmentos:
    insertar: tuple[FilaFragmento, ...]
    actualizar: tuple[tuple[int, FilaFragmento, bool], ...]
    eliminar: tuple[str, ...]
    conservar: tuple[str, ...]


def planificar_documentos(
    almacenados: Sequence[tuple[Any, ...]],
    preparados: Sequence[FilaDocumento],
) -> PlanDocumentos:
    """Clasifica documentos sin borrar los que no están en el corpus."""
    por_par = {
        (int(fila[0]), str(fila[1])): fila
        for fila in almacenados
    }
    if len(por_par) != len(tuple(almacenados)):
        raise IngestaError("Hay documentos procesados duplicados.")
    insertar: list[FilaDocumento] = []
    actualizar: list[FilaDocumento] = []
    conservar: list[FilaDocumento] = []
    for preparado in preparados:
        actual = por_par.get((preparado.empresa_id, preparado.documento_id))
        if actual is None:
            insertar.append(preparado)
        elif _documento_igual(actual, preparado):
            conservar.append(preparado)
        else:
            actualizar.append(preparado)
    return PlanDocumentos(
        insertar=tuple(insertar),
        actualizar=tuple(actualizar),
        conservar=tuple(conservar),
    )


def planificar_fragmentos(
    almacenados: Sequence[tuple[Any, ...]],
    preparados: Sequence[FilaFragmento],
) -> PlanFragmentos:
    """Conserva el id de los fragmentos equivalentes y evita conflictos UNIQUE."""
    por_chunk: dict[str, tuple[Any, ...]] = {}
    for fila in almacenados:
        chunk_id = str(fila[1])
        if chunk_id in por_chunk:
            raise IngestaError(f"chunk_id duplicado en la base: {chunk_id}.")
        por_chunk[chunk_id] = fila
    insertar: list[FilaFragmento] = []
    actualizar: list[tuple[int, FilaFragmento, bool]] = []
    conservar: list[str] = []
    preparados_ids: set[str] = set()
    for preparado in preparados:
        if preparado.chunk_id in preparados_ids:
            raise IngestaError(f"chunk_id duplicado en la preparación: {preparado.chunk_id}.")
        preparados_ids.add(preparado.chunk_id)
        actual = por_chunk.get(preparado.chunk_id)
        if actual is None:
            insertar.append(preparado)
            continue
        if (int(actual[2]), str(actual[3])) != (preparado.empresa_id, preparado.documento_id):
            raise IngestaError(f"chunk_id {preparado.chunk_id} pertenece a otro documento.")
        if int(actual[6]) != preparado.numero_fragmento:
            raise IngestaError(f"La posición de {preparado.chunk_id} no es coherente.")
        reemplazar_vector = not embeddings_equivalentes(actual[14], preparado.embedding)
        if _fragmento_igual(actual, preparado) and not reemplazar_vector:
            conservar.append(preparado.chunk_id)
        else:
            actualizar.append((int(actual[0]), preparado, reemplazar_vector))
    eliminar = tuple(sorted(set(por_chunk) - preparados_ids))
    return PlanFragmentos(
        insertar=tuple(insertar),
        actualizar=tuple(actualizar),
        eliminar=eliminar,
        conservar=tuple(conservar),
    )


def embeddings_equivalentes(almacenado: object, preparado: Vector) -> bool:
    """Compara float32 del contrato sin exigir igualdad bit a bit.

    Un vector almacenado que no tenga 384 componentes finitos y norma L2
    unitaria no es equivalente, aunque sus componentes se parezcan.
    """
    try:
        origen = _vector_comparable(almacenado)
        destino = _vector_comparable(preparado)
    except (AttributeError, TypeError, ValueError) as exc:
        raise IngestaError("No se pudo comparar un embedding almacenado.") from exc
    if not _cumple_contrato_vectorial(origen) or not _cumple_contrato_vectorial(destino):
        return False
    return bool(np.max(np.abs(origen - destino)) <= TOLERANCIA_EMBEDDING)


def _vector_comparable(valor: object) -> np.ndarray:
    datos = valor.to_list() if isinstance(valor, Vector) else valor
    return np.asarray(datos, dtype=np.float32)


def _cumple_contrato_vectorial(vector: np.ndarray) -> bool:
    if vector.shape != (EMBEDDING_DIM,):
        return False
    if not np.isfinite(vector).all():
        return False
    norma = float(np.linalg.norm(vector))
    return bool(np.isclose(norma, 1.0, rtol=0.0, atol=TOLERANCIA_EMBEDDING))


def _documento_igual(almacenado: tuple[Any, ...], preparado: FilaDocumento) -> bool:
    return (
        str(almacenado[2]) == preparado.titulo
        and str(almacenado[3]) == preparado.version
        and str(almacenado[4]) == preparado.categoria
        and str(almacenado[5]) == preparado.formato
        and str(almacenado[6]) == preparado.ruta
        and str(almacenado[7]) == preparado.origen
        and str(almacenado[8]) == preparado.sha256
        and _entero_opcional(almacenado[9]) == preparado.numero_paginas
    )


def _fragmento_igual(almacenado: tuple[Any, ...], preparado: FilaFragmento) -> bool:
    return (
        str(almacenado[1]) == preparado.chunk_id
        and int(almacenado[2]) == preparado.empresa_id
        and str(almacenado[3]) == preparado.documento_id
        and _texto_opcional(almacenado[4]) == preparado.seccion
        and int(almacenado[5]) == preparado.numero_seccion
        and int(almacenado[6]) == preparado.numero_fragmento
        and _entero_opcional(almacenado[7]) == preparado.pagina_inicio
        and _entero_opcional(almacenado[8]) == preparado.pagina_fin
        and str(almacenado[9]) == preparado.texto
        and str(almacenado[10]) == preparado.texto_embedding
        and int(almacenado[11]) == preparado.tokens_texto
        and int(almacenado[12]) == preparado.tokens_embedding
        and int(almacenado[13]) == preparado.tokens_solapamiento
    )


def _entero_opcional(valor: object) -> int | None:
    return None if valor is None else int(valor)


def _texto_opcional(valor: object) -> str | None:
    return None if valor is None else str(valor)


def _documentos_procesados(
    cursor: psycopg.Cursor[tuple[Any, ...]],
    pares: tuple[tuple[int, str], ...],
) -> list[tuple[Any, ...]]:
    marcadores, parametros = _marcadores_pares(pares)
    cursor.execute(
        f"""
        SELECT d.empresa_id, d.documento_id, d.titulo,
               d.version, d.categoria, d.formato,
               d.ruta, d.origen, d.sha256,
               d.numero_paginas, d.created_at
        FROM public.documentos AS d
        JOIN (VALUES {marcadores}) AS esperado(empresa_id, documento_id)
          ON d.empresa_id = esperado.empresa_id
         AND d.documento_id = esperado.documento_id
        ORDER BY d.empresa_id, d.documento_id
        FOR UPDATE OF d
        """,
        parametros,
    )
    return list(cursor.fetchall())


def _fragmentos_procesados(
    cursor: psycopg.Cursor[tuple[Any, ...]],
    pares: tuple[tuple[int, str], ...],
) -> list[tuple[Any, ...]]:
    marcadores, parametros = _marcadores_pares(pares)
    cursor.execute(
        f"""
        SELECT f.id, f.chunk_id, f.empresa_id,
               f.documento_id, f.seccion, f.numero_seccion,
               f.numero_fragmento, f.pagina_inicio, f.pagina_fin,
               f.texto, f.texto_embedding, f.tokens_texto,
               f.tokens_embedding, f.tokens_solapamiento,
               f.embedding, f.created_at
        FROM public.fragmentos AS f
        JOIN (VALUES {marcadores}) AS esperado(empresa_id, documento_id)
          ON f.empresa_id = esperado.empresa_id
         AND f.documento_id = esperado.documento_id
        ORDER BY f.empresa_id, f.documento_id, f.numero_fragmento
        FOR UPDATE OF f
        """,
        parametros,
    )
    return list(cursor.fetchall())


def _rechazar_chunk_ajeno(
    cursor: psycopg.Cursor[tuple[Any, ...]],
    preparado: ConjuntoPreparado,
) -> None:
    marcadores, parametros = _marcadores_pares(preparado.pares)
    cursor.execute(
        f"""
        SELECT f.chunk_id
        FROM public.fragmentos AS f
        WHERE f.chunk_id = ANY(%s)
          AND NOT EXISTS (
              SELECT 1
              FROM (VALUES {marcadores}) AS esperado(empresa_id, documento_id)
              WHERE f.empresa_id = esperado.empresa_id
                AND f.documento_id = esperado.documento_id
          )
        """,
        ([fila.chunk_id for fila in preparado.filas], *parametros),
    )
    conflicto = cursor.fetchone()
    if conflicto is not None:
        raise IngestaError("Un chunk_id preparado ya pertenece a un documento ajeno.")


def _aplicar_documentos(
    cursor: psycopg.Cursor[tuple[Any, ...]],
    plan: PlanDocumentos,
) -> None:
    if plan.insertar:
        cursor.executemany(
            """
            INSERT INTO public.documentos (
                empresa_id, documento_id, titulo, version, categoria, formato,
                ruta, origen, sha256, numero_paginas
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            [_parametros_documento(fila) for fila in plan.insertar],
        )
    if plan.actualizar:
        cursor.executemany(
            """
            UPDATE public.documentos
               SET titulo = %s,
                   version = %s,
                   categoria = %s,
                   formato = %s,
                   ruta = %s,
                   origen = %s,
                   sha256 = %s,
                   numero_paginas = %s
             WHERE empresa_id = %s
               AND documento_id = %s
            """,
            [
                (
                    fila.titulo,
                    fila.version,
                    fila.categoria,
                    fila.formato,
                    fila.ruta,
                    fila.origen,
                    fila.sha256,
                    fila.numero_paginas,
                    fila.empresa_id,
                    fila.documento_id,
                )
                for fila in plan.actualizar
            ],
        )


def _parametros_documento(fila: FilaDocumento) -> tuple[Any, ...]:
    return (
        fila.empresa_id,
        fila.documento_id,
        fila.titulo,
        fila.version,
        fila.categoria,
        fila.formato,
        fila.ruta,
        fila.origen,
        fila.sha256,
        fila.numero_paginas,
    )


def _aplicar_fragmentos(
    cursor: psycopg.Cursor[tuple[Any, ...]],
    pares: tuple[tuple[int, str], ...],
    plan: PlanFragmentos,
) -> None:
    # Primero se liberan posiciones y chunk_id obsoletos. Después se actualizan
    # las filas conservadas por id y solo al final se insertan las nuevas.
    if plan.eliminar:
        marcadores, parametros = _marcadores_pares(pares)
        cursor.execute(
            f"""
            DELETE FROM public.fragmentos AS f
            USING (VALUES {marcadores}) AS esperado(empresa_id, documento_id)
            WHERE f.empresa_id = esperado.empresa_id
              AND f.documento_id = esperado.documento_id
              AND f.chunk_id = ANY(%s)
            """,
            [*parametros, list(plan.eliminar)],
        )
    # Después del borrado, MAX(id) ya no incluye filas obsoletas. Solo se
    # adelanta si el siguiente nextval podría colisionar con un id vigente.
    _adelantar_secuencia_si_esta_retrasada(cursor, "fragmentos")
    for identificador, fila, reemplazar_vector in plan.actualizar:
        if reemplazar_vector:
            cursor.execute(
                """
                UPDATE public.fragmentos
                   SET seccion = %s,
                       numero_seccion = %s,
                       numero_fragmento = %s,
                       pagina_inicio = %s,
                       pagina_fin = %s,
                       texto = %s,
                       texto_embedding = %s,
                       tokens_texto = %s,
                       tokens_embedding = %s,
                       tokens_solapamiento = %s,
                       embedding = %s
                 WHERE id = %s
                   AND empresa_id = %s
                   AND documento_id = %s
                   AND chunk_id = %s
                """,
                (*_parametros_fragmento_sin_vector(fila), fila.embedding, identificador, fila.empresa_id, fila.documento_id, fila.chunk_id),
            )
        else:
            cursor.execute(
                """
                UPDATE public.fragmentos
                   SET seccion = %s,
                       numero_seccion = %s,
                       numero_fragmento = %s,
                       pagina_inicio = %s,
                       pagina_fin = %s,
                       texto = %s,
                       texto_embedding = %s,
                       tokens_texto = %s,
                       tokens_embedding = %s,
                       tokens_solapamiento = %s
                 WHERE id = %s
                   AND empresa_id = %s
                   AND documento_id = %s
                   AND chunk_id = %s
                """,
                (*_parametros_fragmento_sin_vector(fila), identificador, fila.empresa_id, fila.documento_id, fila.chunk_id),
            )
    if plan.insertar:
        cursor.executemany(
            """
            INSERT INTO public.fragmentos (
                chunk_id, empresa_id, documento_id, seccion, numero_seccion,
                numero_fragmento, pagina_inicio, pagina_fin, texto, texto_embedding,
                tokens_texto, tokens_embedding, tokens_solapamiento, embedding
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            [_parametros_fragmento(fila) for fila in plan.insertar],
        )


def _parametros_fragmento_sin_vector(fila: FilaFragmento) -> tuple[Any, ...]:
    return (
        fila.seccion,
        fila.numero_seccion,
        fila.numero_fragmento,
        fila.pagina_inicio,
        fila.pagina_fin,
        fila.texto,
        fila.texto_embedding,
        fila.tokens_texto,
        fila.tokens_embedding,
        fila.tokens_solapamiento,
    )


def _parametros_fragmento(fila: FilaFragmento) -> tuple[Any, ...]:
    return (
        fila.chunk_id,
        fila.empresa_id,
        fila.documento_id,
        *_parametros_fragmento_sin_vector(fila),
        fila.embedding,
    )


def _huellas_ajenas(
    cursor: psycopg.Cursor[tuple[Any, ...]],
    pares: tuple[tuple[int, str], ...],
) -> tuple[str, str, str]:
    return (
        _huella_consulta(
            cursor,
            """
            SELECT id, nombre, created_at
            FROM public.empresas
            WHERE NOT (id = ANY(%s))
            ORDER BY id
            """,
            (list(EMPRESAS_ESPERADAS),),
        ),
        _huella_pares(
            cursor,
            """
            SELECT d.empresa_id, d.documento_id, d.titulo, d.version, d.categoria,
                   d.formato, d.ruta, d.origen, d.sha256, d.numero_paginas, d.created_at
            FROM public.documentos AS d
            WHERE NOT EXISTS (
                SELECT 1
                FROM (VALUES {marcadores}) AS esperado(empresa_id, documento_id)
                WHERE d.empresa_id = esperado.empresa_id
                  AND d.documento_id = esperado.documento_id
            )
            ORDER BY d.empresa_id, d.documento_id
            """,
            pares,
        ),
        _huella_pares(
            cursor,
            """
            SELECT f.id, f.chunk_id, f.empresa_id, f.documento_id, f.seccion,
                   f.numero_seccion, f.numero_fragmento, f.pagina_inicio, f.pagina_fin,
                   f.texto, f.texto_embedding, f.tokens_texto, f.tokens_embedding,
                   f.tokens_solapamiento, f.embedding::text, f.created_at
            FROM public.fragmentos AS f
            WHERE NOT EXISTS (
                SELECT 1
                FROM (VALUES {marcadores}) AS esperado(empresa_id, documento_id)
                WHERE f.empresa_id = esperado.empresa_id
                  AND f.documento_id = esperado.documento_id
            )
            ORDER BY f.id
            """,
            pares,
        ),
    )


def _huella_pares(
    cursor: psycopg.Cursor[tuple[Any, ...]],
    plantilla: str,
    pares: tuple[tuple[int, str], ...],
) -> str:
    marcadores, parametros = _marcadores_pares(pares)
    return _huella_consulta(cursor, plantilla.format(marcadores=marcadores), parametros)


def _huella_consulta(
    cursor: psycopg.Cursor[tuple[Any, ...]],
    consulta: str,
    parametros: Sequence[Any],
) -> str:
    cursor.execute(consulta, parametros)
    return huella_filas(cursor.fetchall())


def huella_filas(filas: Sequence[tuple[Any, ...]]) -> str:
    """Huella determinista del contenido completo, no solo del recuento."""
    lineas = [f"{len(filas)}"]
    lineas.extend(repr(tuple(fila)) for fila in filas)
    return hashlib.sha256("\n".join(lineas).encode("utf-8")).hexdigest()


def _verificar_antes_de_confirmar(
    cursor: psycopg.Cursor[tuple[Any, ...]],
    preparado: ConjuntoPreparado,
    cuentas: CuentasIngesta,
    ajenos_antes: tuple[str, str, str],
    estado_contrato: _EstadoContrato,
) -> None:
    _verificar_contrato(cursor, preparado.contrato, estado_contrato)
    if _huellas_ajenas(cursor, preparado.pares) != ajenos_antes:
        raise IngestaError("La ingesta modificó empresas, documentos o fragmentos ajenos.")
    documentos = _documentos_procesados(cursor, preparado.pares)
    fragmentos = _fragmentos_procesados(cursor, preparado.pares)
    if len(documentos) != len(preparado.documentos):
        raise IngestaError("El número de documentos almacenados no coincide.")
    if len(fragmentos) != len(preparado.filas):
        raise IngestaError("El número de fragmentos almacenados no coincide.")
    por_documento = {
        (int(fila[0]), str(fila[1])): fila for fila in documentos
    }
    for esperado in preparado.documentos:
        actual = por_documento.get((esperado.empresa_id, esperado.documento_id))
        if actual is None or not _documento_igual(actual, esperado):
            raise IngestaError(f"El documento {esperado.documento_id} no quedó sincronizado.")
    por_chunk = {str(fila[1]): fila for fila in fragmentos}
    if len(por_chunk) != len(fragmentos):
        raise IngestaError("Hay chunk_id duplicados después de sincronizar.")
    identificadores: list[int] = []
    for esperado in preparado.filas:
        actual = por_chunk.get(esperado.chunk_id)
        if actual is None or not _fragmento_igual(actual, esperado):
            raise IngestaError(f"El fragmento {esperado.chunk_id} no quedó sincronizado.")
        if not embeddings_equivalentes(actual[14], esperado.embedding):
            raise IngestaError(f"El embedding de {esperado.chunk_id} no coincide.")
        identificadores.append(int(actual[0]))
    if len(set(identificadores)) != len(identificadores):
        raise IngestaError("Hay identificadores internos de fragmento duplicados.")
    if (
        cuentas.documentos_insertados
        + cuentas.documentos_actualizados
        + cuentas.documentos_conservados
        != len(preparado.documentos)
        or cuentas.fragmentos_insertados
        + cuentas.fragmentos_actualizados
        + cuentas.fragmentos_conservados
        != len(preparado.filas)
    ):
        raise IngestaError("Las cuentas de sincronización no cuadran con el corpus.")
    cursor.execute(
        """
        SELECT COUNT(*)
        FROM (
            SELECT chunk_id
            FROM public.fragmentos
            GROUP BY chunk_id
            HAVING COUNT(*) > 1
        ) AS duplicados
        """
    )
    duplicados = cursor.fetchone()
    if duplicados is None or int(duplicados[0]) != 0:
        raise IngestaError("La tabla fragmentos contiene chunk_id duplicados.")


def _verificar_contrato(
    cursor: psycopg.Cursor[tuple[Any, ...]],
    contrato: ContratoVectorial,
    estado: _EstadoContrato,
) -> None:
    """Confirma el singleton sin reescribirlo ni atribuir vectores ajenos."""
    cursor.execute(
        """
        SELECT id, modelo, revision, dimensiones, longitud_maxima,
               tipo_datos, normalizacion, created_at
        FROM public.contrato_vectorial
        ORDER BY id
        """
    )
    filas = cursor.fetchall()
    if len(filas) != 1 or int(filas[0][0]) != 1:
        raise IngestaError("El contrato vectorial persistido no es el singleton id = 1.")
    fila = filas[0]
    if (
        str(fila[1]) != contrato.modelo
        or str(fila[2]) != contrato.revision
        or int(fila[3]) != contrato.dimensiones
        or int(fila[4]) != contrato.longitud_maxima
        or str(fila[5]) != contrato.tipo_datos
        or str(fila[6]) != contrato.normalizacion
        or fila[7] != estado.created_at
        or estado.accion not in {"registrado", "conservado"}
    ):
        raise IngestaError(
            "El contrato vectorial cambió durante la transacción o no coincide."
        )


def _marcadores_pares(pares: tuple[tuple[int, str], ...]) -> tuple[str, list[Any]]:
    if not pares:
        raise IngestaError("La sincronización exige al menos un documento concreto.")
    marcadores = ", ".join(["(%s::integer, %s::text)"] * len(pares))
    parametros: list[Any] = []
    for empresa_id, documento_id in pares:
        parametros.extend((empresa_id, documento_id))
    return marcadores, parametros


def _resumen(
    preparado: ConjuntoPreparado,
    cuentas: CuentasIngesta,
    duracion: float,
) -> ResumenIngesta:
    por_empresa = {empresa_id: 0 for empresa_id in EMPRESAS_ESPERADAS}
    for fila in preparado.filas:
        por_empresa[fila.empresa_id] += 1
    return ResumenIngesta(
        empresas=len(EMPRESAS_ESPERADAS),
        documentos=len(preparado.documentos),
        documentos_insertados=cuentas.documentos_insertados,
        documentos_actualizados=cuentas.documentos_actualizados,
        documentos_conservados=cuentas.documentos_conservados,
        fragmentos_generados=len(preparado.filas),
        fragmentos_insertados=cuentas.fragmentos_insertados,
        fragmentos_actualizados=cuentas.fragmentos_actualizados,
        fragmentos_eliminados=cuentas.fragmentos_eliminados,
        fragmentos_conservados=cuentas.fragmentos_conservados,
        embeddings=len(preparado.filas),
        dimensiones=preparado.contrato.dimensiones,
        modelo=preparado.contrato.modelo,
        revision=preparado.contrato.revision,
        accion_contrato=cuentas.accion_contrato,
        fragmentos_por_empresa=tuple(
            (empresa_id, EMPRESAS_ESPERADAS[empresa_id], por_empresa[empresa_id])
            for empresa_id in EMPRESAS_ESPERADAS
        ),
        total_fragmentos=len(preparado.filas),
        duracion_segundos=duracion,
        resultado_transaccion="confirmada",
    )


def _mostrar_resumen(resumen: ResumenIngesta) -> None:
    print(f"Número de empresas procesadas: {resumen.empresas}")
    print(f"Número de documentos procesados: {resumen.documentos}")
    print(
        "Documentos insertados/actualizados/conservados: "
        f"{resumen.documentos_insertados}/"
        f"{resumen.documentos_actualizados}/"
        f"{resumen.documentos_conservados}"
    )
    print(f"Número de fragmentos generados: {resumen.fragmentos_generados}")
    print(
        "Fragmentos insertados/actualizados/eliminados/conservados: "
        f"{resumen.fragmentos_insertados}/"
        f"{resumen.fragmentos_actualizados}/"
        f"{resumen.fragmentos_eliminados}/"
        f"{resumen.fragmentos_conservados}"
    )
    print(f"Número de embeddings generados: {resumen.embeddings}")
    print(f"Dimensiones de los embeddings: {resumen.dimensiones}")
    print(f"Modelo: {resumen.modelo}")
    print(f"Revisión: {resumen.revision}")
    print(f"Contrato vectorial: {resumen.accion_contrato}")
    print("Número de fragmentos almacenados por empresa:")
    for empresa_id, nombre, cantidad in resumen.fragmentos_por_empresa:
        print(f"  {empresa_id} ({nombre}): {cantidad}")
    print(f"Número total de fragmentos del corpus: {resumen.total_fragmentos}")
    print(f"Resultado de la transacción: {resumen.resultado_transaccion}")
    print(f"Tiempo total de ejecución: {resumen.duracion_segundos:.3f} s")


def _mensaje_sin_secreto(exc: BaseException) -> str:
    """Resume el fallo sin representar credenciales ni la cadena de conexión."""
    if isinstance(exc, IngestaError):
        return str(exc)
    return (
        f"{type(exc).__name__}: fallo durante la ingesta. "
        "No se muestran detalles para evitar revelar información sensible."
    )


if __name__ == "__main__":
    main()
