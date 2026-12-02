"""Pruebas de aislamiento RLS y de privilegios de los tres roles de empresa.

Las comprobaciones que necesitan filas siembran datos sintéticos con el rol
administrador, porque los roles de empresa no pueden escribir, y los borran al
terminar. No dependen de un corpus previo.

Ninguna escritura se intenta si la conexión no es rag_corrective en
127.0.0.1:5435. También se rechazan rag_multitenant, rag_chatbot y los puertos
5433 y 5434. No hay fallback. La ejecución real queda pendiente de
autorización: importar este módulo no abre PostgreSQL.

Las fixtures no modifican secuencias: usan identificadores explícitos y
comprueban que last_value e is_called permanecen iguales. Deben ejecutarse sin
ingestas ni otras sesiones administrativas concurrentes. El candado de sesión
no impide que otro proceso consuma nextval. Una interrupción abrupta del
intérprete puede dejar filas sintéticas ya confirmadas; el candado de esa
sesión se libera al cerrarse la conexión, no antes.
"""

from __future__ import annotations

import hashlib
import re
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import psycopg
import pytest

_RAIZ = Path(__file__).resolve().parents[1]
if str(_RAIZ) not in sys.path:
    sys.path.insert(0, str(_RAIZ))

from src.config import (  # noqa: E402
    BASE_DATOS_ESPERADA,
    BASES_DATOS_PROHIBIDAS,
    HOST_ESPERADO,
    PUERTO_ESPERADO,
    PUERTOS_PROHIBIDOS,
    USUARIO_ADMIN,
    ConfiguracionError,
    ROLES_POR_EMPRESA,
    ids_empresa,
    rol_de_empresa,
)
from src.database import conectar_admin, conectar_empresa, conexion_empresa  # noqa: E402

EMPRESAS = tuple(ids_empresa())
PRIVILEGIOS_DENEGADOS = ("INSERT", "UPDATE", "DELETE", "TRUNCATE", "TRIGGER")
ROLES_AJENOS = (
    (1, "rag_empresa_2"),
    (1, "rag_empresa_3"),
    (1, "rag_admin"),
    (2, "rag_empresa_1"),
    (2, "rag_empresa_3"),
    (2, "rag_admin"),
    (3, "rag_empresa_1"),
    (3, "rag_empresa_2"),
    (3, "rag_admin"),
)
CONSULTAS_AJENAS = tuple(
    (solicitante, ajena)
    for solicitante in EMPRESAS
    for ajena in EMPRESAS
    if solicitante != ajena
)
IDENTIFICADORES_DESCONOCIDOS = (
    0,
    4,
    -1,
    99,
    True,
    False,
    None,
    "1",
    1.0,
    2.5,
)
# Candado de sesión para serializar fixtures. No modifica ninguna secuencia.
CANDADO_FIXTURE = 651010
DIMENSION_VECTOR = 384
_ID_BIGINT_MAX = 9223372036854775807
_SECUENCIA = re.compile(r"public\.[A-Za-z_][A-Za-z0-9_]*")
VECTOR_SINTETICO_SQL = "(ARRAY[1::real] || array_fill(0::real, ARRAY[383]))::vector"
# WHERE false no inserta filas si el privilegio estuviera concedido por error.
SENTENCIAS_ESCRITURA = {
    "INSERT": (
        "INSERT INTO public.fragmentos ("
        "chunk_id, empresa_id, documento_id, numero_seccion, numero_fragmento, "
        "texto, texto_embedding, tokens_texto, tokens_embedding, "
        "tokens_solapamiento, embedding"
        ") "
        "SELECT chunk_id, empresa_id, documento_id, numero_seccion, "
        "numero_fragmento, texto, texto_embedding, tokens_texto, "
        "tokens_embedding, tokens_solapamiento, embedding "
        "FROM public.fragmentos WHERE false"
    ),
    "UPDATE": "UPDATE public.fragmentos SET texto = texto WHERE false",
    "DELETE": "DELETE FROM public.fragmentos WHERE false",
    "TRUNCATE": "TRUNCATE TABLE public.fragmentos",
}
SENTENCIAS_DOCUMENTOS = {
    "INSERT": (
        "INSERT INTO public.documentos ("
        "empresa_id, documento_id, titulo, version, categoria, formato, "
        "ruta, origen, sha256"
        ") "
        "SELECT empresa_id, documento_id, titulo, version, categoria, formato, "
        "ruta, origen, sha256 "
        "FROM public.documentos WHERE false"
    ),
    "UPDATE": "UPDATE public.documentos SET titulo = titulo WHERE false",
    "DELETE": "DELETE FROM public.documentos WHERE false",
    "TRUNCATE": "TRUNCATE TABLE public.documentos",
}
SENTENCIAS_CONTRATO = {
    "INSERT": (
        "INSERT INTO public.contrato_vectorial ("
        "id, modelo, revision, dimensiones, longitud_maxima, tipo_datos, "
        "normalizacion"
        ") "
        "SELECT id, modelo, revision, dimensiones, longitud_maxima, "
        "tipo_datos, normalizacion "
        "FROM public.contrato_vectorial WHERE false"
    ),
    "UPDATE": "UPDATE public.contrato_vectorial SET modelo = modelo WHERE false",
    "DELETE": "DELETE FROM public.contrato_vectorial WHERE false",
    "TRUNCATE": "TRUNCATE TABLE public.contrato_vectorial",
}


