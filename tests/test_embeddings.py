"""Pruebas aisladas del contrato vectorial, sin descargar modelos ni conectar."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.embeddings import (  # noqa: E402
    EMBEDDING_DIM,
    LONGITUD_MAXIMA_EFECTIVA,
    MODEL_NAME,
    MODEL_REVISION,
    ContratoVectorial,
    _crear_modelo,
    _longitud_maxima,
    _normalizar_y_validar,
    _rechazar_textos_demasiado_largos,
    contrato_vectorial,
)

_CACHE = (
    Path.home()
    / ".cache/huggingface/hub"
    / "models--sentence-transformers--paraphrase-multilingual-MiniLM-L12-v2"
)


class _Modelo:
    def __init__(self, longitud: int = LONGITUD_MAXIMA_EFECTIVA) -> None:
        self.device = "cpu"
        self.max_seq_length = longitud
        self.tokenizer = _Tokenizador()

    def get_embedding_dimension(self) -> int:
        return EMBEDDING_DIM

    def to(self, _dispositivo: str) -> "_Modelo":
        return self

    def eval(self) -> None:
        return None


class _Tokenizador:
    def num_special_tokens_to_add(self, pair: bool = False) -> int:
        return 2

    def __call__(self, texto: str, **_kwargs: object) -> dict[str, list[int]]:
        return {"input_ids": list(range(len(texto) + 2))}


def test_revision_fijada_disponible_en_la_cache_local() -> None:
    """La revisión fijada debe existir; la caché puede contener otras."""
    snapshot = _CACHE / "snapshots" / MODEL_REVISION
    if not snapshot.exists():
        pytest.skip("La caché local del modelo no está visible para este intérprete.")
    assert snapshot.is_dir()


def test_carga_la_revision_verificada_sin_descargar(monkeypatch: pytest.MonkeyPatch) -> None:
    capturado: dict[str, object] = {}

    def constructor(*args: object, **kwargs: object) -> _Modelo:
        capturado["args"] = args
        capturado["kwargs"] = kwargs
        return _Modelo()

    monkeypatch.setattr("src.embeddings.SentenceTransformer", constructor)
    modelo = _crear_modelo()
    assert modelo.max_seq_length == LONGITUD_MAXIMA_EFECTIVA
    assert capturado["args"] == (MODEL_NAME,)
    kwargs = capturado["kwargs"]
    assert isinstance(kwargs, dict)
    assert kwargs["revision"] == MODEL_REVISION
    assert kwargs["local_files_only"] is True
    assert kwargs["device"] == "cpu"


def test_rechaza_ventana_distinta_de_128(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.embeddings.SentenceTransformer", lambda *_a, **_k: _Modelo(512))
    with pytest.raises(RuntimeError, match="128"):
        _crear_modelo()


def test_no_sustituye_la_ventana_por_max_position_embeddings() -> None:
    modelo = _Modelo(1_000_000)
    modelo.transformers_model = type(  # type: ignore[attr-defined]
        "Transformador",
        (),
        {"config": type("Config", (), {"max_position_embeddings": 128})()},
    )()
    with pytest.raises(RuntimeError, match="max_position_embeddings"):
        _longitud_maxima(modelo)


def test_contrato_vectorial_inmutable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.embeddings._obtener_modelo", lambda: _Modelo())
    contrato = contrato_vectorial()
    assert isinstance(contrato, ContratoVectorial)
    assert contrato.modelo == MODEL_NAME
    assert contrato.revision == MODEL_REVISION
    assert contrato.dimensiones == 384
    assert contrato.longitud_maxima == 128
    assert contrato.tipo_datos == "float32"
    assert contrato.normalizacion == "l2"
    with pytest.raises(AttributeError):
        contrato.revision = "otra"  # type: ignore[misc]


def test_rechaza_texto_que_supera_la_ventana_efectiva() -> None:
    modelo = _Modelo()
    with pytest.raises(ValueError, match="No se trunca"):
        _rechazar_textos_demasiado_largos(modelo, ["x" * 127])


def test_normaliza_y_rechaza_vectores_invalidos() -> None:
    base = np.arange(EMBEDDING_DIM, dtype=np.float32)
    normal = _normalizar_y_validar(base.reshape(1, EMBEDDING_DIM), 1)
    assert normal.dtype == np.float32
    assert normal.shape == (1, EMBEDDING_DIM)
    assert np.allclose(np.linalg.norm(normal, axis=1), 1.0, rtol=0.0, atol=1e-5)
    with pytest.raises(RuntimeError, match="norma nula"):
        _normalizar_y_validar(np.zeros((1, EMBEDDING_DIM)), 1)
    with pytest.raises(RuntimeError, match="no finitos"):
        _normalizar_y_validar(np.full((1, EMBEDDING_DIM), np.nan), 1)
    with pytest.raises(RuntimeError, match="forma"):
        _normalizar_y_validar(np.ones((1, EMBEDDING_DIM - 1)), 1)
