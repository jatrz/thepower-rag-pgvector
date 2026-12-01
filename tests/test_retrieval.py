"""Pruebas de recuperación sobre el esquema normalizado.

El doble simula el filtro de empresa y el contrato vectorial. No abre
PostgreSQL, no valida pgvector y no llama a Gemini. La empresa se pasa de
forma explícita: no se deduce de la pregunta.
"""

from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path

import pytest

_RAIZ = Path(__file__).resolve().parents[1]
if str(_RAIZ) not in sys.path:
    sys.path.insert(0, str(_RAIZ))

from src.config import ConfiguracionError  # noqa: E402
from src.retrieval import (  # noqa: E402
    BUSQUEDAS_DEMOSTRACION,
    CONSULTA_BUSQUEDA,
    CONSULTA_CONTRATO,
    RecuperacionError,
    ResultadoBusqueda,
    buscar,
)
from tests.soporte_busqueda import (  # noqa: E402
    EstadoRecuperacion,
    contrato_prueba,
    fila_contrato,
    instalar,
)

PREGUNTA_VACACIONES = "¿Cuántos días de vacaciones tengo?"
PREGUNTA_GUARDERIA = "¿La empresa me ayuda a pagar la guardería de mi hijo?"
POLITICAS_VACACIONES = (
    (1, "ha-vacaciones", 23),
    (2, "cs-vacaciones", 22),
    (3, "rn-vacaciones", 25),
)
# Cada cantidad debe reconocerse en cifra o en letra, pero siempre unida a los
# días laborables de vacaciones. No basta con que el número aparezca en otra frase.
_FORMAS_DE_DIAS = {
    23: ("23", "veintitres"),
    22: ("22", "veintidos"),
    25: ("25", "veinticinco"),
}
PREGUNTAS_VACIAS = ("", "   ", "\n\t")
EMPRESAS_INVALIDAS = (
    (0, ConfiguracionError),
    (4, ConfiguracionError),
    (-1, ConfiguracionError),
    (99, ConfiguracionError),
    (None, RecuperacionError),
    ("1", RecuperacionError),
    (True, RecuperacionError),
    (1.5, RecuperacionError),
)
TOP_K_INVALIDOS = (0, -1, -5, True, False, None, "3", 1.5, 3.0)


@pytest.fixture(autouse=True)
def recuperacion(monkeypatch: pytest.MonkeyPatch) -> EstadoRecuperacion:
    """Impide abrir PostgreSQL o cargar el modelo durante estas pruebas."""
    return instalar(monkeypatch)


def test_las_busquedas_de_demostracion_cubren_el_contrato() -> None:
    """La suite reutiliza las cinco preguntas ya verificadas manualmente."""
    assert BUSQUEDAS_DEMOSTRACION == (
        (1, PREGUNTA_VACACIONES),
        (2, PREGUNTA_VACACIONES),
        (3, PREGUNTA_VACACIONES),
        (1, PREGUNTA_GUARDERIA),
        (2, PREGUNTA_GUARDERIA),
    )


@pytest.mark.parametrize(("empresa_id", "pregunta"), BUSQUEDAS_DEMOSTRACION)
def test_recupera_tres_fragmentos_de_la_empresa_ordenados(
    empresa_id: int,
    pregunta: str,
) -> None:
    """Cada consulta devuelve tres fragmentos propios, de mayor a menor similitud."""
    resultados = buscar(empresa_id, pregunta)
    assert len(resultados) == 3
    assert all(resultado.empresa_id == empresa_id for resultado in resultados)
    similitudes = [resultado.similitud for resultado in resultados]
    assert similitudes == sorted(similitudes, reverse=True)
    assert all(_finita(similitud) for similitud in similitudes)
    assert all(resultado.numero >= 1 for resultado in resultados)
    assert all(resultado.documento_id and resultado.titulo for resultado in resultados)


