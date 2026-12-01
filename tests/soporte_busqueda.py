"""Doble de conexión para la recuperación normalizada.

No abre PostgreSQL ni carga el modelo. Simula el filtro de empresa y el
singleton del contrato; no valida pgvector ni el ranking real.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from pgvector import Vector

from src.embeddings import ContratoVectorial, MODEL_REVISION

_CAMPOS = (
    "modelo",
    "revision",
    "dimensiones",
    "longitud_maxima",
    "tipo_datos",
    "normalizacion",
)


def contrato_prueba(**cambios: object) -> ContratoVectorial:
    datos: dict[str, object] = {
        "modelo": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        "revision": MODEL_REVISION,
        "dimensiones": 384,
        "longitud_maxima": 128,
        "tipo_datos": "float32",
        "normalizacion": "l2",
    }
    datos.update(cambios)
    return ContratoVectorial(**datos)


def fila_contrato(contrato: ContratoVectorial | None = None) -> tuple[Any, ...]:
    vigente = contrato_prueba() if contrato is None else contrato
    return (
        1,
        vigente.modelo,
        vigente.revision,
        vigente.dimensiones,
        vigente.longitud_maxima,
        vigente.tipo_datos,
        vigente.normalizacion,
    )


def fragmentos_demostracion() -> list[dict[str, Any]]:
    """Filas de las tres empresas. El doble solo debe devolver las de la conexión."""
    return [
        _fragmento(1, "ha-vacaciones", "Política de vacaciones", 1, "Se reconocen 23 dias laborables de vacaciones.", 0.91, 1),
        _fragmento(1, "ha-turnos", "Turnos y horarios", 1, "Los turnos se publican cada semana.", 0.42, 2),
        _fragmento(1, "ha-formacion", "Formación", 1, "La formación es interna.", 0.31, 3),
        _fragmento(2, "cs-vacaciones", "Política de vacaciones", 1, "Se reconocen 22 dias laborables de vacaciones.", 0.84, 4),
        _fragmento(2, "cs-guarderia", "Ayuda para la guardería", 1, "La ayuda para la guarderia es propia de la clínica.", 0.96, 5),
        _fragmento(2, "cs-turnos", "Turnos", 2, "Los turnos de clínica se cubren por equipo.", 0.22, 6),
        _fragmento(3, "rn-vacaciones", "Política de vacaciones", 1, "Se reconocen 25 dias laborables de vacaciones.", 0.83, 7),
        _fragmento(3, "rn-teletrabajo", "Teletrabajo", 1, "El teletrabajo es voluntario.", 0.41, 8),
        _fragmento(3, "rn-formacion", "Formación", 1, "La formación de ruta es interna.", 0.28, 9),
    ]


def _fragmento(
    empresa_id: int,
    documento_id: str,
    titulo: str,
    numero: int,
    texto: str,
    similitud: float,
    identificador: int,
) -> dict[str, Any]:
    return {
        "id": identificador,
        "empresa_id": empresa_id,
        "documento_id": documento_id,
        "titulo": titulo,
        "numero": numero,
        "texto": texto,
        "similitud": similitud,
    }


class EstadoRecuperacion:
    def __init__(self) -> None:
        self.fragmentos = fragmentos_demostracion()
        self.contrato = [fila_contrato()]
        self.contratos_sucesivos: list[list[tuple[Any, ...]]] | None = None
        self.rol_forzado: str | None = None
        self.inyectar_ajeno = False
        self.consultas: list[str] = []
        self.embeddings = 0
        self.conexiones: list[int] = []


class _Cursor:
    def __init__(self, empresa_id: int, estado: EstadoRecuperacion) -> None:
        self.empresa_id = empresa_id
        self.estado = estado
        self._filas: list[tuple[Any, ...]] = []

    def __enter__(self) -> "_Cursor":
        return self

    def __exit__(self, *_args: object) -> bool:
        return False

    def execute(self, consulta: str, parametros: Any = None) -> None:
        compacta = " ".join(consulta.split())
        self.estado.consultas.append(compacta)
        self._filas = self._responder(compacta, parametros)

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._filas[0] if self._filas else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._filas)

    def _responder(self, consulta: str, parametros: Any) -> list[tuple[Any, ...]]:
        if consulta == "SELECT current_user":
            rol = self.estado.rol_forzado or f"rag_empresa_{self.empresa_id}"
            return [(rol,)]
        if consulta.startswith("SET TRANSACTION"):
            return []
        if "FROM public.contrato_vectorial" in consulta:
            return self._contrato()
        if "FROM public.fragmentos" in consulta:
            return self._buscar(consulta, parametros)
        raise AssertionError(f"SQL no previsto en el doble de recuperación: {consulta}")

    def _contrato(self) -> list[tuple[Any, ...]]:
        sucesivos = self.estado.contratos_sucesivos
        if sucesivos:
            return list(sucesivos.pop(0))
        return list(self.estado.contrato)

    def _buscar(self, consulta: str, parametros: Any) -> list[tuple[Any, ...]]:
        if (
            "JOIN public.documentos" not in consulta
            or "f.empresa_id = %s" not in consulta
            or "f.documento_id" not in consulta
            or "d.titulo" not in consulta
            or "f.numero_fragmento" not in consulta
            or "<=> %s" not in consulta
        ):
            raise AssertionError(f"La búsqueda no usa el esquema normalizado: {consulta}")
        if parametros is None or len(parametros) != 4:
            raise AssertionError("La búsqueda debe recibir vector, empresa, vector y límite.")
        _vector, empresa_filtro, _vector_orden, limite = parametros
        if int(empresa_filtro) != self.empresa_id:
            return []
        propias = [
            fila for fila in self.estado.fragmentos if fila["empresa_id"] == self.empresa_id
        ]
        propias.sort(key=lambda fila: (-float(fila["similitud"]), int(fila["id"])))
        resultado = [
            (
                fila["empresa_id"],
                fila["documento_id"],
                fila["titulo"],
                fila["numero"],
                fila["texto"],
                fila["similitud"],
            )
            for fila in propias[: int(limite)]
        ]
        if self.estado.inyectar_ajeno:
            ajena = 1 if self.empresa_id != 1 else 2
            resultado.append((ajena, "doc-ajeno", "Ajeno", 1, "texto ajeno", 0.1))
        return resultado


class _Conexion:
    def __init__(self, empresa_id: int, estado: EstadoRecuperacion) -> None:
        self.empresa_id = empresa_id
        self.estado = estado
        # psycopg usa 0 mientras la conexión admite commit, rollback y close.
        self.closed = 0

    def cursor(self) -> _Cursor:
        return _Cursor(self.empresa_id, self.estado)

    def rollback(self) -> None:
        return None

    def commit(self) -> None:
        return None

    def close(self) -> None:
        self.closed = 1


def instalar(monkeypatch: Any, estado: EstadoRecuperacion | None = None) -> EstadoRecuperacion:
    """Sustituye conexión, contrato y embedding en el módulo de recuperación."""
    vigente = estado or EstadoRecuperacion()

    def conectar(empresa_id: int) -> _Conexion:
        vigente.conexiones.append(empresa_id)
        return _Conexion(empresa_id, vigente)

    def embedding(texto: str) -> np.ndarray:
        vigente.embeddings += 1
        if not isinstance(texto, str) or not texto.strip():
            raise AssertionError("No debe generarse un embedding de una pregunta vacía.")
        base = np.full(384, 0.1, dtype=np.float32)
        return (base / np.linalg.norm(base)).astype(np.float32)

    monkeypatch.setattr("src.database.conectar_empresa", conectar)
    monkeypatch.setattr("src.database.conectar_admin", _admin_prohibido)
    monkeypatch.setattr("src.database.conexion_admin", _admin_prohibido)
    monkeypatch.setattr("src.retrieval.contrato_vectorial", contrato_prueba)
    monkeypatch.setattr("src.retrieval.generate_embedding", embedding)
    return vigente


def vector_pregunta() -> Vector:
    base = np.full(384, 0.1, dtype=np.float32)
    return Vector((base / np.linalg.norm(base)).astype(np.float32))


def _admin_prohibido(*_args: object, **_kwargs: object) -> object:
    raise AssertionError("La recuperación no debe abrir la conexión administrativa.")