class _Info:
    def __init__(self, port: int, dbname: str, host: str, user: str) -> None:
        self.port = port
        self.dbname = dbname
        self.host = host
        self.user = user


class _CursorFalso:
    def __init__(self, fila: tuple[object, ...]) -> None:
        self.fila = fila
        self.consultas: list[str] = []

    def __enter__(self) -> "_CursorFalso":
        return self

    def __exit__(self, *_args: object) -> bool:
        return False

    def execute(self, consulta: str, _parametros: object = None) -> None:
        self.consultas.append(consulta)

    def fetchone(self) -> tuple[object, ...]:
        return self.fila


class _ConexionFalsa:
    def __init__(self, info: _Info, fila: tuple[object, ...]) -> None:
        self.info = info
        self.cursor_obj = _CursorFalso(fila)
        self.rolled = False
        self.closed = 0

    def cursor(self) -> _CursorFalso:
        return self.cursor_obj

    def rollback(self) -> None:
        self.rolled = True


def test_constantes_de_aislamiento() -> None:
    """Fija el contrato de tres empresas antes de consultar PostgreSQL."""
    assert EMPRESAS == (1, 2, 3)
    assert ROLES_POR_EMPRESA[1] == "rag_empresa_1"
    assert ROLES_POR_EMPRESA[2] == "rag_empresa_2"
    assert ROLES_POR_EMPRESA[3] == "rag_empresa_3"
    assert BASE_DATOS_ESPERADA == "rag_corrective"
    assert PUERTO_ESPERADO == 5435
    assert BASES_DATOS_PROHIBIDAS == frozenset({"rag_multitenant", "rag_chatbot"})
    assert PUERTOS_PROHIBIDOS == frozenset({5433, 5434})


def test_las_sentencias_no_usan_la_columna_documento() -> None:
    """La columna antigua no puede reaparecer en las sentencias de rechazo."""
    texto = "\n".join(
        (
            *SENTENCIAS_ESCRITURA.values(),
            *SENTENCIAS_DOCUMENTOS.values(),
            *SENTENCIAS_CONTRATO.values(),
        )
    )
    assert re.search(r"\bdocumento\b", texto) is None
    assert "documento_id" in texto
    assert "public.fragmentos" in texto
    assert "public.documentos" in texto
    assert "public.contrato_vectorial" in texto


def test_la_fixture_comprueba_s10_antes_de_insertar() -> None:
    """La guarda es estática: no sustituye la comprobación al ejecutar."""
    fuente = Path(__file__).read_text(encoding="utf-8")
    funcion = fuente.split("\ndef _sembrar(", 1)[1].split("\ndef ", 1)[0]
    assert funcion.index("_exigir_s10") < funcion.index("INSERT INTO public.documentos")
    assert "rag_multitenant" not in funcion
    assert "rag_chatbot" not in funcion
    assert "5433" not in funcion
    assert "5434" not in funcion
    guarda = _cuerpo("_exigir_s10")
    assert "BASES_DATOS_PROHIBIDAS" in guarda
    assert "PUERTOS_PROHIBIDOS" in guarda
    assert "session_user" in guarda


@pytest.mark.parametrize(
    ("puerto", "base"),
    [
        (5433, "rag_multitenant"),
        (5434, "rag_chatbot"),
        (5435, "rag_chatbot"),
        (5433, "rag_corrective"),
    ],
)
def test_la_guarda_rechaza_instancias_anteriores_sin_operar(puerto: int, base: str) -> None:
    """Puerto o base anteriores no llegan a ejecutar SQL."""
    conexion = _ConexionFalsa(
        _Info(puerto, base, HOST_ESPERADO, USUARIO_ADMIN),
        (base, USUARIO_ADMIN),
    )
    with pytest.raises(AssertionError, match="rag_corrective"):
        _exigir_s10(conexion, usuario=USUARIO_ADMIN)
    assert conexion.rolled is True
    assert conexion.cursor_obj.consultas == []


def test_la_guarda_rechaza_una_sesion_distinta_de_s10() -> None:
    """La identidad del cliente no basta si la sesión está en otra base."""
    conexion = _ConexionFalsa(
        _Info(PUERTO_ESPERADO, BASE_DATOS_ESPERADA, HOST_ESPERADO, USUARIO_ADMIN),
        ("rag_chatbot", USUARIO_ADMIN, USUARIO_ADMIN),
    )
    with pytest.raises(AssertionError, match="rag_corrective"):
        _exigir_s10(conexion, usuario=USUARIO_ADMIN)
    assert any("session_user" in consulta for consulta in conexion.cursor_obj.consultas)
    assert conexion.rolled is True


def test_la_guarda_rechaza_session_user_distinto() -> None:
    """SET ROLE no basta: la sesión de inicio también debe ser el rol esperado."""
    conexion = _ConexionFalsa(
        _Info(PUERTO_ESPERADO, BASE_DATOS_ESPERADA, HOST_ESPERADO, USUARIO_ADMIN),
        (BASE_DATOS_ESPERADA, USUARIO_ADMIN, "rag_empresa_1"),
    )
    with pytest.raises(AssertionError, match="rag_corrective"):
        _exigir_s10(conexion, usuario=USUARIO_ADMIN)
    assert conexion.rolled is True