@pytest.mark.parametrize(("empresa_id", "documento_id", "dias"), POLITICAS_VACACIONES)
def test_recupera_la_politica_de_vacaciones_de_la_empresa(
    empresa_id: int,
    documento_id: str,
    dias: int,
) -> None:
    """La política recuperada es la de la empresa solicitante, con sus días.

    Acepta la cantidad en cifra o en letra, siempre asociada a los días
    laborables de vacaciones de ese documento.
    """
    resultados = buscar(empresa_id, PREGUNTA_VACACIONES)
    _exigir_aislamiento(empresa_id, resultados)
    propios = [resultado for resultado in resultados if resultado.documento_id == documento_id]
    assert propios, f"No se recuperó {documento_id} para la empresa {empresa_id}"
    assert any(_cantidad_de_vacaciones(resultado.texto, dias) for resultado in propios), (
        f"{documento_id} no asocia {dias} días, en cifra o en letra, "
        "a los días laborables de vacaciones."
    )
    otras = set(_FORMAS_DE_DIAS) - {dias}
    assert not any(
        _cantidad_de_vacaciones(resultado.texto, otra)
        for resultado in propios
        for otra in otras
    ), f"{documento_id} asocia una cantidad de vacaciones de otra empresa."
    documentos_de_vacaciones = {
        resultado.documento_id
        for resultado in resultados
        if resultado.documento_id.endswith("-vacaciones")
    }
    assert documentos_de_vacaciones == {documento_id}


def test_hornos_alba_no_recupera_la_guarderia_de_clinica_sonrisa() -> None:
    """La ayuda de guardería existe solo en Clínica Sonrisa y no debe filtrarse."""
    resultados = buscar(1, PREGUNTA_GUARDERIA)
    _exigir_aislamiento(1, resultados)
    assert resultados
    assert all(resultado.documento_id != "cs-guarderia" for resultado in resultados)
    assert all(not resultado.documento_id.startswith(("cs-", "rn-")) for resultado in resultados)
    for resultado in resultados:
        texto = f"{resultado.titulo}\n{resultado.texto}".lower()
        assert "guarder" not in texto


def test_clinica_sonrisa_recupera_su_ayuda_de_guarderia() -> None:
    """La misma pregunta, con el rol de Clínica Sonrisa, sí alcanza su documento."""
    resultados = buscar(2, PREGUNTA_GUARDERIA)
    _exigir_aislamiento(2, resultados)
    assert any(resultado.documento_id == "cs-guarderia" for resultado in resultados)
    assert all(not resultado.documento_id.startswith(("ha-", "rn-")) for resultado in resultados)


@pytest.mark.parametrize("pregunta", PREGUNTAS_VACIAS)
def test_rechaza_pregunta_vacia(pregunta: str) -> None:
    """Una pregunta vacía no debe generar un embedding ni abrir PostgreSQL."""
    with pytest.raises(RecuperacionError):
        buscar(1, pregunta)


@pytest.mark.parametrize(("empresa_id", "excepcion"), EMPRESAS_INVALIDAS)
def test_rechaza_identificador_invalido(empresa_id: object, excepcion: type[Exception]) -> None:
    """Los identificadores ajenos al mapa o de tipo incorrecto se rechazan."""
    with pytest.raises(excepcion):
        buscar(empresa_id, PREGUNTA_VACACIONES)  # type: ignore[arg-type]


@pytest.mark.parametrize("top_k", TOP_K_INVALIDOS)
def test_rechaza_top_k_incorrecto(top_k: object) -> None:
    """top_k solo es válido cuando es un entero mayor o igual que 1."""
    with pytest.raises(RecuperacionError):
        buscar(1, PREGUNTA_VACACIONES, top_k=top_k)  # type: ignore[arg-type]


def _cantidad_de_vacaciones(texto: str, dias: int) -> bool:
    """Comprueba que la cantidad corresponde a los días laborables de vacaciones."""
    formas = _FORMAS_DE_DIAS[dias]
    normalizado = _sin_acentos(texto).lower()
    alternativas = "|".join(re.escape(forma) for forma in formas)
    patron = re.compile(rf"\b(?:{alternativas})\s+dias\s+laborables\b")
    return patron.search(normalizado) is not None


def _sin_acentos(texto: str) -> str:
    return "".join(
        caracter
        for caracter in unicodedata.normalize("NFD", texto)
        if unicodedata.category(caracter) != "Mn"
    )


