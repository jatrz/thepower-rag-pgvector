"""Pruebas de extracción y normalización del corpus documental.

No leen `.env`, no abren PostgreSQL y no llaman a Gemini ni a Vertex AI.
Los documentos de data/corpus y los JSON originales solo se leen.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import unicodedata
from pathlib import Path

import pytest
from pypdf import PdfWriter

_RAIZ = Path(__file__).resolve().parents[1]
if str(_RAIZ) not in sys.path:
    sys.path.insert(0, str(_RAIZ))

from src.extraction import (  # noqa: E402
    EMPRESAS,
    ExtraccionError,
    cargar_corpus,
    cargar_manifiesto,
    extraer_documento,
    normalizar_texto,
)

_CORPUS = _RAIZ / "data" / "corpus"
_DATOS = _RAIZ / "data"
_PENSIONES = (
    r"\bpensi[oó]n(?:es)?\b|\bplan(?:es)? de pensiones\b|\bplan(?:es)? privado[s]?\b"
)


def _entrada(**cambios: object) -> dict[str, object]:
    base: dict[str, object] = {
        "empresa_id": 1,
        "empresa_nombre": "Hornos Alba",
        "documento_id": "ha-prueba",
        "titulo": "Prueba",
        "version": "1.0",
        "categoria": "prueba",
        "formato": "txt",
        "ruta": "prueba.txt",
        "origen": "nuevo",
    }
    base.update(cambios)
    return base


def _escribir_manifiesto(directorio: Path, entradas: list[dict[str, object]]) -> Path:
    ruta = directorio / "manifest.json"
    ruta.write_text(json.dumps(entradas, ensure_ascii=False), encoding="utf-8")
    return ruta


def _documento_txt(cuerpo: str = "1. ÁMBITO\n\nTexto de prueba con ñ y 30 %.\n") -> str:
    return (
        "EMPRESA: Hornos Alba\n"
        "TITULO: Prueba\n"
        "IDENTIFICADOR: ha-prueba\n"
        "VERSION: 1.0\n"
        "CATEGORIA: prueba\n"
        "NATURALEZA: documento interno ficticio.\n\n"
        f"{cuerpo}"
    )


def test_carga_valida_del_manifiesto() -> None:
    documentos = cargar_manifiesto()
    assert len(documentos) == 16
    assert len({documento.documento_id for documento in documentos}) == 16
    assert {documento.empresa_nombre for documento in documentos} == set(EMPRESAS.values())
    assert all(documento.version == "1.0" for documento in documentos)
    assert all(documento.origen in {"existente", "nuevo"} for documento in documentos)


def test_json_invalido(tmp_path: Path) -> None:
    ruta = tmp_path / "manifest.json"
    ruta.write_text("{", encoding="utf-8")
    with pytest.raises(ExtraccionError, match="JSON válido"):
        cargar_manifiesto(ruta)


def test_campo_ausente(tmp_path: Path) -> None:
    entrada = _entrada()
    del entrada["titulo"]
    (tmp_path / "prueba.txt").write_text(_documento_txt(), encoding="utf-8")
    ruta = _escribir_manifiesto(tmp_path, [entrada])
    with pytest.raises(ExtraccionError, match="claves inválidas"):
        cargar_manifiesto(ruta)


def test_tipo_incorrecto(tmp_path: Path) -> None:
    (tmp_path / "prueba.txt").write_text(_documento_txt(), encoding="utf-8")
    ruta = _escribir_manifiesto(tmp_path, [_entrada(empresa_id="1")])
    with pytest.raises(ExtraccionError, match="empresa_id"):
        cargar_manifiesto(ruta)


def test_identificadores_duplicados(tmp_path: Path) -> None:
    (tmp_path / "uno.txt").write_text(_documento_txt(), encoding="utf-8")
    (tmp_path / "dos.txt").write_text(_documento_txt(), encoding="utf-8")
    ruta = _escribir_manifiesto(
        tmp_path,
        [_entrada(ruta="uno.txt"), _entrada(ruta="dos.txt")],
    )
    with pytest.raises(ExtraccionError, match="duplicado"):
        cargar_manifiesto(ruta)


def test_empresa_desconocida(tmp_path: Path) -> None:
    (tmp_path / "prueba.txt").write_text(_documento_txt(), encoding="utf-8")
    ruta = _escribir_manifiesto(
        tmp_path,
        [_entrada(empresa_id=4, empresa_nombre="Otra Empresa")],
    )
    with pytest.raises(ExtraccionError, match="empresa_id"):
        cargar_manifiesto(ruta)


def test_empresa_inconsistente(tmp_path: Path) -> None:
    (tmp_path / "prueba.txt").write_text(_documento_txt(), encoding="utf-8")
    ruta = _escribir_manifiesto(
        tmp_path,
        [_entrada(empresa_nombre="Clínica Sonrisa")],
    )
    with pytest.raises(ExtraccionError, match="no corresponde"):
        cargar_manifiesto(ruta)


def test_formato_no_soportado(tmp_path: Path) -> None:
    (tmp_path / "prueba.txt").write_text(_documento_txt(), encoding="utf-8")
    ruta = _escribir_manifiesto(tmp_path, [_entrada(formato="docx")])
    with pytest.raises(ExtraccionError, match="Formato no admitido"):
        cargar_manifiesto(ruta)


def test_extension_incorrecta(tmp_path: Path) -> None:
    (tmp_path / "prueba.md").write_text("# Prueba\n", encoding="utf-8")
    ruta = _escribir_manifiesto(tmp_path, [_entrada(formato="pdf", ruta="prueba.md")])
    with pytest.raises(ExtraccionError, match="extensión"):
        cargar_manifiesto(ruta)


def test_archivo_inexistente(tmp_path: Path) -> None:
    ruta = _escribir_manifiesto(tmp_path, [_entrada(ruta="no-existe.txt")])
    with pytest.raises(ExtraccionError, match="No existe"):
        cargar_manifiesto(ruta)


@pytest.mark.parametrize(
    "ruta_mala",
    ["/etc/passwd", "C:/secreto.txt", "\\\\servidor\\recurso\\secreto.txt"],
)
def test_rutas_absolutas(tmp_path: Path, ruta_mala: str) -> None:
    ruta = _escribir_manifiesto(tmp_path, [_entrada(ruta=ruta_mala)])
    with pytest.raises(ExtraccionError, match="[Aa]bsoluta|no permitida"):
        cargar_manifiesto(ruta)


def test_traversal(tmp_path: Path) -> None:
    fuera = tmp_path / "fuera.txt"
    fuera.write_text("no leer", encoding="utf-8")
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    ruta = _escribir_manifiesto(corpus, [_entrada(ruta="../fuera.txt")])
    with pytest.raises(ExtraccionError, match="traversal"):
        cargar_manifiesto(ruta)


def test_enlace_simbolico_fuera(tmp_path: Path) -> None:
    secreto = tmp_path / "secreto.txt"
    secreto.write_text("no leer el secreto", encoding="utf-8")
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    enlace = corpus / "prueba.txt"
    try:
        enlace.symlink_to(secreto)
    except OSError as error:
        pytest.skip(f"No se pueden crear enlaces simbólicos: {error}")
    ruta = _escribir_manifiesto(corpus, [_entrada()])
    with pytest.raises(ExtraccionError, match="[Ee]nlace simbólico") as exc:
        cargar_manifiesto(ruta)
    assert "no leer el secreto" not in str(exc.value)


def test_extrae_markdown_txt_y_pdf_del_corpus() -> None:
    documentos = {documento.metadatos.documento_id: documento for documento in cargar_corpus()}
    turnos = documentos["ha-turnos"]
    assert turnos.metadatos.formato == "markdown"
    assert turnos.numero_paginas is None
    assert [seccion.titulo for seccion in turnos.secciones] == [
        "Turnos y pausa",
        "Planificación y cambios",
        "Noches y fichaje",
        "Festivos",
    ]
    assert all(seccion.nivel == 2 for seccion in turnos.secciones)
    assert all(seccion.pagina_inicio is None for seccion in turnos.secciones)
    assert "veinte minutos" in turnos.texto

    gastos = documentos["ha-gastos-desplazamientos"]
    assert gastos.metadatos.formato == "txt"
    assert gastos.secciones[0].titulo == "1. ÁMBITO"
    assert gastos.secciones[0].nivel == 1
    assert "cero coma veintiséis euros" in gastos.texto

    vacaciones = documentos["ha-vacaciones"]
    assert vacaciones.metadatos.formato == "pdf"
    assert vacaciones.numero_paginas == 1
    assert vacaciones.secciones[0].titulo == "1. Ámbito y finalidad"
    assert vacaciones.secciones[0].pagina_inicio == 1
    assert vacaciones.secciones[0].pagina_fin == 1
    assert "Identificador documental" not in vacaciones.texto
    assert "documento interno ficticio" not in vacaciones.texto


def test_pdf_corrupto(tmp_path: Path) -> None:
    (tmp_path / "prueba.pdf").write_bytes(b"esto no es un pdf")
    metadatos = cargar_manifiesto(
        _escribir_manifiesto(tmp_path, [_entrada(formato="pdf", ruta="prueba.pdf")])
    )[0]
    with pytest.raises(ExtraccionError, match="inválido"):
        extraer_documento(metadatos, tmp_path)


def test_pdf_cifrado(tmp_path: Path) -> None:
    destino = tmp_path / "prueba.pdf"
    escritor = PdfWriter()
    escritor.add_blank_page(width=200, height=200)
    escritor.encrypt("clave-ficticia")
    with destino.open("wb") as archivo:
        escritor.write(archivo)
    metadatos = cargar_manifiesto(
        _escribir_manifiesto(tmp_path, [_entrada(formato="pdf", ruta="prueba.pdf")])
    )[0]
    with pytest.raises(ExtraccionError, match="cifrado"):
        extraer_documento(metadatos, tmp_path)


def test_pdf_sin_texto(tmp_path: Path) -> None:
    destino = tmp_path / "prueba.pdf"
    escritor = PdfWriter()
    escritor.add_blank_page(width=200, height=200)
    with destino.open("wb") as archivo:
        escritor.write(archivo)
    metadatos = cargar_manifiesto(
        _escribir_manifiesto(tmp_path, [_entrada(formato="pdf", ruta="prueba.pdf")])
    )[0]
    with pytest.raises(ExtraccionError, match="sin texto"):
        extraer_documento(metadatos, tmp_path)


def test_normalizacion_unicode_y_parrafos() -> None:
    descompuesto = "a\u0301\r\n\r\n  ni\u00f1o   30 %  \r\n\r\n\r\nciento cincuenta euros"
    assert normalizar_texto(descompuesto) == "á\n\nniño 30 %\n\nciento cincuenta euros"
    assert "á" == unicodedata.normalize("NFC", "a\u0301")
    assert "¿" in normalizar_texto("¿vacaciones?")
    assert "ñ" in normalizar_texto("niño")


def test_metadatos_internos_contradictorios(tmp_path: Path) -> None:
    texto = _documento_txt().replace("EMPRESA: Hornos Alba", "EMPRESA: Clínica Sonrisa")
    (tmp_path / "prueba.txt").write_text(texto, encoding="utf-8")
    metadatos = cargar_manifiesto(_escribir_manifiesto(tmp_path, [_entrada()]))[0]
    with pytest.raises(ExtraccionError, match="contradictorios") as exc:
        extraer_documento(metadatos, tmp_path)
    assert metadatos.empresa_nombre == "Hornos Alba"
    assert "Clínica Sonrisa" not in str(exc.value)


def test_sha256_reproducible() -> None:
    documento = next(item for item in cargar_corpus() if item.metadatos.documento_id == "ha-turnos")
    ruta = _CORPUS / documento.metadatos.ruta
    esperado = hashlib.sha256(ruta.read_bytes()).hexdigest()
    assert documento.sha256 == esperado
    assert extraer_documento(documento.metadatos).sha256 == esperado


def test_filtrado_por_empresa() -> None:
    hornos = cargar_corpus(empresa_id=1)
    clinica = cargar_corpus(empresa_id=2)
    ruta = cargar_corpus(empresa_id=3)
    assert [len(hornos), len(clinica), len(ruta)] == [10, 3, 3]
    assert {documento.metadatos.empresa_id for documento in hornos} == {1}
    with pytest.raises(ExtraccionError, match="empresa_id"):
        cargar_corpus(empresa_id=4)
    with pytest.raises(ExtraccionError, match="empresa_id"):
        cargar_corpus(empresa_id=True)  # type: ignore[arg-type]


def test_independencia_del_directorio_de_trabajo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    documentos = cargar_corpus()
    assert len(documentos) == 16
    assert cargar_manifiesto()[0].ruta.startswith("hornos_alba/")


def test_determinismo() -> None:
    primera = cargar_corpus()
    segunda = cargar_corpus()
    assert primera == segunda


def test_corpus_real_conserva_origen_y_reglas() -> None:
    documentos = cargar_corpus()
    assert len(documentos) == 16
    por_empresa = {1: 0, 2: 0, 3: 0}
    por_formato = {"pdf": 0, "markdown": 0, "txt": 0}
    for documento in documentos:
        por_empresa[documento.metadatos.empresa_id] += 1
        por_formato[documento.metadatos.formato] += 1
        assert documento.metadatos.version == "1.0"
        assert documento.metadatos.documento_id
        assert documento.sha256
    assert por_empresa == {1: 10, 2: 3, 3: 3}
    assert por_formato == {"pdf": 4, "markdown": 10, "txt": 2}

    por_id = {documento.metadatos.documento_id: documento for documento in documentos}
    for nombre in ("hornos_alba.json", "clinica_sonrisa.json", "ruta_norte.json"):
        datos = json.loads((_DATOS / nombre).read_text(encoding="utf-8"))
        for original in datos["documentos"]:
            extraido = por_id[original["id"]]
            plano = normalizar_texto(extraido.texto).replace("\n", " ")
            for parrafo in original["contenido"].split("\n\n"):
                assert normalizar_texto(parrafo).replace("\n", " ") in plano

    assert "veintitrés días laborables" in por_id["ha-vacaciones"].texto
    unidos = "\n".join(documento.texto for documento in documentos)
    for documento in documentos:
        menciona = "guarder" in documento.texto.lower() or "escuela infantil" in documento.texto.lower()
        assert menciona is (documento.metadatos.documento_id == "cs-guarderia")
    assert "ciento cincuenta euros" in por_id["cs-guarderia"].texto
    assert re.search(_PENSIONES, unidos, flags=re.IGNORECASE) is None