def test_la_guarda_acepta_la_identidad_s10() -> None:
    """Una sesión sintética de S10 no se revierte ni se confunde con S9."""
    conexion = _ConexionFalsa(
        _Info(PUERTO_ESPERADO, BASE_DATOS_ESPERADA, HOST_ESPERADO, "rag_empresa_1"),
        (BASE_DATOS_ESPERADA, "rag_empresa_1", "rag_empresa_1"),
    )
    _exigir_s10(conexion, usuario="rag_empresa_1")
    assert conexion.rolled is False


@pytest.mark.parametrize("empresa_id", EMPRESAS)
def test_usuario_efectivo_coincide_con_el_rol(empresa_id: int) -> None:
    """current_user debe ser el rol RLS de esa empresa, nunca el administrador."""
    usuario, sesion, base_datos = _fila(
        empresa_id,
        "SELECT current_user, session_user, current_database()",
    )
    assert usuario == rol_de_empresa(empresa_id)
    assert sesion == usuario
    assert usuario != USUARIO_ADMIN
    assert base_datos == BASE_DATOS_ESPERADA


@pytest.mark.parametrize("empresa_id", EMPRESAS)
def test_solo_ve_los_fragmentos_de_su_empresa(
    empresa_id: int,
    datos_controlados: str,
) -> None:
    """RLS debe mostrar la fila sembrada y ninguna de otra empresa.

    No exige los 12 fragmentos de S9 ni un corpus previo. Si ya hay ingesta,
    todas las filas visibles deben seguir perteneciendo a la empresa conectada.
    """
    propio = f"{datos_controlados}-{empresa_id}"
    total_propio, ajenos, marcadores_ajenos, empresas_visibles = _fila(
        empresa_id,
        """
        SELECT
            COUNT(*) FILTER (WHERE documento_id = %s)::int,
            COUNT(*) FILTER (WHERE empresa_id <> %s)::int,
            COUNT(*) FILTER (
                WHERE documento_id LIKE 'sec10-%%' AND documento_id <> %s
            )::int,
            COUNT(DISTINCT empresa_id)::int
        FROM public.fragmentos
        """,
        (propio, empresa_id, propio),
    )
    assert total_propio == 1
    assert ajenos == 0
    assert marcadores_ajenos == 0
    assert empresas_visibles == 1


@pytest.mark.parametrize("empresa_id", EMPRESAS)
def test_solo_ve_los_documentos_de_su_empresa(
    empresa_id: int,
    datos_controlados: str,
) -> None:
    """El aislamiento documental usa la clave compuesta, no la columna antigua."""
    propio = f"{datos_controlados}-{empresa_id}"
    total_propio, ajenos = _fila(
        empresa_id,
        """
        SELECT
            COUNT(*) FILTER (WHERE documento_id = %s)::int,
            COUNT(*) FILTER (WHERE empresa_id <> %s)::int
        FROM public.documentos
        """,
        (propio, empresa_id),
    )
    assert total_propio == 1
    assert ajenos == 0


@pytest.mark.parametrize("empresa_id", EMPRESAS)
def test_no_ve_documentos_ajenos_sin_where(
    empresa_id: int,
    datos_controlados: str,
) -> None:
    """Los identificadores sembrados de otras empresas no aparecen ni sin filtro."""
    for ajena in EMPRESAS:
        if ajena == empresa_id:
            continue
        identificador = f"{datos_controlados}-{ajena}"
        for tabla in ("public.fragmentos", "public.documentos"):
            visibles = _fila(
                empresa_id,
                f"SELECT COUNT(*)::int FROM {tabla} WHERE documento_id = %s",
                (identificador,),
            )[0]
            assert visibles == 0


@pytest.mark.parametrize(("solicitante", "ajena"), CONSULTAS_AJENAS)
def test_consulta_explicita_a_otra_empresa_devuelve_cero(
    solicitante: int,
    ajena: int,
    datos_controlados: str,
) -> None:
    """Un WHERE hacia otra empresa no abre una excepción de la política RLS."""
    del datos_controlados
    for tabla in ("public.fragmentos", "public.documentos"):
        visibles = _fila(
            solicitante,
            f"SELECT COUNT(*)::int FROM {tabla} WHERE empresa_id = %s",
            (ajena,),
        )[0]
        assert visibles == 0


@pytest.mark.parametrize("empresa_id", EMPRESAS)
def test_rls_esta_habilitado_y_forzado(empresa_id: int) -> None:
    """Cada rol debe observar RLS activo y forzado en fragmentos."""
    habilitado, forzado = _fila(
        empresa_id,
        """
        SELECT relrowsecurity, relforcerowsecurity
        FROM pg_class
        WHERE oid = 'public.fragmentos'::regclass
        """,
    )
    assert habilitado is True
    assert forzado is True


@pytest.mark.parametrize("empresa_id", EMPRESAS)
def test_rls_documental_esta_habilitado_y_forzado(empresa_id: int) -> None:
    """documentos tiene la misma protección que fragmentos."""
    habilitado, forzado = _fila(
        empresa_id,
        """
        SELECT relrowsecurity, relforcerowsecurity
        FROM pg_class
        WHERE oid = 'public.documentos'::regclass
        """,
    )
    assert habilitado is True
    assert forzado is True