def _exigir_aislamiento(empresa_id: int, resultados: list[ResultadoBusqueda]) -> None:
    assert resultados
    assert all(resultado.empresa_id == empresa_id for resultado in resultados)


def _finita(valor: float) -> bool:
    return valor == valor and valor not in {float("inf"), float("-inf")}


def test_la_consulta_usa_el_esquema_normalizado_y_el_contrato(
    recuperacion: EstadoRecuperacion,
) -> None:
    """El doble no valida PostgreSQL: solo exige el SQL y el orden autorizados."""
    buscar(1, PREGUNTA_VACACIONES)
    consulta = " ".join(CONSULTA_BUSQUEDA.split())
    assert "documento," not in consulta
    assert "FROM public.fragmentos AS f" in consulta
    assert "JOIN public.documentos AS d" in consulta
    assert "f.empresa_id = %s" in consulta
    assert "ORDER BY f.embedding <=> %s, f.id" in consulta
    assert "FROM public.contrato_vectorial" in " ".join(CONSULTA_CONTRATO.split())
    assert "d.empresa_id = f.empresa_id" in consulta
    assert "d.documento_id = f.documento_id" in consulta
    assert any("FROM public.contrato_vectorial" in item for item in recuperacion.consultas)
    indice_contrato = next(
        indice
        for indice, item in enumerate(recuperacion.consultas)
        if "contrato_vectorial" in item
    )
    indice_repetible = next(
        indice
        for indice, item in enumerate(recuperacion.consultas)
        if "REPEATABLE READ" in item and "READ ONLY" in item
    )
    indice_fragmentos = next(
        indice
        for indice, item in enumerate(recuperacion.consultas)
        if "FROM public.fragmentos" in item
    )
    assert indice_contrato < indice_repetible < indice_fragmentos
    assert sum("contrato_vectorial" in item for item in recuperacion.consultas) == 2
    assert recuperacion.embeddings == 1
    assert recuperacion.conexiones == [1]
    assert "SEPARADOR_DOCUMENTO" not in Path(_RAIZ, "src", "retrieval.py").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "campo",
    ["modelo", "revision", "dimensiones", "longitud_maxima", "tipo_datos", "normalizacion"],
)
def test_rechaza_contrato_incompatible_sin_buscar(
    recuperacion: EstadoRecuperacion,
    monkeypatch: pytest.MonkeyPatch,
    campo: str,
) -> None:
    valor: object = 256 if campo in {"dimensiones", "longitud_maxima"} else f"distinto-{campo}"
    recuperacion.contrato = [fila_contrato(contrato_prueba(**{campo: valor}))]
    monkeypatch.setattr(
        "src.retrieval.generate_embedding",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("No debe generarse un embedding con un contrato incompatible.")
        ),
    )
    with pytest.raises(RecuperacionError, match=campo):
        buscar(1, PREGUNTA_VACACIONES)
    assert recuperacion.embeddings == 0
    assert not any("REPEATABLE READ" in consulta for consulta in recuperacion.consultas)
    assert not any("FROM public.fragmentos" in consulta for consulta in recuperacion.consultas)


def test_rechaza_contrato_no_interpretable_sin_buscar(
    recuperacion: EstadoRecuperacion,
) -> None:
    """None no se convierte en texto ni autoriza la búsqueda."""
    fila = list(fila_contrato())
    fila[1] = None
    recuperacion.contrato = [tuple(fila)]
    with pytest.raises(RecuperacionError, match="interpretable"):
        buscar(1, PREGUNTA_VACACIONES)
    assert recuperacion.embeddings == 0
    assert not any("FROM public.fragmentos" in consulta for consulta in recuperacion.consultas)


def test_un_contrato_cambiado_despues_del_embedding_no_busca(
    recuperacion: EstadoRecuperacion,
) -> None:
    """La segunda lectura comparte instantánea con la búsqueda y puede vetoarla."""
    recuperacion.contratos_sucesivos = [
        [fila_contrato()],
        [fila_contrato(contrato_prueba(modelo="otro-modelo"))],
    ]
    with pytest.raises(RecuperacionError, match="modelo"):
        buscar(1, PREGUNTA_VACACIONES)
    assert recuperacion.embeddings == 1
    assert any("REPEATABLE READ" in consulta for consulta in recuperacion.consultas)
    assert not any("FROM public.fragmentos" in consulta for consulta in recuperacion.consultas)


