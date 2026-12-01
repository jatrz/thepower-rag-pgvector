"""Doble de lectura documental. No abre PostgreSQL ni devuelve embeddings."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from src.config import BASE_DATOS_ESPERADA, rol_de_empresa
from src.documentos import CONSULTA_IDENTIDAD, CONSULTA_METADATOS


def _compactar(sql: str) -> str:
    return " ".join(sql.split())


_CONSULTAS = {
    _compactar(CONSULTA_IDENTIDAD): "identidad",
    _compactar(CONSULTA_METADATOS): "metadatos",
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
        self._exigir_empresa(params)
        if clave == "metadatos":
            return _metadatos(self.empresa_id, params, self.estado.fila_ajena)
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