@pytest.mark.parametrize("empresa_id", EMPRESAS)
def test_contrato_vectorial_no_tiene_rls_y_coincide_si_existe(empresa_id: int) -> None:
    """El singleton es global y legible, pero no se le atribuye una fila ausente.

    Antes de la ingesta puede haber cero filas. Si hay una, debe ser la identidad
    del modelo usado por la ingesta. No carga el modelo para comprobarlo.
    """
    from src.embeddings import (
        EMBEDDING_DIM,
        LONGITUD_MAXIMA_EFECTIVA,
        MODEL_NAME,
        MODEL_REVISION,
    )

    habilitado, forzado, politicas = _fila(
        empresa_id,
        """
        SELECT
            c.relrowsecurity,
            c.relforcerowsecurity,
            (SELECT COUNT(*)::int FROM pg_policy WHERE polrelid = c.oid)
        FROM pg_class AS c
        WHERE c.oid = 'public.contrato_vectorial'::regclass
        """,
    )
    assert habilitado is False
    assert forzado is False
    assert politicas == 0
    total = _fila(empresa_id, "SELECT COUNT(*)::int FROM public.contrato_vectorial")[0]
    assert total in (0, 1)
    if total == 1:
        fila = _fila(
            empresa_id,
            """
            SELECT id, modelo, revision, dimensiones, longitud_maxima,
                   tipo_datos, normalizacion
            FROM public.contrato_vectorial
            """,
        )
        assert fila == (
            1,
            MODEL_NAME,
            MODEL_REVISION,
            EMBEDDING_DIM,
            LONGITUD_MAXIMA_EFECTIVA,
            "float32",
            "l2",
        )


@pytest.mark.parametrize("empresa_id", EMPRESAS)
def test_rol_no_es_superusuario_ni_omite_rls(empresa_id: int) -> None:
    """El rol efectivo no puede saltarse RLS ni heredar privilegios ajenos."""
    superusuario, omite_rls, hereda, crea_roles, crea_bases = _fila(
        empresa_id,
        """
        SELECT rolsuper, rolbypassrls, rolinherit, rolcreaterole, rolcreatedb
        FROM pg_roles
        WHERE rolname = current_user
        """,
    )
    assert superusuario is False
    assert omite_rls is False
    assert hereda is False
    assert crea_roles is False
    assert crea_bases is False


@pytest.mark.parametrize("empresa_id", EMPRESAS)
def test_rol_no_tiene_membresias(empresa_id: int) -> None:
    """Sin membresías en ninguna dirección no puede heredar ni adoptar otro rol."""
    membresias = _fila(
        empresa_id,
        """
        SELECT COUNT(*)::int
        FROM pg_auth_members
        WHERE member = (SELECT oid FROM pg_roles WHERE rolname = current_user)
           OR roleid = (SELECT oid FROM pg_roles WHERE rolname = current_user)
        """,
    )[0]
    assert membresias == 0


@pytest.mark.parametrize(("empresa_id", "rol_ajeno"), ROLES_AJENOS)
def test_no_puede_adoptar_otro_rol(empresa_id: int, rol_ajeno: str) -> None:
    """SET ROLE hacia otra empresa o el administrador debe ser denegado."""
    assert rol_ajeno in {"rag_admin", "rag_empresa_1", "rag_empresa_2", "rag_empresa_3"}
    with conexion_empresa(empresa_id) as conexion:
        _exigir_s10(conexion, usuario=rol_de_empresa(empresa_id))
        conexion.rollback()
        try:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with conexion.cursor() as cursor:
                    cursor.execute(
                        psycopg.sql.SQL("SET ROLE {}").format(
                            psycopg.sql.Identifier(rol_ajeno)
                        )
                    )
        finally:
            conexion.rollback()


@pytest.mark.parametrize("empresa_id", EMPRESAS)
def test_select_habilitado_y_es_el_unico_privilegio(empresa_id: int) -> None:
    """El rol solo puede leer fragmentos; no conserva concesiones amplias."""
    _exigir_privilegio_exclusivo(empresa_id, "fragmentos")


@pytest.mark.parametrize("empresa_id", EMPRESAS)
@pytest.mark.parametrize("tabla", ("documentos", "contrato_vectorial"))
def test_documentos_y_contrato_solo_permiten_select(empresa_id: int, tabla: str) -> None:
    """Las tablas nuevas no abren un privilegio distinto del de fragmentos."""
    _exigir_privilegio_exclusivo(empresa_id, tabla)


@pytest.mark.parametrize("empresa_id", EMPRESAS)
def test_no_puede_leer_ni_escribir_empresas(empresa_id: int) -> None:
    """empresas permanece cerrada para los roles de inquilino."""
    concedido = _fila(
        empresa_id,
        """
        SELECT has_table_privilege(
            current_user,
            'public.empresas',
            'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
        )
        """,
    )[0]
    assert concedido is False


@pytest.mark.parametrize("empresa_id", EMPRESAS)
@pytest.mark.parametrize("privilegio", PRIVILEGIOS_DENEGADOS)
def test_privilegio_de_escritura_denegado(empresa_id: int, privilegio: str) -> None:
    """INSERT, UPDATE, DELETE, TRUNCATE y TRIGGER no están concedidos."""
    concedido = _fila(
        empresa_id,
        "SELECT has_table_privilege(current_user, 'public.fragmentos', %s)",
        (privilegio,),
    )[0]
    assert concedido is False