def test_empate_de_similitud_se_desempata_por_id(
    recuperacion: EstadoRecuperacion,
) -> None:
    """El doble aplica el mismo desempate que ORDER BY distancia, id."""
    for fila in recuperacion.fragmentos:
        if fila["empresa_id"] == 1:
            fila["similitud"] = 0.5
    resultados = buscar(1, PREGUNTA_VACACIONES)
    assert [resultado.documento_id for resultado in resultados] == [
        "ha-vacaciones",
        "ha-turnos",
        "ha-formacion",
    ]
    assert [resultado.similitud for resultado in resultados] == [0.5, 0.5, 0.5]


def test_rechaza_contrato_ausente_sin_atribuir_identidad(
    recuperacion: EstadoRecuperacion,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recuperacion.contrato = []
    monkeypatch.setattr(
        "src.retrieval.generate_embedding",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("No debe generarse un embedding sin contrato.")
        ),
    )
    with pytest.raises(RecuperacionError, match="identidad"):
        buscar(2, PREGUNTA_GUARDERIA)
    assert recuperacion.embeddings == 0
    assert not any("REPEATABLE READ" in consulta for consulta in recuperacion.consultas)
    assert not any("FROM public.fragmentos" in consulta for consulta in recuperacion.consultas)


def test_un_fragmento_ajeno_anula_toda_la_respuesta(
    recuperacion: EstadoRecuperacion,
) -> None:
    recuperacion.inyectar_ajeno = True
    with pytest.raises(RecuperacionError, match="otra empresa"):
        buscar(1, PREGUNTA_VACACIONES)


def test_la_instrumentacion_delimita_solo_etapas_ejecutadas(
    recuperacion: EstadoRecuperacion,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """El contrato se comprueba antes del embedding y no se inventan etapas posteriores."""
    import time

    from src.instrumentacion import ETAPAS, RegistroEtapas

    monkeypatch.setattr("src.retrieval.generate_embedding", _embedding_tras_contrato(recuperacion))
    registro = RegistroEtapas()
    inicio = time.perf_counter()
    resultados = buscar(1, PREGUNTA_VACACIONES, registro=registro)
    pipeline = registro.cerrar(time.perf_counter() - inicio)

    assert resultados
    assert [etapa.nombre for etapa in pipeline.etapas] == list(ETAPAS)
    assert [etapa.ejecutada for etapa in pipeline.etapas] == [True, True, True, False, False, False]
    assert all(etapa.duracion_s is not None and etapa.duracion_s >= 0 for etapa in pipeline.etapas[:3])
    assert all(etapa.duracion_s is None for etapa in pipeline.etapas[3:])
    assert pipeline.duracion_etapas_s == sum(etapa.duracion_s for etapa in pipeline.etapas[:3])
    assert pipeline.duracion_total_s >= pipeline.duracion_etapas_s
    assert recuperacion.embeddings == 1


def _embedding_tras_contrato(recuperacion: EstadoRecuperacion):
    import numpy as np

    def embedding(texto: str):
        assert any("contrato_vectorial" in consulta for consulta in recuperacion.consultas)
        assert not any("FROM public.fragmentos" in consulta for consulta in recuperacion.consultas)
        recuperacion.embeddings += 1
        assert isinstance(texto, str) and texto.strip()
        base = np.full(384, 0.1, dtype=np.float32)
        return (base / np.linalg.norm(base)).astype(np.float32)

    return embedding


def test_rechaza_un_rol_distinto_del_solicitado(
    recuperacion: EstadoRecuperacion,
) -> None:
    recuperacion.rol_forzado = "rag_admin"
    with pytest.raises(RecuperacionError, match="rol de la empresa"):
        buscar(1, PREGUNTA_VACACIONES)
    assert not any("FROM public.fragmentos" in consulta for consulta in recuperacion.consultas)
