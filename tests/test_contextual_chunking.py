"""Pruebas de fragmentación contextual, con tokenizador falso y el modelo local."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.contextual_chunking import (  # noqa: E402
    MAX_TOKENS,
    ChunkingError,
    construir_encabezado_contextual,
    fragmentar_corpus,
    fragmentar_documento,
    tokenizador_por_defecto,
    validar_fragmentos,
)
from src.extraction import (  # noqa: E402
    DocumentoNormalizado,
    MetadatosDocumento,
    SeccionDocumento,
    cargar_corpus,
)

_HASH = "a" * 64


class TokenizadorFalso:
    """Cuenta palabras o caracteres e incluye tokens especiales sintéticos."""

    def __init__(self, modo: str = "palabras", especiales: int = 2, limite: int = 128) -> None:
        self.modo = modo
        self.especiales = especiales
        self.limite = limite

    def contar(self, texto: str) -> int:
        if self.modo == "palabras":
            contenido = len(texto.split())
        else:
            contenido = len(texto)
        return contenido + self.especiales


def _meta(**cambios: object) -> MetadatosDocumento:
    base = MetadatosDocumento(
        empresa_id=1,
        empresa_nombre="Hornos Alba",
        documento_id="ha-prueba",
        titulo="Política de vacaciones",
        version="1.0",
        categoria="vacaciones",
        formato="markdown",
        ruta="hornos_alba/prueba.md",
        origen="nuevo",
    )
    return replace(base, **cambios)


def _documento(
    cuerpo: str,
    *,
    titulo_seccion: str = "Saldo anual",
    secciones: tuple[SeccionDocumento, ...] | None = None,
    texto: str | None = None,
    meta: MetadatosDocumento | None = None,
    paginas: tuple[int | None, int | None] = (None, None),
) -> DocumentoNormalizado:
    metadatos = meta or _meta()
    if secciones is None:
        secciones = (
            SeccionDocumento(titulo_seccion, 2, cuerpo, paginas[0], paginas[1]),
        )
        texto = f"{titulo_seccion}\n\n{cuerpo}" if titulo_seccion else cuerpo
    return DocumentoNormalizado(
        metadatos=metadatos,
        texto=texto if texto is not None else "",
        secciones=secciones,
        numero_paginas=paginas[1],
        sha256=_HASH,
    )


def _validar(documento: DocumentoNormalizado, fragmentos: tuple[object, ...], tokenizador: TokenizadorFalso, **parametros: int) -> None:
    validar_fragmentos(fragmentos, (documento,), tokenizador=tokenizador, **parametros)


def test_encabezado_compacto_omite_seccion_inventada() -> None:
    con_seccion = construir_encabezado_contextual(
        "Hornos Alba", "Política de vacaciones", "1.0", "Saldo anual"
    )
    sin_seccion = construir_encabezado_contextual("Hornos Alba", "Política de vacaciones", "1.0", "  ")
    assert con_seccion == (
        "Empresa: Hornos Alba\nDocumento: Política de vacaciones\nVersión: 1.0\nSección: Saldo anual"
    )
    assert "Sección:" not in sin_seccion
    assert "ha-prueba" not in con_seccion
    assert _HASH not in con_seccion


def test_seccion_corta_no_se_parte_ni_solapa() -> None:
    tokenizador = TokenizadorFalso()
    documento = _documento("El personal dispone de veintitrés días laborables.")
    fragmentos = fragmentar_documento(documento, tokenizador=tokenizador)
    _validar(documento, fragmentos, tokenizador)
    assert len(fragmentos) == 1
    assert fragmentos[0].texto == "El personal dispone de veintitrés días laborables."
    assert fragmentos[0].tokens_solapamiento == 0
    assert fragmentos[0].seccion == "Saldo anual"
    assert fragmentos[0].texto_embedding.startswith(fragmentos[0].encabezado_contextual + "\n\n")


def test_preserva_parrafos_frases_y_palabras() -> None:
    tokenizador = TokenizadorFalso()
    parrafos = "Primero uno.\n\nSegundo dos tres.\n\nTercero cuatro."
    documento = _documento(parrafos)
    encabezado = construir_encabezado_contextual(
        "Hornos Alba", "Política de vacaciones", "1.0", "Saldo anual"
    )
    max_tokens = len(encabezado.split()) + tokenizador.especiales + 4
    fragmentos = fragmentar_documento(
        documento, tokenizador=tokenizador, max_tokens=max_tokens, overlap_tokens=1
    )
    _validar(documento, fragmentos, tokenizador, max_tokens=max_tokens, overlap_tokens=1)
    assert fragmentos[0].texto.split("\n\n")[0] == "Primero uno."
    assert "Segundo" not in fragmentos[0].texto

    frase = "Uno dos tres. Cuatro cinco seis. Siete ocho nueve."
    documento_frase = _documento(frase)
    encabezado = construir_encabezado_contextual(
        "Hornos Alba", "Política de vacaciones", "1.0", "Saldo anual"
    )
    max_frases = len(encabezado.split()) + tokenizador.especiales + 5
    partidos = fragmentar_documento(
        documento_frase, tokenizador=tokenizador, max_tokens=max_frases, overlap_tokens=1
    )
    _validar(documento_frase, partidos, tokenizador, max_tokens=max_frases, overlap_tokens=1)
    assert partidos[0].texto.rstrip().endswith("tres.")
    assert "Cuatro" not in partidos[0].texto
    assert _reconstruir(partidos) == frase


def test_oracion_y_palabra_extremas_terminan_sin_perder_texto() -> None:
    tokenizador = TokenizadorFalso()
    oracion = " ".join(f"termino{indice}" for indice in range(40)) + "."
    documento = _documento(oracion)
    encabezado = construir_encabezado_contextual(
        "Hornos Alba", "Política de vacaciones", "1.0", "Saldo anual"
    )
    max_tokens = len(encabezado.split()) + tokenizador.especiales + 6
    fragmentos = fragmentar_documento(
        documento, tokenizador=tokenizador, max_tokens=max_tokens, overlap_tokens=2
    )
    _validar(documento, fragmentos, tokenizador, max_tokens=max_tokens, overlap_tokens=2)
    assert len(fragmentos) > 1
    assert all(fragmento.texto.split()[-1].isalnum() or fragmento.texto.endswith(".") for fragmento in fragmentos)
    assert oracion.split() == _reconstruir(fragmentos).split()

    caracteres = TokenizadorFalso(modo="caracteres")
    palabra = "supercalifragilistico" * 4
    documento_largo = _documento(palabra, titulo_seccion="")
    documento_largo = DocumentoNormalizado(
        metadatos=_meta(),
        texto=palabra,
        secciones=(),
        numero_paginas=None,
        sha256=_HASH,
    )
    encabezado = construir_encabezado_contextual("Hornos Alba", "Política de vacaciones", "1.0")
    max_chars = len(encabezado) + caracteres.especiales + 8
    trozos = fragmentar_documento(
        documento_largo, tokenizador=caracteres, max_tokens=max_chars, overlap_tokens=2
    )
    validar_fragmentos(
        trozos, (documento_largo,), tokenizador=caracteres, max_tokens=max_chars, overlap_tokens=2
    )
    assert len(trozos) > 1
    assert _reconstruir(trozos) == palabra
    assert "Sección:" not in trozos[0].encabezado_contextual


def test_solapamiento_solo_dentro_de_la_seccion_y_se_reduce() -> None:
    tokenizador = TokenizadorFalso()
    primera = " ".join(f"alfa{indice}" for indice in range(12))
    segunda = " ".join(f"beta{indice}" for indice in range(4))
    secciones = (
        SeccionDocumento("Primera", 2, primera, 1, 1),
        SeccionDocumento("Segunda", 2, segunda, 2, 2),
    )
    texto = f"Primera\n\n{primera}\n\nSegunda\n\n{segunda}"
    documento = _documento("", secciones=secciones, texto=texto, paginas=(1, 2))
    encabezado = construir_encabezado_contextual(
        "Hornos Alba", "Política de vacaciones", "1.0", "Primera"
    )
    max_tokens = len(encabezado.split()) + tokenizador.especiales + 5
    fragmentos = fragmentar_documento(
        documento, tokenizador=tokenizador, max_tokens=max_tokens, overlap_tokens=2
    )
    _validar(documento, fragmentos, tokenizador, max_tokens=max_tokens, overlap_tokens=2)
    de_primera = [fragmento for fragmento in fragmentos if fragmento.seccion == "Primera"]
    de_segunda = [fragmento for fragmento in fragmentos if fragmento.seccion == "Segunda"]
    assert len(de_primera) > 1
    assert de_primera[0].tokens_solapamiento == 0
    assert de_primera[1].tokens_solapamiento > 0
    assert all("beta0" not in fragmento.texto for fragmento in de_primera)
    assert all("alfa0" not in fragmento.texto for fragmento in de_segunda)
    assert de_segunda[0].tokens_solapamiento == 0
    assert de_primera[0].pagina_inicio == 1
    assert de_segunda[0].pagina_fin == 2

    titulo_largo = " ".join(f"titulo{indice}" for indice in range(28))
    meta = _meta(titulo=titulo_largo)
    cuerpo = " ".join(f"dato{indice}" for indice in range(10))
    ajustado = _documento(cuerpo, meta=meta)
    encabezado_largo = construir_encabezado_contextual(
        meta.empresa_nombre, meta.titulo, meta.version, "Saldo anual"
    )
    presupuesto = len(encabezado_largo.split()) + tokenizador.especiales + 3
    reducidos = fragmentar_documento(
        ajustado, tokenizador=tokenizador, max_tokens=presupuesto, overlap_tokens=8
    )
    assert any(0 < fragmento.tokens_solapamiento < 8 for fragmento in reducidos[1:])


def test_presupuesto_incluye_encabezado_y_especiales() -> None:
    tokenizador = TokenizadorFalso(especiales=2, limite=128)
    documento = _documento(" ".join(f"palabra{indice}" for indice in range(12)))
    encabezado = construir_encabezado_contextual(
        "Hornos Alba", "Política de vacaciones", "1.0", "Saldo anual"
    )
    max_tokens = len(encabezado.split()) + 2 + 4
    fragmentos = fragmentar_documento(
        documento, tokenizador=tokenizador, max_tokens=max_tokens, overlap_tokens=1
    )
    assert len(fragmentos) > 1
    for fragmento in fragmentos:
        assert fragmento.tokens_embedding == tokenizador.contar(fragmento.texto_embedding)
        assert fragmento.tokens_texto == tokenizador.contar(fragmento.texto)
        assert fragmento.tokens_embedding > fragmento.tokens_texto
        assert fragmento.tokens_embedding <= max_tokens
        assert fragmento.tokens_embedding > tokenizador.especiales
        assert fragmento.ruta not in fragmento.texto_embedding
        assert fragmento.sha256_documento not in fragmento.texto_embedding


@pytest.mark.parametrize(
    ("max_tokens", "overlap", "mensaje"),
    [
        (0, 0, "compatible"),
        (True, 1, "enteros"),
        (20, 19, "impide avanzar"),
        (129, 1, "compatible"),
    ],
)
def test_parametros_invalidos(max_tokens: object, overlap: object, mensaje: str) -> None:
    documento = _documento("Texto breve.")
    with pytest.raises(ChunkingError, match=mensaje):
        fragmentar_documento(
            documento,
            tokenizador=TokenizadorFalso(),
            max_tokens=max_tokens,  # type: ignore[arg-type]
            overlap_tokens=overlap,  # type: ignore[arg-type]
        )


def test_encabezado_demasiado_largo_no_trunca() -> None:
    tokenizador = TokenizadorFalso(modo="caracteres", limite=40)
    meta = _meta(titulo="T" * 80)
    documento = _documento("Texto sustantivo.", meta=meta)
    with pytest.raises(ChunkingError, match="espacio suficiente"):
        fragmentar_documento(documento, tokenizador=tokenizador, max_tokens=40, overlap_tokens=1)


def test_contenido_fuera_de_secciones_se_conserva() -> None:
    tokenizador = TokenizadorFalso()
    cuerpo = "Condición sustantiva de la sección."
    preambulo = "Nota sustantiva previa que no puede perderse."
    secciones = (SeccionDocumento("Saldo anual", 2, cuerpo, None, None),)
    texto = f"{preambulo}\n\nSaldo anual\n\n{cuerpo}"
    documento = _documento("", secciones=secciones, texto=texto)
    fragmentos = fragmentar_documento(documento, tokenizador=tokenizador)
    _validar(documento, fragmentos, tokenizador)
    assert fragmentos[0].seccion == ""
    assert "Sección:" not in fragmentos[0].encabezado_contextual
    assert preambulo in fragmentos[0].texto
    assert any(fragmento.seccion == "Saldo anual" and cuerpo in fragmento.texto for fragmento in fragmentos)


def test_no_reasigna_empresa_por_texto_contradictorio() -> None:
    tokenizador = TokenizadorFalso()
    cuerpo = "Esta condición menciona a Clínica Sonrisa, pero pertenece a Hornos Alba."
    documento = _documento(cuerpo)
    fragmentos = fragmentar_documento(documento, tokenizador=tokenizador)
    assert fragmentos[0].empresa_id == 1
    assert fragmentos[0].empresa_nombre == "Hornos Alba"
    assert "Clínica Sonrisa" in fragmentos[0].texto


def test_aislamiento_determinismo_e_identificadores() -> None:
    tokenizador = TokenizadorFalso()
    hornos = _documento("Regla exclusiva hornos-xyz sobre vacaciones.")
    clinica = _documento(
        "Ayuda exclusiva clinica-xyz de guardería.",
        meta=_meta(
            empresa_id=2,
            empresa_nombre="Clínica Sonrisa",
            documento_id="cs-prueba",
            titulo="Ayuda de guardería",
            categoria="beneficios",
            ruta="clinica_sonrisa/prueba.md",
        ),
        titulo_seccion="Ayuda",
    )
    primera = fragmentar_corpus((hornos, clinica), tokenizador=tokenizador)
    segunda = fragmentar_corpus((hornos, clinica), tokenizador=tokenizador)
    assert primera == segunda
    assert {fragmento.empresa_id for fragmento in primera} == {1, 2}
    assert all(
        fragmento.empresa_id == 1
        for fragmento in primera
        if "hornos-xyz" in fragmento.texto
    )
    assert all("hornos-xyz" not in fragmento.texto for fragmento in primera if fragmento.empresa_id == 2)
    assert all("clinica-xyz" not in fragmento.texto for fragmento in primera if fragmento.empresa_id == 1)

    cambiado = fragmentar_documento(
        _documento("Regla exclusiva hornos-xyz sobre ausencias."), tokenizador=tokenizador
    )
    assert cambiado[0].chunk_id != primera[0].chunk_id
    otra_version = fragmentar_documento(
        _documento("Regla exclusiva hornos-xyz sobre vacaciones.", meta=_meta(version="2.0")),
        tokenizador=tokenizador,
    )
    assert otra_version[0].chunk_id != primera[0].chunk_id
    otro_presupuesto = fragmentar_documento(
        hornos, tokenizador=tokenizador, max_tokens=40, overlap_tokens=3
    )
    assert otro_presupuesto[0].chunk_id != primera[0].chunk_id


def test_unicode_cifras_y_negaciones() -> None:
    tokenizador = TokenizadorFalso()
    cuerpo = "El niño no pierde el 30 % ni los 1.500 €. ¿Se mantienen las vacaciones? ¡Sí!"
    documento = _documento(cuerpo)
    fragmentos = fragmentar_documento(documento, tokenizador=tokenizador)
    assert fragmentos[0].texto == cuerpo
    assert "niño" in fragmentos[0].texto_embedding
    assert "30 %" in fragmentos[0].texto
    assert "no pierde" in fragmentos[0].texto


def _reconstruir(fragmentos: tuple[object, ...]) -> str:
    texto = fragmentos[0].texto
    for fragmento in fragmentos[1:]:
        if fragmento.tokens_solapamiento == 0:
            texto += fragmento.texto
            continue
        solapes = [
            fragmento.texto[:longitud]
            for longitud in range(1, min(len(texto), len(fragmento.texto)) + 1)
            if texto.endswith(fragmento.texto[:longitud])
        ]
        assert solapes
        texto += fragmento.texto[len(max(solapes, key=len)) :]
    return texto


@pytest.fixture(scope="module")
def corpus_real() -> tuple[DocumentoNormalizado, ...]:
    return cargar_corpus()


@pytest.fixture(scope="module")
def fragmentos_reales(corpus_real: tuple[DocumentoNormalizado, ...]):
    return fragmentar_corpus(corpus_real)


def test_tokenizador_real_usa_limite_efectivo_128(fragmentos_reales: tuple[object, ...]) -> None:
    tokenizador = tokenizador_por_defecto()
    assert tokenizador.limite == 128
    assert tokenizador.limite != 512
    assert tokenizador.especiales == 2
    assert fragmentos_reales
    assert all(fragmento.tokens_embedding <= MAX_TOKENS for fragmento in fragmentos_reales)
    assert all(fragmento.tokens_embedding <= 128 for fragmento in fragmentos_reales)
    assert all(fragmento.tokens_embedding > tokenizador.especiales for fragmento in fragmentos_reales)


def test_corpus_real_cobertura_empresas_y_condiciones(
    corpus_real: tuple[DocumentoNormalizado, ...],
    fragmentos_reales: tuple[object, ...],
) -> None:
    assert len(corpus_real) == 16
    assert sum(len(documento.secciones) for documento in corpus_real) == 72
    empresas = {documento.metadatos.empresa_id: 0 for documento in corpus_real}
    for documento in corpus_real:
        empresas[documento.metadatos.empresa_id] += 1
    assert empresas == {1: 10, 2: 3, 3: 3}
    formatos = {documento.metadatos.formato: 0 for documento in corpus_real}
    for documento in corpus_real:
        formatos[documento.metadatos.formato] += 1
    assert formatos == {"markdown": 10, "pdf": 4, "txt": 2}

    ids = [fragmento.chunk_id for fragmento in fragmentos_reales]
    assert len(ids) == len(set(ids))
    assert fragmentar_corpus(corpus_real) == fragmentos_reales
    textos = "\n".join(fragmento.texto for fragmento in fragmentos_reales)
    assert "veintitrés días laborables" in textos
    assert "ciento cincuenta euros" in textos
    assert not any("plan de pensiones" in fragmento.texto.casefold() for fragmento in fragmentos_reales)
    vacaciones = [
        fragmento for fragmento in fragmentos_reales if fragmento.documento_id == "ha-vacaciones"
    ]
    assert vacaciones
    assert all(fragmento.empresa_nombre == "Hornos Alba" for fragmento in vacaciones)
    assert all(fragmento.version for fragmento in fragmentos_reales)
    assert all(fragmento.tokens_solapamiento == 0 or fragmento.numero_fragmento > 1 for fragmento in fragmentos_reales)