@pytest.mark.parametrize("empresa_id", EMPRESAS)
@pytest.mark.parametrize("tabla", ("public.documentos", "public.contrato_vectorial"))
@pytest.mark.parametrize("privilegio", PRIVILEGIOS_DENEGADOS)
def test_privilegio_de_escritura_denegado_en_tablas_nuevas(
    empresa_id: int,
    tabla: str,
    privilegio: str,
) -> None:
    """documentos y el contrato tampoco admiten escritura del inquilino."""
    assert tabla in {"public.documentos", "public.contrato_vectorial"}
    concedido = _fila(
        empresa_id,
        "SELECT has_table_privilege(current_user, %s, %s)",
        (tabla, privilegio),
    )[0]
    assert concedido is False


@pytest.mark.parametrize("empresa_id", EMPRESAS)
@pytest.mark.parametrize("privilegio", tuple(SENTENCIAS_ESCRITURA))
def test_sentencia_de_escritura_es_rechazada(empresa_id: int, privilegio: str) -> None:
    """La ejecución se rechaza y la transacción se revierte sin confirmar datos."""
    _exigir_sentencia_denegada(empresa_id, SENTENCIAS_ESCRITURA[privilegio], privilegio)


@pytest.mark.parametrize("empresa_id", EMPRESAS)
@pytest.mark.parametrize(
    ("tabla", "sentencias"),
    (
        ("documentos", SENTENCIAS_DOCUMENTOS),
        ("contrato", SENTENCIAS_CONTRATO),
    ),
)
@pytest.mark.parametrize("privilegio", ("INSERT", "UPDATE", "DELETE", "TRUNCATE"))
def test_sentencia_de_escritura_es_rechazada_en_tablas_nuevas(
    empresa_id: int,
    tabla: str,
    sentencias: dict[str, str],
    privilegio: str,
) -> None:
    """Una sentencia válida sobre el esquema nuevo sigue estando denegada."""
    del tabla
    _exigir_sentencia_denegada(empresa_id, sentencias[privilegio], privilegio)


def test_el_vector_sintetico_es_unitario_y_no_carga_el_modelo() -> None:
    """El vector de prueba cumple el contrato dimensional sin inferencia."""
    vector = _vector_unitario()
    norma = sum(componente * componente for componente in vector) ** 0.5
    assert len(vector) == DIMENSION_VECTOR
    assert vector[0] == 1.0
    assert vector[1:] == [0.0] * (DIMENSION_VECTOR - 1)
    assert norma == 1.0
    sembrado = _cuerpo("_sembrar")
    assert "VECTOR_SINTETICO_SQL" in sembrado
    assert VECTOR_SINTETICO_SQL == (
        "(ARRAY[1::real] || array_fill(0::real, ARRAY[383]))::vector"
    )
    assert "array_fill(0::real, ARRAY[384])" not in sembrado
    assert "generate_embedding" not in sembrado
    assert "contrato_vectorial" not in sembrado


def test_los_identificadores_explicitos_no_usan_la_secuencia() -> None:
    """Los huecos ocupados se omiten y no se llama a nextval ni a setval."""
    assert _ids_libres(set(), 3, 1) == [1, 2, 3]
    assert _ids_libres({1, 2, 4}, 3, 1) == [3, 5, 6]
    assert _ids_libres({True, 0, -5, 8}, 2, 8) == [9, 10]
    with pytest.raises(AssertionError, match="positivos"):
        _ids_libres(set(), 1, 0)
    with pytest.raises(AssertionError, match="bigint"):
        _ids_libres({_ID_BIGINT_MAX}, 1, _ID_BIGINT_MAX)
    for nombre in ("_sembrar", "_limpiar", "_leer_secuencias", "_datos_controlados"):
        cuerpo = _cuerpo(nombre)
        for prohibido in ("setval", "ALTER SEQUENCE", "RESTART", "nextval"):
            assert prohibido not in cuerpo
    sembrado = _cuerpo("_sembrar")
    assert "INSERT INTO public.fragmentos (" in sembrado
    assert sembrado.index("id,") < sembrado.index("chunk_id")
    assert "INSERT INTO public.empresas (id, nombre)" in sembrado
    assert "last_value, is_called" in _cuerpo("_leer_secuencias")


def test_la_limpieza_es_exacta_y_el_candado_sobrevive_al_commit() -> None:
    """Solo se borran las filas creadas, y el candado espera al COMMIT."""
    limpieza = _cuerpo("_limpiar")
    assert "AND nombre = %s" in limpieza
    assert "documento_id LIKE" not in limpieza
    assert "pg_advisory_unlock" not in limpieza
    assert "setval" not in limpieza
    datos = _cuerpo("_datos_controlados")
    assert datos.index("_limpiar(") < datos.index("_liberar_y_cerrar(")
    liberacion = _cuerpo("_liberar_y_cerrar")
    assert "pg_advisory_unlock" in liberacion
    assert "admin.close()" in liberacion


@pytest.mark.parametrize("empresa_id", IDENTIFICADORES_DESCONOCIDOS)
def test_rechaza_identificador_desconocido(
    monkeypatch: pytest.MonkeyPatch,
    empresa_id: object,
) -> None:
    """Un identificador ajeno al mapa no abre ninguna conexión."""

    def _conectar_prohibido(*args: object, **kwargs: object) -> None:
        raise AssertionError(
            "Un identificador desconocido no debe intentar abrir una conexión."
        )

    monkeypatch.setattr("src.database.psycopg.connect", _conectar_prohibido)
    with pytest.raises(ConfiguracionError):
        rol_de_empresa(empresa_id)  # type: ignore[arg-type]
    with pytest.raises(ConfiguracionError):
        conectar_empresa(empresa_id)  # type: ignore[arg-type]


