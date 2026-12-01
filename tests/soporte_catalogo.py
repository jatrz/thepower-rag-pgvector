"""Doble de lectura documental. No abre PostgreSQL ni devuelve embeddings."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from src.config import BASE_DATOS_ESPERADA, rol_de_empresa
from src.documentos import (
    CONSULTA_CATEGORIAS,
    CONSULTA_CONTEO_DOCUMENTOS,
    CONSULTA_CONTEO_FRAGMENTOS,
    CONSULTA_CONTRATO,
    CONSULTA_DOCUMENTO,
    CONSULTA_FORMATOS,
    CONSULTA_FRAGMENTOS,
    CONSULTA_IDENTIDAD,
    CONSULTA_LISTADO,
    CONSULTA_METADATOS,
    CONSULTA_TOKENS,
)

CHUNK_ID = "ab" * 32
MODELO_PERSISTIDO = "modelo-persistido-prueba"


def _compactar(sql: str) -> str:
    return " ".join(sql.split())


_CONSULTAS = {
    _compactar(CONSULTA_IDENTIDAD): "identidad",
    _compactar(CONSULTA_LISTADO): "listado",
    _compactar(CONSULTA_DOCUMENTO): "documento",
    _compactar(CONSULTA_FRAGMENTOS): "fragmentos",
    _compactar(CONSULTA_METADATOS): "metadatos",
    _compactar(CONSULTA_CONTEO_DOCUMENTOS): "conteo_documentos",
    _compactar(CONSULTA_CONTEO_FRAGMENTOS): "conteo_fragmentos",
    _compactar(CONSULTA_FORMATOS): "formatos",
    _compactar(CONSULTA_CATEGORIAS): "categorias",
    _compactar(CONSULTA_TOKENS): "tokens",
    _compactar(CONSULTA_CONTRATO): "contrato",
}


class EstadoCatalogo:
    """Catálogo sintético distinto por empresa. No usa cifras del corpus real."""

    def __init__(self) -> None:
        self.consultas: list[str] = []
        self.parametros: list[object] = []
        self.conexiones: list[int] = []
        self.rol_incorrecto = False
        self.fila_ajena = False
        self.error: Exception | None = None


class _Cursor:
    def __init__(self, empresa_id: int, estado: EstadoCatalogo) -> None:
        self.empresa_id = empresa_id
        self.estado = estado
        self._filas: list[tuple[Any, ...]] = []

    def __enter__(self) -> "_Cursor":
        return self

    def __exit__(self, *_args: object) -> bool:
        return False

    def execute(self, sql: str, params: object = None) -> None:
        compacta = _compactar(sql)
        self.estado.consultas.append(compacta)
        self.estado.parametros.append(params)
        if compacta == "SET TRANSACTION READ ONLY":
            self._filas = []
            return
        clave = _CONSULTAS.get(compacta)
        if clave is None:
            raise AssertionError(f"SQL documental no previsto: {compacta}")
        self._filas = self._responder(clave, params)

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._filas[0] if self._filas else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._filas)

    def _responder(self, clave: str, params: object) -> list[tuple[Any, ...]]:
        if clave == "identidad":
            rol = "rag_admin" if self.estado.rol_incorrecto else rol_de_empresa(self.empresa_id)
            return [(rol, BASE_DATOS_ESPERADA)]
        if clave == "contrato":
            return [(1, MODELO_PERSISTIDO, "rev-prueba", 384, 128, "float32", "l2")]
        self._exigir_empresa(params)
        if clave == "listado":
            return _listado(self.empresa_id, self.estado.fila_ajena)
        if clave == "documento":
            return _documento(self.empresa_id, params, self.estado.fila_ajena)
        if clave == "fragmentos":
            return _fragmentos(self.empresa_id, params, self.estado.fila_ajena)
        if clave == "metadatos":
            return _metadatos(self.empresa_id, params, self.estado.fila_ajena)
        if clave == "conteo_documentos":
            return [(len(_listado(self.empresa_id, False)),)]
        if clave == "conteo_fragmentos":
            return [(_fragmentos_visibles(self.empresa_id),)]
        if clave == "formatos":
            return _distribucion(self.empresa_id, "formato")
        if clave == "categorias":
            return _distribucion(self.empresa_id, "categoria")
        if clave == "tokens":
            return [_tokens(self.empresa_id)]
        raise AssertionError(f"Consulta documental no simulada: {clave}")

    def _exigir_empresa(self, params: object) -> None:
        if not isinstance(params, tuple) or not params or params[0] != self.empresa_id:
            raise AssertionError("La consulta documental no está parametrizada con la empresa de la conexión.")


class _Conexion:
    def __init__(self, empresa_id: int, estado: EstadoCatalogo) -> None:
        self.empresa_id = empresa_id
        self.estado = estado
        self.revertida = False

    def rollback(self) -> None:
        self.revertida = True

    def cursor(self) -> _Cursor:
        return _Cursor(self.empresa_id, self.estado)


def instalar(monkeypatch: Any, estado: EstadoCatalogo | None = None) -> EstadoCatalogo:
    """Sustituye la conexión de empresa usada por el módulo documental."""
    vigente = estado or EstadoCatalogo()

    @contextmanager
    def conectar(empresa_id: int) -> Iterator[_Conexion]:
        if vigente.error is not None:
            raise vigente.error
        vigente.conexiones.append(empresa_id)
        yield _Conexion(empresa_id, vigente)

    monkeypatch.setattr("src.documentos.conexion_empresa", conectar)
    return vigente


def _listado(empresa_id: int, ajena: bool) -> list[tuple[Any, ...]]:
    propietario = 2 if ajena and empresa_id == 1 else empresa_id
    if empresa_id == 1:
        return [(propietario, "ha-vacaciones", "Vacaciones", "2024.1", "rrhh", "pdf", "manual", 4, 2)]
    if empresa_id == 2:
        return [(2, "cs-guarderia", "Guarderia", "1", "beneficios", "md", "corpus", None, 1)]
    return []


def _documento(empresa_id: int, params: object, ajena: bool) -> list[tuple[Any, ...]]:
    assert isinstance(params, tuple)
    documento_id = params[1]
    if empresa_id == 1 and documento_id == "ha-vacaciones":
        propietario = 2 if ajena else 1
        return [(propietario, "ha-vacaciones", "Vacaciones", "2024.1", "rrhh", "pdf", "manual", 4)]
    if empresa_id == 2 and documento_id == "cs-guarderia":
        return [(2, "cs-guarderia", "Guarderia", "1", "beneficios", "md", "corpus", None)]
    return []


def _fragmentos(empresa_id: int, params: object, ajena: bool) -> list[tuple[Any, ...]]:
    assert isinstance(params, tuple)
    documento_id = params[1]
    if empresa_id == 1 and documento_id == "ha-vacaciones":
        propietario = 2 if ajena else 1
        return [
            (propietario, CHUNK_ID, 1, "Derechos", 1, 2, "Texto original uno.", "Contexto uno.", 10, 12, 0),
            (propietario, CHUNK_ID, 2, None, None, None, "Texto original dos.", "Contexto dos.", 8, 9, 1),
        ]
    if empresa_id == 2 and documento_id == "cs-guarderia":
        return [(2, CHUNK_ID, 1, None, None, None, "Ayuda propia.", "Contexto ayuda.", 4, 5, 0)]
    return []


def _fragmentos_visibles(empresa_id: int) -> int:
    if empresa_id == 1:
        return 2
    if empresa_id == 2:
        return 1
    return 0


def _distribucion(empresa_id: int, campo: str) -> list[tuple[Any, ...]]:
    if empresa_id == 1:
        return [("pdf", 1)] if campo == "formato" else [("rrhh", 1)]
    if empresa_id == 2:
        return [("md", 1)] if campo == "formato" else [("beneficios", 1)]
    return []


def _tokens(empresa_id: int) -> tuple[Any, ...]:
    if empresa_id == 1:
        return (8, 10, 9.0, 9, 12, 10.5, 0, 1, 0.5)
    if empresa_id == 2:
        return (4, 4, 4.0, 5, 5, 5.0, 0, 0, 0.0)
    return (None, None, None, None, None, None, None, None, None)


def _metadatos(empresa_id: int, params: object, ajena: bool) -> list[tuple[Any, ...]]:
    assert isinstance(params, tuple) and len(params) == 3
    documentos, numeros = params[1], params[2]
    filas: list[tuple[Any, ...]] = []
    for documento_id, numero in zip(documentos, numeros, strict=True):
        if empresa_id == 1 and documento_id == "ha-vacaciones" and numero in (1, 2):
            propietario = 2 if ajena else 1
            seccion = "Derechos" if numero == 1 else None
            inicio = 1 if numero == 1 else None
            fin = 2 if numero == 1 else None
            filas.append((propietario, documento_id, numero, seccion, inicio, fin, "2024.1", "rrhh", "pdf", 4))
    return filas