@pytest.fixture
def datos_controlados() -> Iterator[str]:
    """Siembran un documento y un fragmento por empresa, y los retiran después."""
    with _datos_controlados() as marcador:
        yield marcador


def _exigir_s10(conexion: Any, *, usuario: str) -> None:
    """Aborta antes de leer datos de negocio o escribir si el destino no es S10.

    El puerto publicado no coincide con inet_server_port(): dentro del
    contenedor PostgreSQL escucha en 5432. Se comprueba el puerto del cliente.
    """
    info = conexion.info
    if (
        type(info.port) is not int
        or info.port != PUERTO_ESPERADO
        or info.port in PUERTOS_PROHIBIDOS
        or info.dbname != BASE_DATOS_ESPERADA
        or info.dbname in BASES_DATOS_PROHIBIDAS
        or info.host != HOST_ESPERADO
        or info.user != usuario
    ):
        conexion.rollback()
        raise AssertionError(
            "Se aborta antes de operar: la conexión no es rag_corrective "
            "en 127.0.0.1:5435 o el rol cliente no es el solicitado."
        )
    with conexion.cursor() as cursor:
        cursor.execute("SELECT current_database(), current_user, session_user")
        fila = cursor.fetchone()
    if (
        fila is None
        or len(fila) != 3
        or fila[0] != BASE_DATOS_ESPERADA
        or fila[0] in BASES_DATOS_PROHIBIDAS
        or fila[1] != usuario
        or fila[2] != usuario
    ):
        conexion.rollback()
        raise AssertionError(
            "Se aborta antes de operar: la sesión PostgreSQL no es rag_corrective "
            "o el rol efectivo no es el solicitado."
        )


def _exigir_privilegio_exclusivo(empresa_id: int, tabla: str) -> None:
    assert tabla in {"fragmentos", "documentos", "contrato_vectorial"}
    puede_leer = _fila(
        empresa_id,
        "SELECT has_table_privilege(current_user, %s, 'SELECT')",
        (f"public.{tabla}",),
    )[0]
    privilegios = _filas(
        empresa_id,
        """
        SELECT privilege_type
        FROM information_schema.role_table_grants
        WHERE table_schema = 'public'
          AND table_name = %s
          AND grantee = current_user
        """,
        (tabla,),
    )
    assert puede_leer is True
    assert {fila[0] for fila in privilegios} == {"SELECT"}


def _exigir_sentencia_denegada(empresa_id: int, sql: str, privilegio: str) -> None:
    with conexion_empresa(empresa_id) as conexion:
        _exigir_s10(conexion, usuario=rol_de_empresa(empresa_id))
        conexion.rollback()
        denegada = False
        try:
            with conexion.cursor() as cursor:
                cursor.execute(sql)
        except psycopg.errors.InsufficientPrivilege:
            denegada = True
        finally:
            conexion.rollback()
        assert denegada, f"{privilegio} no fue denegado para la empresa {empresa_id}"


def _fila(empresa_id: int, sql: str, params: tuple[object, ...] = ()) -> tuple[object, ...]:
    filas = _filas(empresa_id, sql, params)
    assert len(filas) == 1
    return filas[0]


def _filas(
    empresa_id: int,
    sql: str,
    params: tuple[object, ...] = (),
) -> list[tuple[object, ...]]:
    """Ejecuta una consulta de solo lectura con el rol exclusivo de la empresa."""
    with conexion_empresa(empresa_id) as conexion:
        _exigir_s10(conexion, usuario=rol_de_empresa(empresa_id))
        conexion.rollback()
        with conexion.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute(sql, params)
            return list(cursor.fetchall())


def _cuerpo(nombre: str) -> str:
    """Devuelve el cuerpo de una función de este módulo, sin ejecutarla."""
    fuente = Path(__file__).read_text(encoding="utf-8")
    marca = f"\ndef {nombre}("
    if marca not in fuente:
        raise AssertionError(f"No se encuentra {nombre}.")
    return fuente.split(marca, 1)[1].split("\ndef ", 1)[0]


def _vector_unitario() -> list[float]:
    """Vector float32 de 384 componentes y norma L2 uno. No carga el modelo."""
    return [1.0, *([0.0] * (DIMENSION_VECTOR - 1))]


def _ids_libres(ocupados: set[object], cantidad: int, inicio: int) -> list[int]:
    """Elige identificadores positivos libres sin consultar ni avanzar secuencias."""
    if type(cantidad) is not int or cantidad < 1 or type(inicio) is not int or inicio < 1:
        raise AssertionError("Los identificadores sintéticos deben ser positivos.")
    ocupados_positivos = {
        item for item in ocupados if type(item) is int and item > 0
    }
    libres: list[int] = []
    candidato = inicio
    while len(libres) < cantidad:
        if candidato > _ID_BIGINT_MAX:
            raise AssertionError("No quedan identificadores bigint libres.")
        if candidato not in ocupados_positivos:
            libres.append(candidato)
        candidato += 1
    return libres


def _nombre_empresa(marcador: str, empresa_id: int) -> str:
    return f"{marcador}-empresa-{empresa_id}"


def _documento_id(marcador: str, empresa_id: int) -> str:
    return f"{marcador}-{empresa_id}"


@contextmanager
def _datos_controlados() -> Iterator[str]:
    """Siembra y limpia sin modificar secuencias.

    El candado permanece hasta después del COMMIT de limpieza. Una
    interrupción abrupta puede dejar filas ya confirmadas; no hay un proceso
    externo que las retire. No debe haber ingestas concurrentes.
    """
    marcador = "sec10-" + uuid.uuid4().hex
    admin = conectar_admin()
    estado: dict[str, Any] = {
        "iniciado": False,
        "bloqueado": False,
        "empresas": [],
        "documentos": [],
        "fragmentos": [],
        "secuencias": None,
    }
    confirmado = False
    try:
        _sembrar(admin, marcador, estado)
        admin.commit()
        confirmado = True
        yield marcador
    finally:
        error: Exception | None = None
        try:
            if estado["iniciado"] and not admin.closed:
                _limpiar(admin, marcador, estado, confirmado)
        except Exception as exc:
            error = exc
        try:
            _liberar_y_cerrar(admin, estado)
        except Exception as cierre:
            if error is None:
                raise
            raise error from cierre
        if error is not None:
            raise error


def _sembrar(admin: Any, marcador: str, estado: dict[str, Any]) -> None:
    """Inserta solo después de identificar S10. No toca filas ajenas al marcador.

    empresas.id es IDENTITY BY DEFAULT y fragmentos.id es BIGSERIAL. El valor
    se indica en la sentencia, así que la secuencia no avanza. Los
    identificadores de empresa son 1, 2 y 3 porque las políticas RLS están
    fijadas a esos valores.
    """
    _exigir_s10(admin, usuario=USUARIO_ADMIN)
    with admin.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_lock(%s)", (CANDADO_FIXTURE,))
        estado["bloqueado"] = True
        estado["secuencias"] = _leer_secuencias(cursor)
        estado["iniciado"] = True
        cursor.execute("SELECT COALESCE(MAX(id), 0) FROM public.fragmentos")
        maximo = cursor.fetchone()
        if maximo is None or type(maximo[0]) is not int or maximo[0] < 0:
            raise AssertionError("No se pudo calcular un identificador de fragmento libre.")
        inicio = maximo[0] + 1
        if inicio > _ID_BIGINT_MAX:
            raise AssertionError("No quedan identificadores bigint libres.")
        cursor.execute(
            "SELECT id FROM public.fragmentos WHERE id >= %s ORDER BY id",
            (inicio,),
        )
        ocupados = {fila[0] for fila in cursor.fetchall()}
        identificadores = _ids_libres(ocupados, len(EMPRESAS), inicio)
        cursor.execute(
            "SELECT id FROM public.fragmentos WHERE id = ANY(%s)",
            (identificadores,),
        )
        if cursor.fetchone() is not None:
            raise AssertionError("Un identificador de fragmento elegido ya existe.")
        for empresa_id, fragmento_id in zip(EMPRESAS, identificadores, strict=True):
            cursor.execute("SELECT 1 FROM public.empresas WHERE id = %s", (empresa_id,))
            if cursor.fetchone() is None:
                nombre = _nombre_empresa(marcador, empresa_id)
                cursor.execute(
                    """
                    INSERT INTO public.empresas (id, nombre)
                    VALUES (%s, %s)
                    """,
                    (empresa_id, nombre),
                )
                if cursor.rowcount != 1:
                    raise AssertionError("No se insertó la empresa sintética esperada.")
                estado["empresas"].append((empresa_id, nombre))
            documento_id = _documento_id(marcador, empresa_id)
            resumen = hashlib.sha256(f"doc:{marcador}:{empresa_id}".encode()).hexdigest()
            cursor.execute(
                """
                INSERT INTO public.documentos (
                    empresa_id, documento_id, titulo, version, categoria,
                    formato, ruta, origen, sha256, numero_paginas
                )
                VALUES (%s, %s, %s, '1', 'aislamiento', 'txt', %s, 'nuevo', %s, NULL)
                """,
                (
                    empresa_id,
                    documento_id,
                    f"Documento sintetico {empresa_id}",
                    f"pruebas/{marcador}/{empresa_id}.txt",
                    resumen,
                ),
            )
            if cursor.rowcount != 1:
                raise AssertionError("No se insertó el documento sintético esperado.")
            estado["documentos"].append((empresa_id, documento_id))
            texto = "Texto sintetico de aislamiento."
            chunk_id = hashlib.sha256(
                f"chunk:{marcador}:{empresa_id}".encode()
            ).hexdigest()
            cursor.execute(
                f"""
                INSERT INTO public.fragmentos (
                    id, chunk_id, empresa_id, documento_id, numero_seccion,
                    numero_fragmento, texto, texto_embedding, tokens_texto,
                    tokens_embedding, tokens_solapamiento, embedding
                )
                VALUES (
                    %s, %s, %s, %s, 1, 1, %s, %s, 4, 4, 0,
                    {VECTOR_SINTETICO_SQL}
                )
                """,
                (
                    fragmento_id,
                    chunk_id,
                    empresa_id,
                    documento_id,
                    texto,
                    texto,
                ),
            )
            if cursor.rowcount != 1:
                raise AssertionError("No se insertó el fragmento sintético esperado.")
            estado["fragmentos"].append((fragmento_id, empresa_id, documento_id, chunk_id))
        _exigir_cantidad(
            cursor,
            "SELECT COUNT(*)::int FROM public.empresas WHERE id = %s AND nombre = %s",
            estado["empresas"],
        )
        _exigir_cantidad(
            cursor,
            "SELECT COUNT(*)::int FROM public.documentos WHERE empresa_id = %s AND documento_id = %s",
            estado["documentos"],
        )
        _exigir_cantidad(
            cursor,
            """
            SELECT COUNT(*)::int
            FROM public.fragmentos
            WHERE id = %s
              AND empresa_id = %s
              AND documento_id = %s
              AND chunk_id = %s
            """,
            estado["fragmentos"],
        )


def _limpiar(
    admin: Any,
    marcador: str,
    estado: dict[str, Any],
    confirmado: bool,
) -> None:
    """Borra solo las filas de esta fixture y comprueba las secuencias.

    El candado no se libera aquí: el llamador lo hace después de este COMMIT.
    Las cantidades incorrectas o una secuencia alterada se informan después de
    confirmar el borrado exacto, para no ocultar el error ni conservar las filas.
    """
    del marcador
    if not confirmado:
        admin.rollback()
    _exigir_s10(admin, usuario=USUARIO_ADMIN)
    with admin.cursor() as cursor:
        fragmentos = _eliminar(
            cursor,
            """
            DELETE FROM public.fragmentos
            WHERE id = %s
              AND empresa_id = %s
              AND documento_id = %s
              AND chunk_id = %s
            RETURNING 1
            """,
            estado["fragmentos"],
        )
        documentos = _eliminar(
            cursor,
            """
            DELETE FROM public.documentos
            WHERE empresa_id = %s
              AND documento_id = %s
            RETURNING 1
            """,
            estado["documentos"],
        )
        empresas = _eliminar(
            cursor,
            """
            DELETE FROM public.empresas
            WHERE id = %s
              AND nombre = %s
            RETURNING 1
            """,
            estado["empresas"],
        )
        posteriores = _leer_secuencias(cursor)
    admin.commit()
    esperados = (
        len(estado["fragmentos"]) if confirmado else 0,
        len(estado["documentos"]) if confirmado else 0,
        len(estado["empresas"]) if confirmado else 0,
    )
    obtenidos = (fragmentos, documentos, empresas)
    if obtenidos != esperados:
        raise AssertionError(
            "La limpieza no eliminó exactamente las filas creadas por la fixture: "
            f"se esperaban {esperados} y se eliminaron {obtenidos}."
        )
    if posteriores != estado["secuencias"]:
        raise AssertionError(
            "La fixture alteró last_value o is_called de empresas o fragmentos. "
            "No se modifica la secuencia; la ejecución no fue exclusiva."
        )


def _exigir_cantidad(cursor: Any, sql: str, filas: list[tuple[object, ...]]) -> None:
    encontradas = 0
    for fila in filas:
        cursor.execute(sql, fila)
        total = cursor.fetchone()
        if total is None or type(total[0]) is not int:
            raise AssertionError("No se pudo contar una fila sintética.")
        encontradas += total[0]
    if encontradas != len(filas):
        raise AssertionError(
            "La siembra no dejó la cantidad de filas esperada: "
            f"{encontradas} de {len(filas)}."
        )


def _eliminar(cursor: Any, sql: str, filas: list[tuple[object, ...]]) -> int:
    eliminadas = 0
    for fila in filas:
        cursor.execute(sql, fila)
        eliminadas += len(cursor.fetchall())
    return eliminadas


def _liberar_y_cerrar(admin: Any, estado: dict[str, Any]) -> None:
    """Libera el candado después de la limpieza y cierra aunque haya errores."""
    error: Exception | None = None
    try:
        if estado["bloqueado"] and not admin.closed:
            admin.rollback()
            with admin.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", (CANDADO_FIXTURE,))
                fila = cursor.fetchone()
            if fila is None or fila[0] is not True:
                raise AssertionError("No se pudo liberar el candado de la fixture.")
    except Exception as exc:
        error = exc
    finally:
        if not admin.closed:
            try:
                admin.rollback()
            finally:
                admin.close()
    if error is not None:
        raise error


def _leer_secuencias(cursor: Any) -> tuple[tuple[str, int, bool], ...]:
    """Lee last_value e is_called sin alterar la secuencia."""
    lecturas: list[tuple[str, int, bool]] = []
    for tabla, columna in (("public.empresas", "id"), ("public.fragmentos", "id")):
        cursor.execute("SELECT pg_get_serial_sequence(%s, %s)", (tabla, columna))
        fila = cursor.fetchone()
        nombre = None if fila is None else fila[0]
        if not isinstance(nombre, str) or _SECUENCIA.fullmatch(nombre) is None:
            raise AssertionError(
                f"No hay una secuencia legible para {tabla}.{columna}. "
                "No se modifica ninguna secuencia."
            )
        esquema, secuencia = nombre.split(".", 1)
        cursor.execute(
            psycopg.sql.SQL("SELECT last_value, is_called FROM {}.{}").format(
                psycopg.sql.Identifier(esquema),
                psycopg.sql.Identifier(secuencia),
            )
        )
        estado = cursor.fetchone()
        if (
            estado is None
            or type(estado[0]) is not int
            or type(estado[1]) is not bool
        ):
            raise AssertionError(
                f"La secuencia {nombre} no tiene un estado comparable. "
                "No se modifica ninguna secuencia."
            )
        lecturas.append((nombre, estado[0], estado[1]))
    return tuple(lecturas)
