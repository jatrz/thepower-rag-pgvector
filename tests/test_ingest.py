"""Pruebas aisladas de la ingesta normalizada. No abren S9 ni S10."""

from __future__ import annotations

import sys
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any, Iterator

import numpy as np
import pytest
from pgvector import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.contextual_chunking import (  # noqa: E402
    FragmentoContextual,
    construir_encabezado_contextual,
)
from src.embeddings import ContratoVectorial, MODEL_REVISION  # noqa: E402
from src.extraction import (  # noqa: E402
    DocumentoNormalizado,
    MetadatosDocumento,
    SeccionDocumento,
)
from src.ingest import (  # noqa: E402
    EMPRESAS_ESPERADAS,
    TOLERANCIA_EMBEDDING,
    ConjuntoPreparado,
    EstadoTransaccion,
    FilaDocumento,
    FilaFragmento,
    IngestaError,
    embeddings_equivalentes,
    huella_filas,
    ingerir,
    planificar_documentos,
    planificar_fragmentos,
    preparar_conjunto,
    reinicio_si_retrasada,
    _mensaje_sin_secreto,
    _exigir_rol_administrativo,
    _persistir,
    _registrar_contrato,
    _resumen,
    _sincronizar,
    _registrar_empresas,
    CuentasIngesta,
    _validar_conjunto,
    _validar_embeddings,
)

_HASH = "ab" * 32


def _vector(semilla: float = 0.1) -> np.ndarray:
    base = np.full(384, semilla, dtype=np.float32)
    return (base / np.linalg.norm(base)).astype(np.float32)


def _contrato() -> ContratoVectorial:
    return ContratoVectorial(
        modelo="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        revision=MODEL_REVISION,
        dimensiones=384,
        longitud_maxima=128,
        tipo_datos="float32",
        normalizacion="l2",
    )


def _sembrar_contrato(
    cursor: _CursorMemoria,
    contrato: ContratoVectorial | None = None,
    creado: str = "t-contrato",
) -> None:
    """El doble no ejecuta SQL: solo prepara la fila que la ingesta debe conservar."""
    vigente = _contrato() if contrato is None else contrato
    cursor.contratos[1] = (
        1,
        vigente.modelo,
        vigente.revision,
        vigente.dimensiones,
        vigente.longitud_maxima,
        vigente.tipo_datos,
        vigente.normalizacion,
        creado,
    )


def _documento(empresa_id: int, documento_id: str, titulo: str = "Política") -> DocumentoNormalizado:
    return DocumentoNormalizado(
        metadatos=MetadatosDocumento(
            empresa_id=empresa_id,
            empresa_nombre=EMPRESAS_ESPERADAS[empresa_id],
            documento_id=documento_id,
            titulo=titulo,
            version="1.0",
            categoria="rrhh",
            formato="markdown",
            ruta=f"{documento_id}.md",
            origen="nuevo",
        ),
        texto="Texto sustantivo del documento.",
        secciones=(
            SeccionDocumento("Alcance", 2, "Texto sustantivo del documento."),
        ),
        numero_paginas=None,
        sha256=_HASH,
    )


def _fragmento(
    documento: DocumentoNormalizado,
    numero: int = 1,
    texto: str = "Texto sustantivo del documento.",
    chunk_id: str | None = None,
) -> FragmentoContextual:
    meta = documento.metadatos
    encabezado = construir_encabezado_contextual(
        meta.empresa_nombre, meta.titulo, meta.version, "Alcance"
    )
    return FragmentoContextual(
        chunk_id=chunk_id or f"{numero:064x}",
        empresa_id=meta.empresa_id,
        empresa_nombre=meta.empresa_nombre,
        documento_id=meta.documento_id,
        titulo=meta.titulo,
        version=meta.version,
        categoria=meta.categoria,
        formato=meta.formato,
        ruta=meta.ruta,
        sha256_documento=documento.sha256,
        seccion="Alcance",
        numero_seccion=1,
        numero_fragmento=numero,
        pagina_inicio=None,
        pagina_fin=None,
        texto=texto,
        encabezado_contextual=encabezado,
        texto_embedding=f"{encabezado}\n\n{texto}",
        tokens_texto=6,
        tokens_embedding=12,
        tokens_solapamiento=0,
    )


def _corpus() -> tuple[tuple[DocumentoNormalizado, ...], tuple[FragmentoContextual, ...]]:
    documentos = tuple(
        _documento(empresa_id, f"doc-{empresa_id}")
        for empresa_id in EMPRESAS_ESPERADAS
    )
    return documentos, tuple(
        _fragmento(documento, chunk_id=f"{documento.metadatos.empresa_id:064x}")
        for documento in documentos
    )


def _fila(fragmento: FragmentoContextual, semilla: float = 0.2) -> FilaFragmento:
    return FilaFragmento(
        chunk_id=fragmento.chunk_id,
        empresa_id=fragmento.empresa_id,
        documento_id=fragmento.documento_id,
        seccion=fragmento.seccion or None,
        numero_seccion=fragmento.numero_seccion,
        numero_fragmento=fragmento.numero_fragmento,
        pagina_inicio=fragmento.pagina_inicio,
        pagina_fin=fragmento.pagina_fin,
        texto=fragmento.texto,
        texto_embedding=fragmento.texto_embedding,
        tokens_texto=fragmento.tokens_texto,
        tokens_embedding=fragmento.tokens_embedding,
        tokens_solapamiento=fragmento.tokens_solapamiento,
        embedding=Vector(_vector(semilla)),
    )


def _fila_doc(documento: DocumentoNormalizado) -> FilaDocumento:
    meta = documento.metadatos
    return FilaDocumento(
        meta.empresa_id,
        meta.documento_id,
        meta.titulo,
        meta.version,
        meta.categoria,
        meta.formato,
        meta.ruta,
        meta.origen,
        documento.sha256,
        documento.numero_paginas,
    )


class _CursorMemoria:
    """Sustituto suficiente para comprobar la sincronización sin PostgreSQL."""

    def __init__(self) -> None:
        self.empresas: dict[int, tuple[Any, ...]] = {}
        self.documentos: dict[tuple[int, str], tuple[Any, ...]] = {}
        self.fragmentos: dict[str, tuple[Any, ...]] = {}
        self.contratos: dict[int, tuple[Any, ...]] = {}
        self.contratos_extra = 0
        self.secuencias = {
            "public.empresas_id_seq": [1, False],
            "public.fragmentos_id_seq": [1, False],
        }
        self.siguiente_fragmento = 1
        self.consultas: list[str] = []
        self._filas: list[tuple[Any, ...]] = []
        self.identidad = ("rag_admin", "rag_admin", "rag_corrective", True)

    def __enter__(self) -> "_CursorMemoria":
        return self

    def __exit__(self, *_args: object) -> bool:
        return False

    def execute(self, consulta: str, parametros: Any = None) -> None:
        compacta = " ".join(consulta.split())
        self.consultas.append(compacta)
        self._filas = self._responder(compacta, parametros)

    def executemany(self, consulta: str, parametros: list[tuple[Any, ...]]) -> None:
        for fila in parametros:
            self.execute(consulta, fila)

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._filas[0] if self._filas else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._filas)

    def _responder(self, consulta: str, parametros: Any) -> list[tuple[Any, ...]]:
        if "current_user" in consulta:
            return [self.identidad]
        if "pg_advisory_xact_lock" in consulta or consulta.startswith("LOCK TABLE"):
            return []
        if (
            "UPDATE public.contrato_vectorial" in consulta
            or "DELETE FROM public.contrato_vectorial" in consulta
        ):
            raise AssertionError("El contrato persistido no debe reescribirse ni borrarse.")
        if "INSERT INTO public.contrato_vectorial" in consulta:
            identificador, modelo, revision, dimensiones, longitud, tipo, normalizacion = parametros
            if int(identificador) in self.contratos:
                raise AssertionError("El contrato ya existía y no debe insertarse de nuevo.")
            self.contratos[int(identificador)] = (
                int(identificador), modelo, revision, int(dimensiones), int(longitud),
                tipo, normalizacion, "t-contrato",
            )
            return []
        if consulta == "SELECT COUNT(*) FROM public.contrato_vectorial":
            return [(len(self.contratos) + self.contratos_extra,)]
        if consulta == "SELECT COUNT(*) FROM public.fragmentos":
            return [(len(self.fragmentos),)]
        if "FROM public.contrato_vectorial" in consulta and "SELECT created_at" in consulta:
            fila = self.contratos.get(1)
            return [(fila[7],)] if fila is not None else []
        if "FROM public.contrato_vectorial" in consulta:
            if "WHERE id = 1" in consulta:
                fila = self.contratos.get(1)
                return [fila] if fila is not None else []
            return [self.contratos[identificador] for identificador in sorted(self.contratos)]
        if "INSERT INTO public.empresas" in consulta:
            empresa_id, nombre = parametros
            self.empresas[int(empresa_id)] = (int(empresa_id), nombre, "t0")
            return []
        if "FROM public.empresas" in consulta and "nombre = ANY" in consulta:
            ids, nombres = parametros
            return [
                (empresa_id, nombre)
                for empresa_id, nombre, _creado in self.empresas.values()
                if empresa_id in ids or nombre in nombres
            ]
        if "FROM public.empresas" in consulta and "ORDER BY id" in consulta:
            ids = parametros[0]
            return [
                (empresa_id, nombre)
                for empresa_id, nombre, _creado in sorted(self.empresas.values())
                if empresa_id in ids
            ]
        if "FROM public.empresas" in consulta and "NOT (id = ANY" in consulta:
            ids = set(parametros[0])
            return [
                fila for fila in sorted(self.empresas.values()) if fila[0] not in ids
            ]
        if "last_value, is_called" in consulta:
            nombre = "public.empresas_id_seq" if "empresas_id_seq" in consulta else "public.fragmentos_id_seq"
            last_value, is_called = self.secuencias[nombre]
            return [(last_value, is_called)]
        if consulta.startswith("SELECT MAX(id)"):
            if "empresas" in consulta:
                valores = [fila[0] for fila in self.empresas.values()]
            else:
                valores = [fila[0] for fila in self.fragmentos.values()]
            return [(max(valores),)] if valores else [(None,)]
        if consulta.startswith("ALTER SEQUENCE"):
            nombre, _, valor = consulta.removeprefix("ALTER SEQUENCE ").partition(" RESTART WITH ")
            self.secuencias[nombre] = [int(valor), False]
            return []
        if "INSERT INTO public.documentos" in consulta:
            clave = (int(parametros[0]), str(parametros[1]))
            self.documentos[clave] = (*parametros, "t-doc")
            return []
        if "UPDATE public.documentos" in consulta:
            titulo, version, categoria, formato, ruta, origen, sha256, paginas, empresa_id, documento_id = parametros
            clave = (int(empresa_id), str(documento_id))
            creado = self.documentos[clave][-1]
            self.documentos[clave] = (
                clave[0], clave[1], titulo, version, categoria, formato,
                ruta, origen, sha256, paginas, creado,
            )
            return []
        if "FROM public.documentos" in consulta and "JOIN (VALUES" in consulta:
            _exigir_select_cualificado(
                consulta,
                "SELECT d.empresa_id, d.documento_id, d.titulo, d.version, d.categoria, d.formato, d.ruta, d.origen, d.sha256, d.numero_paginas, d.created_at",
            )
            return self._filtrar_pares(self.documentos, parametros)
        if "FROM public.documentos" in consulta and "NOT EXISTS" in consulta:
            return self._excluir_pares(self.documentos, parametros)
        if "INSERT INTO public.fragmentos" in consulta:
            identificador = self._consumir_fragmento()
            self.fragmentos[str(parametros[0])] = (identificador, *parametros, "t-frag")
            return []
        if "UPDATE public.fragmentos" in consulta:
            self._actualizar_fragmento(consulta, parametros)
            return []
        if "DELETE FROM public.fragmentos" in consulta:
            ids = set(parametros[-1])
            pares = _pares_de_parametros(parametros[:-1])
            for chunk_id, fila in list(self.fragmentos.items()):
                if chunk_id in ids and (fila[2], fila[3]) in pares:
                    del self.fragmentos[chunk_id]
            return []
        if "FROM public.fragmentos" in consulta and "f.chunk_id = ANY" in consulta:
            ids = set(parametros[0])
            pares = _pares_de_parametros(parametros[1:])
            return [
                (fila[1],)
                for fila in self.fragmentos.values()
                if fila[1] in ids and (fila[2], fila[3]) not in pares
            ]
        if "FROM public.fragmentos" in consulta and "JOIN (VALUES" in consulta:
            _exigir_select_cualificado(
                consulta,
                "SELECT f.id, f.chunk_id, f.empresa_id, f.documento_id, f.seccion, f.numero_seccion, f.numero_fragmento, f.pagina_inicio, f.pagina_fin, f.texto, f.texto_embedding, f.tokens_texto, f.tokens_embedding, f.tokens_solapamiento, f.embedding, f.created_at",
            )
            return self._filtrar_pares(self.fragmentos, parametros, clave=lambda fila: (fila[2], fila[3]))
        if "FROM public.fragmentos" in consulta and "NOT EXISTS" in consulta:
            return self._excluir_pares(
                self.fragmentos, parametros, clave=lambda fila: (fila[2], fila[3])
            )
        if "HAVING COUNT(*) > 1" in consulta:
            return [(0,)]
        if "SELECT MAX(id) FROM public.empresas" in consulta:
            return [(None,)]
        raise AssertionError(f"SQL no previsto en la prueba: {consulta}")

    def _consumir_fragmento(self) -> int:
        nombre = "public.fragmentos_id_seq"
        last_value, is_called = self.secuencias[nombre]
        identificador = last_value + 1 if is_called else last_value
        self.secuencias[nombre] = [identificador, True]
        return identificador

    def _actualizar_fragmento(self, consulta: str, parametros: tuple[Any, ...]) -> None:
        if " embedding = %s" in consulta:
            (
                seccion, numero_seccion, numero_fragmento, inicio, fin, texto,
                texto_embedding, tokens_texto, tokens_embedding, solape, embedding,
                identificador, empresa_id, documento_id, chunk_id,
            ) = parametros
        else:
            (
                seccion, numero_seccion, numero_fragmento, inicio, fin, texto,
                texto_embedding, tokens_texto, tokens_embedding, solape,
                identificador, empresa_id, documento_id, chunk_id,
            ) = parametros
            embedding = self.fragmentos[chunk_id][14]
        creado = self.fragmentos[chunk_id][15]
        self.fragmentos[chunk_id] = (
            identificador, chunk_id, empresa_id, documento_id, seccion,
            numero_seccion, numero_fragmento, inicio, fin, texto, texto_embedding,
            tokens_texto, tokens_embedding, solape, embedding, creado,
        )

    def _filtrar_pares(
        self,
        tabla: dict[Any, tuple[Any, ...]],
        parametros: Any,
        clave: Any = None,
    ) -> list[tuple[Any, ...]]:
        pares = _pares_de_parametros(parametros)
        resolver = clave or (lambda fila: (fila[0], fila[1]))
        return [fila for fila in tabla.values() if resolver(fila) in pares]

    def _excluir_pares(
        self,
        tabla: dict[Any, tuple[Any, ...]],
        parametros: Any,
        clave: Any = None,
    ) -> list[tuple[Any, ...]]:
        pares = _pares_de_parametros(parametros)
        resolver = clave or (lambda fila: (fila[0], fila[1]))
        return [fila for fila in tabla.values() if resolver(fila) not in pares]


def _exigir_select_cualificado(consulta: str, esperado: str) -> None:
    """El doble no valida PostgreSQL: solo rechaza un SELECT ambiguo conocido."""
    if esperado not in consulta:
        raise AssertionError(f"SELECT con JOIN sin columnas cualificadas: {consulta}")


def _pares_de_parametros(parametros: Any) -> set[tuple[int, str]]:
    valores = list(parametros)
    return {
        (int(valores[indice]), str(valores[indice + 1]))
        for indice in range(0, len(valores), 2)
    }


class _Conexion:
    def __init__(self, cursor: _CursorMemoria) -> None:
        self.cursor_memoria = cursor

    def cursor(self) -> _CursorMemoria:
        return self.cursor_memoria


def _preparado(semilla: float = 0.2) -> ConjuntoPreparado:
    documentos, fragmentos = _corpus()
    filas_doc = tuple(_fila_doc(documento) for documento in documentos)
    filas = tuple(_fila(fragmento, semilla) for fragmento in fragmentos)
    return ConjuntoPreparado(
        documentos=filas_doc,
        filas=filas,
        pares=tuple((fila.empresa_id, fila.documento_id) for fila in filas_doc),
        contrato=_contrato(),
    )


def test_preparar_usa_texto_embedding_y_no_conecta(monkeypatch: pytest.MonkeyPatch) -> None:
    documentos, fragmentos = _corpus()
    capturado: dict[str, list[str]] = {}

    monkeypatch.setattr("src.ingest.validar_fragmentos", lambda *_a, **_k: None)
    monkeypatch.setattr("src.ingest.contrato_vectorial", _contrato)

    def embeddings(textos: list[str]) -> np.ndarray:
        capturado["textos"] = textos
        return np.vstack([_vector(0.3) for _ in textos])

    def conectar() -> None:
        raise AssertionError("No debe abrirse la conexión administrativa.")

    monkeypatch.setattr("src.ingest.generate_embeddings", embeddings)
    monkeypatch.setattr("src.ingest.conexion_admin", conectar)
    preparado = preparar_conjunto(documentos, fragmentos)
    assert capturado["textos"] == [fragmento.texto_embedding for fragmento in fragmentos]
    assert all(fila.texto != fila.texto_embedding for fila in preparado.filas)
    assert preparado.contrato.revision == MODEL_REVISION
    assert all(fila.seccion == "Alcance" for fila in preparado.filas)


def test_no_abre_conexion_si_falla_la_preparacion(monkeypatch: pytest.MonkeyPatch) -> None:
    def cargar() -> None:
        raise IngestaError("manifiesto inválido")

    def conectar() -> None:
        raise AssertionError("conexión administrativa")

    monkeypatch.setattr("src.ingest.cargar_corpus", cargar)
    monkeypatch.setattr("src.ingest.conexion_admin", conectar)
    estado = EstadoTransaccion()
    with pytest.raises(IngestaError, match="manifiesto"):
        ingerir(estado)
    assert estado.resultado == "fallida_antes_de_conectar"


def test_rechaza_empresa_inconsistente_y_embedding_invalido() -> None:
    documentos, fragmentos = _corpus()
    malo = documentos[0]
    incoherente = DocumentoNormalizado(
        metadatos=MetadatosDocumento(
            empresa_id=1,
            empresa_nombre="Otra empresa",
            documento_id=malo.metadatos.documento_id,
            titulo=malo.metadatos.titulo,
            version=malo.metadatos.version,
            categoria=malo.metadatos.categoria,
            formato=malo.metadatos.formato,
            ruta=malo.metadatos.ruta,
            origen=malo.metadatos.origen,
        ),
        texto=malo.texto,
        secciones=malo.secciones,
        numero_paginas=None,
        sha256=malo.sha256,
    )
    with pytest.raises(IngestaError, match="no coincide"):
        _validar_conjunto((incoherente, *documentos[1:]), fragmentos)
    with pytest.raises(IngestaError, match="norma"):
        _validar_embeddings(np.zeros((1, 384), dtype=np.float32), 1)
    with pytest.raises(IngestaError, match="float32"):
        _validar_embeddings(np.ones((1, 384), dtype=np.float64), 1)


def test_secuencia_solo_se_adelanta_si_esta_retrasada() -> None:
    assert reinicio_si_retrasada(1, False, None) is None
    assert reinicio_si_retrasada(1, False, 3) == 4
    assert reinicio_si_retrasada(10, True, 3) is None
    assert reinicio_si_retrasada(4, False, 3) is None


def test_idempotencia_conserva_identificador_y_embedding() -> None:
    preparado = _preparado()
    almacenado = (
        41,
        preparado.filas[0].chunk_id,
        preparado.filas[0].empresa_id,
        preparado.filas[0].documento_id,
        preparado.filas[0].seccion,
        preparado.filas[0].numero_seccion,
        preparado.filas[0].numero_fragmento,
        None,
        None,
        preparado.filas[0].texto,
        preparado.filas[0].texto_embedding,
        preparado.filas[0].tokens_texto,
        preparado.filas[0].tokens_embedding,
        preparado.filas[0].tokens_solapamiento,
        np.asarray(preparado.filas[0].embedding.to_list()) + 1e-8,
        "t0",
    )
    plan = planificar_fragmentos((almacenado,), (preparado.filas[0],))
    assert plan.conservar == (preparado.filas[0].chunk_id,)
    assert plan.insertar == ()
    assert plan.actualizar == ()
    assert plan.eliminar == ()
    assert embeddings_equivalentes(almacenado[14], preparado.filas[0].embedding)


def test_plan_elimina_solo_obsoletos_del_documento_procesado() -> None:
    preparado = _preparado()
    fila = preparado.filas[0]
    obsoleto = (
        7, "c" * 64, fila.empresa_id, fila.documento_id, "Antigua", 1, 2,
        None, None, "viejo", "encabezado\n\nviejo", 4, 8, 0, _vector(), "t0",
    )
    plan = planificar_fragmentos((obsoleto,), (fila,))
    assert plan.eliminar == ("c" * 64,)
    assert plan.insertar == (fila,)
    assert plan.conservar == ()


def test_huella_cambia_si_cambia_el_contenido() -> None:
    assert huella_filas(((1, "Hornos Alba"),)) != huella_filas(((1, "Otra"),))
    assert huella_filas(()) == huella_filas(())


def test_persistencia_idempotente_y_datos_ajenos(monkeypatch: pytest.MonkeyPatch) -> None:
    cursor = _CursorMemoria()
    _sembrar_contrato(cursor)
    cursor.empresas[9] = (9, "Ajena", "t-ajena")
    cursor.documentos[(9, "doc-ajeno")] = (
        9, "doc-ajeno", "Título", "1", "rrhh", "txt", "ajeno.txt",
        "nuevo", _HASH, None, "t-ajena",
    )
    cursor.fragmentos["d" * 64] = (
        90, "d" * 64, 9, "doc-ajeno", None, 1, 1, None, None,
        "ajeno", "Empresa: Ajena\n\najeno", 3, 6, 0, Vector(_vector(0.4)), "t-ajena",
    )
    preparado = _preparado()
    antes = {chunk: cursor.fragmentos[chunk] for chunk in cursor.fragmentos}
    primera = _persistir(_Conexion(cursor), preparado)  # type: ignore[arg-type]
    assert primera.documentos_insertados == 3
    assert primera.fragmentos_insertados == 3
    assert primera.fragmentos_conservados == 0
    ids_primera = {fila[0] for fila in cursor.fragmentos.values() if fila[2] != 9}
    secuencia = cursor.secuencias["public.fragmentos_id_seq"][:]
    segunda = _persistir(_Conexion(cursor), preparado)  # type: ignore[arg-type]
    assert segunda.documentos_conservados == 3
    assert segunda.fragmentos_conservados == 3
    assert segunda.fragmentos_insertados == 0
    assert segunda.fragmentos_eliminados == 0
    assert cursor.secuencias["public.fragmentos_id_seq"] == secuencia
    assert {fila[0] for fila in cursor.fragmentos.values() if fila[2] != 9} == ids_primera
    assert cursor.fragmentos["d" * 64] == antes["d" * 64]
    assert cursor.empresas[9][1] == "Ajena"
    assert all("split_part" not in consulta for consulta in cursor.consultas)
    assert all("TRUNCATE" not in consulta.upper() for consulta in cursor.consultas)
    assert any("OVERRIDING SYSTEM VALUE" in consulta for consulta in cursor.consultas)
    monkeypatch.setattr("src.ingest.conexion_admin", lambda: (_ for _ in ()).throw(AssertionError("no")))


def test_conflicto_de_empresa_aborta_sin_sobrescribir() -> None:
    cursor = _CursorMemoria()
    cursor.empresas[1] = (1, "Otra", "t0")

    class Conexion:
        def cursor(self) -> _CursorMemoria:
            return cursor

    with pytest.raises(IngestaError, match="otro nombre"):
        _registrar_empresas(cursor)
    assert cursor.empresas[1][1] == "Otra"


def test_rollback_y_confirmacion_incierta(monkeypatch: pytest.MonkeyPatch) -> None:
    eventos: list[str] = []

    @contextmanager
    def conexion() -> Iterator[object]:
        eventos.append("abre")
        try:
            yield object()
            eventos.append("commit")
        except Exception:
            eventos.append("rollback")
            raise

    documentos, fragmentos = _corpus()
    monkeypatch.setattr("src.ingest.validar_fragmentos", lambda *_a, **_k: None)
    monkeypatch.setattr("src.ingest.contrato_vectorial", _contrato)
    monkeypatch.setattr(
        "src.ingest.generate_embeddings",
        lambda textos: np.vstack([_vector() for _ in textos]),
    )
    monkeypatch.setattr("src.ingest.conexion_admin", conexion)
    monkeypatch.setattr(
        "src.ingest._persistir",
        lambda *_a, **_k: (_ for _ in ()).throw(IngestaError("verificación")),
    )
    estado = EstadoTransaccion()
    with pytest.raises(IngestaError):
        ingerir(estado)
    assert eventos == ["abre", "rollback"]
    assert estado.resultado == "revertida"

    def confirmar(conexion_abierta: object, _preparado: ConjuntoPreparado) -> Any:
        return type("Cuentas", (), {
            "documentos_insertados": 0,
            "documentos_actualizados": 0,
            "documentos_conservados": 3,
            "fragmentos_insertados": 0,
            "fragmentos_actualizados": 0,
            "fragmentos_eliminados": 0,
            "fragmentos_conservados": 3,
            "accion_contrato": "conservado",
        })()

    def conexion_que_falla_al_confirmar() -> Iterator[object]:
        @contextmanager
        def gestor() -> Iterator[object]:
            try:
                yield object()
            except Exception:
                eventos.append("rollback-tardio")
                raise
            raise RuntimeError("password=secreto host=127.0.0.1")

        return gestor()

    monkeypatch.setattr("src.ingest._persistir", confirmar)
    monkeypatch.setattr("src.ingest.conexion_admin", conexion_que_falla_al_confirmar)
    estado_incierto = EstadoTransaccion()
    with pytest.raises(RuntimeError):
        ingerir(estado_incierto)
    assert estado_incierto.resultado == "confirmacion_incierta"


def _vector_distinto() -> np.ndarray:
    base = np.arange(1, 385, dtype=np.float32)
    return (base / np.linalg.norm(base)).astype(np.float32)


def _documento_almacenado(
    fila: FilaDocumento,
    titulo: str | None = None,
    creado: str = "t-doc",
) -> tuple[Any, ...]:
    return (
        fila.empresa_id,
        fila.documento_id,
        fila.titulo if titulo is None else titulo,
        fila.version,
        fila.categoria,
        fila.formato,
        fila.ruta,
        fila.origen,
        fila.sha256,
        fila.numero_paginas,
        creado,
    )


def _fragmento_almacenado(
    fila: FilaFragmento,
    *,
    identificador: int = 41,
    texto: str | None = None,
    numero: int | None = None,
    embedding: Vector | None = None,
    creado: str = "t-frag",
    empresa_id: int | None = None,
    documento_id: str | None = None,
) -> tuple[Any, ...]:
    return (
        identificador,
        fila.chunk_id,
        fila.empresa_id if empresa_id is None else empresa_id,
        fila.documento_id if documento_id is None else documento_id,
        fila.seccion,
        fila.numero_seccion,
        fila.numero_fragmento if numero is None else numero,
        fila.pagina_inicio,
        fila.pagina_fin,
        fila.texto if texto is None else texto,
        fila.texto_embedding,
        fila.tokens_texto,
        fila.tokens_embedding,
        fila.tokens_solapamiento,
        fila.embedding if embedding is None else embedding,
        creado,
    )


def test_acepta_documento_id_compartido_por_distinta_empresa() -> None:
    documentos = (
        _documento(1, "doc-compartido"),
        _documento(2, "doc-compartido"),
        _documento(3, "doc-3"),
    )
    fragmentos = tuple(
        _fragmento(documento, chunk_id=f"{documento.metadatos.empresa_id:064x}")
        for documento in documentos
    )
    _validar_conjunto(documentos, fragmentos)


def test_rechaza_par_empresa_documento_duplicado() -> None:
    documentos = (
        _documento(1, "doc-1"),
        _documento(1, "doc-1"),
        _documento(2, "doc-2"),
        _documento(3, "doc-3"),
    )
    fragmentos = tuple(
        _fragmento(documento, chunk_id=f"{indice:064x}")
        for indice, documento in enumerate(documentos, start=1)
    )
    with pytest.raises(IngestaError, match="empresa 1"):
        _validar_conjunto(documentos, fragmentos)


def test_embeddings_equivalentes_exige_contrato_vectorial() -> None:
    unidad = Vector(_vector(0.2))
    assert embeddings_equivalentes(unidad, unidad)
    perturbado = np.asarray(unidad.to_list(), dtype=np.float32) + np.float32(1e-8)
    assert embeddings_equivalentes(perturbado, unidad)
    assert not embeddings_equivalentes(_vector_distinto(), unidad)
    assert not embeddings_equivalentes(np.ones(10, dtype=np.float32), unidad)
    assert not embeddings_equivalentes(np.ones((1, 384), dtype=np.float32), unidad)
    nan = _vector(0.2).copy()
    nan[0] = np.nan
    assert not embeddings_equivalentes(nan, unidad)
    infinito = _vector(0.2).copy()
    infinito[1] = np.inf
    assert not embeddings_equivalentes(infinito, unidad)
    norma_incorrecta = np.full(384, 0.01, dtype=np.float32)
    assert not embeddings_equivalentes(norma_incorrecta, unidad)
    assert not embeddings_equivalentes(Vector(norma_incorrecta), Vector(norma_incorrecta))


def test_select_con_join_cualifica_las_columnas() -> None:
    """Inspecciona el SQL emitido. No demuestra su ejecución en PostgreSQL."""
    cursor = _CursorMemoria()
    _persistir(_Conexion(cursor), _preparado())  # type: ignore[arg-type]
    documentos = [
        consulta for consulta in cursor.consultas
        if "FROM public.documentos AS d" in consulta and "JOIN (VALUES" in consulta
    ]
    fragmentos = [
        consulta for consulta in cursor.consultas
        if "FROM public.fragmentos AS f" in consulta and "JOIN (VALUES" in consulta
    ]
    assert documentos and fragmentos
    assert all("SELECT d.empresa_id, d.documento_id, d.titulo" in consulta for consulta in documentos)
    assert all("SELECT f.id, f.chunk_id, f.empresa_id" in consulta for consulta in fragmentos)
    assert all("SELECT empresa_id," not in consulta for consulta in documentos)
    assert all("SELECT id, chunk_id," not in consulta for consulta in fragmentos)


def test_actualiza_documento_y_conserva_el_ausente() -> None:
    cursor = _CursorMemoria()
    preparado = _preparado()
    fila = preparado.documentos[0]
    cursor.documentos[(fila.empresa_id, fila.documento_id)] = _documento_almacenado(
        fila, titulo="Título antiguo", creado="creado-doc"
    )
    ausente = (
        1, "ausente", "No está en el manifiesto", "1.0", "rrhh", "txt",
        "ausente.txt", "nuevo", _HASH, None, "creado-ausente",
    )
    cursor.documentos[(1, "ausente")] = ausente
    cuentas = _persistir(_Conexion(cursor), preparado)  # type: ignore[arg-type]
    assert cuentas.documentos_actualizados == 1
    assert cuentas.documentos_insertados == 2
    actualizado = cursor.documentos[(fila.empresa_id, fila.documento_id)]
    assert actualizado[2] == fila.titulo
    assert actualizado[-1] == "creado-doc"
    assert cursor.documentos[(1, "ausente")] == ausente
    assert all("DELETE FROM public.documentos" not in consulta for consulta in cursor.consultas)


def test_actualiza_fragmento_y_conserva_embedding_equivalente() -> None:
    cursor = _CursorMemoria()
    _sembrar_contrato(cursor)
    preparado = _preparado()
    fila = preparado.filas[0]
    cursor.fragmentos[fila.chunk_id] = _fragmento_almacenado(
        fila, texto="texto anterior", creado="creado-frag"
    )
    cuentas = _persistir(_Conexion(cursor), preparado)  # type: ignore[arg-type]
    assert cuentas.fragmentos_actualizados == 1
    guardado = cursor.fragmentos[fila.chunk_id]
    assert guardado[0] == 41
    assert guardado[9] == fila.texto
    assert guardado[15] == "creado-frag"
    assert np.array_equal(np.asarray(guardado[14].to_list()), np.asarray(fila.embedding.to_list()))
    actualizaciones = [
        consulta for consulta in cursor.consultas if "UPDATE public.fragmentos" in consulta
    ]
    assert actualizaciones
    assert all(" embedding = %s" not in consulta for consulta in actualizaciones)


def test_elimina_obsoleto_e_inserta_el_fragmento_nuevo() -> None:
    cursor = _CursorMemoria()
    _sembrar_contrato(cursor)
    preparado = _preparado()
    fila = preparado.filas[0]
    obsoleto = "c" * 64
    cursor.fragmentos[obsoleto] = (
        7, obsoleto, fila.empresa_id, fila.documento_id, "Antigua", 1, 2,
        None, None, "viejo", "encabezado\n\nviejo", 4, 8, 0, Vector(_vector()), "t-viejo",
    )
    cuentas = _persistir(_Conexion(cursor), preparado)  # type: ignore[arg-type]
    assert cuentas.fragmentos_eliminados == 1
    assert cuentas.fragmentos_insertados == 3
    assert obsoleto not in cursor.fragmentos
    assert cursor.fragmentos[fila.chunk_id][0] != 7
    assert cursor.fragmentos[fila.chunk_id][9] == fila.texto


def test_rechaza_chunk_id_y_posicion_incoherentes_sin_sobrescribir() -> None:
    preparado = _preparado()
    fila = preparado.filas[0]
    conflicto = _CursorMemoria()
    _sembrar_contrato(conflicto)
    conflicto.fragmentos[fila.chunk_id] = _fragmento_almacenado(
        fila, empresa_id=9, documento_id="otro", creado="ajeno"
    )
    with pytest.raises(IngestaError, match="documento ajeno"):
        _persistir(_Conexion(conflicto), preparado)  # type: ignore[arg-type]
    assert conflicto.fragmentos[fila.chunk_id][2:] == _fragmento_almacenado(
        fila, empresa_id=9, documento_id="otro", creado="ajeno"
    )[2:]

    posicion = _CursorMemoria()
    _sembrar_contrato(posicion)
    posicion.fragmentos[fila.chunk_id] = _fragmento_almacenado(fila, numero=9, creado="fijo")
    with pytest.raises(IngestaError, match="posición"):
        _persistir(_Conexion(posicion), preparado)  # type: ignore[arg-type]
    assert posicion.fragmentos[fila.chunk_id][6] == 9
    assert posicion.fragmentos[fila.chunk_id][15] == "fijo"


def test_detecta_modificacion_inesperada_de_un_registro_ajeno(monkeypatch: pytest.MonkeyPatch) -> None:
    cursor = _CursorMemoria()
    _sembrar_contrato(cursor)
    cursor.fragmentos["d" * 64] = (
        90, "d" * 64, 9, "doc-ajeno", None, 1, 1, None, None,
        "ajeno", "Empresa: Ajena\n\najeno", 3, 6, 0, Vector(_vector(0.4)), "t-ajena",
    )
    def sincronizar(cursor_abierto: _CursorMemoria, preparado: ConjuntoPreparado, empresas: int) -> Any:
        cuentas = _sincronizar(cursor_abierto, preparado, empresas)
        fila = cursor_abierto.fragmentos["d" * 64]
        cursor_abierto.fragmentos["d" * 64] = (*fila[:9], "mutado", *fila[10:])
        return cuentas

    monkeypatch.setattr("src.ingest._sincronizar", sincronizar)
    with pytest.raises(IngestaError, match="ajenos"):
        _persistir(_Conexion(cursor), _preparado())  # type: ignore[arg-type]


def test_rechaza_identidad_o_base_de_datos_incorrectas() -> None:
    for identidad in (
        ("otro", "rag_admin", "rag_corrective", True),
        ("rag_admin", "otro", "rag_corrective", True),
        ("rag_admin", "rag_admin", "rag_multitenant", True),
        ("rag_admin", "rag_admin", "rag_chatbot", True),
    ):
        cursor = _CursorMemoria()
        cursor.identidad = identidad
        with pytest.raises(IngestaError, match="identidad administrativa"):
            _exigir_rol_administrativo(cursor)  # type: ignore[arg-type]


def test_secuencias_inicial_adelantada_retrasada_y_sin_cambios() -> None:
    """El doble simula last_value; no ejecuta ALTER SEQUENCE en PostgreSQL."""
    inicial = _CursorMemoria()
    _persistir(_Conexion(inicial), _preparado())  # type: ignore[arg-type]
    assert inicial.secuencias["public.empresas_id_seq"] == [4, False]
    assert inicial.secuencias["public.fragmentos_id_seq"] == [3, True]
    empresas = inicial.secuencias["public.empresas_id_seq"][:]
    fragmentos = inicial.secuencias["public.fragmentos_id_seq"][:]
    _persistir(_Conexion(inicial), _preparado())  # type: ignore[arg-type]
    assert inicial.secuencias["public.empresas_id_seq"] == empresas
    assert inicial.secuencias["public.fragmentos_id_seq"] == fragmentos

    adelantada = _CursorMemoria()
    adelantada.secuencias["public.empresas_id_seq"] = [20, True]
    adelantada.secuencias["public.fragmentos_id_seq"] = [50, True]
    _persistir(_Conexion(adelantada), _preparado())  # type: ignore[arg-type]
    assert adelantada.secuencias["public.empresas_id_seq"] == [20, True]
    assert adelantada.secuencias["public.fragmentos_id_seq"] == [53, True]
    assert all(
        "ALTER SEQUENCE public.empresas_id_seq" not in consulta
        and "ALTER SEQUENCE public.fragmentos_id_seq" not in consulta
        for consulta in adelantada.consultas
    )

    retrasada = _CursorMemoria()
    _sembrar_contrato(retrasada)
    retrasada.empresas.update({empresa_id: (empresa_id, nombre, "t0") for empresa_id, nombre in EMPRESAS_ESPERADAS.items()})
    preparado = _preparado()
    retrasada.fragmentos[preparado.filas[0].chunk_id] = _fragmento_almacenado(
        preparado.filas[0], identificador=40
    )
    retrasada.secuencias["public.empresas_id_seq"] = [1, False]
    retrasada.secuencias["public.fragmentos_id_seq"] = [1, False]
    _persistir(_Conexion(retrasada), preparado)  # type: ignore[arg-type]
    assert retrasada.secuencias["public.empresas_id_seq"] == [4, False]
    assert retrasada.fragmentos[preparado.filas[0].chunk_id][0] == 40
    assert retrasada.secuencias["public.fragmentos_id_seq"] == [42, True]


def test_no_imprime_datos_sensibles() -> None:
    mensaje = _mensaje_sin_secreto(RuntimeError("password=secreto dbname=rag_corrective"))
    assert "secreto" not in mensaje
    assert "rag_corrective" not in mensaje
    assert "rag_chatbot" not in mensaje
    assert "RuntimeError" in mensaje


def test_fuentes_sin_codificacion_obsoleta() -> None:
    texto = Path(__file__).resolve().parents[1].joinpath("src", "ingest.py").read_text(encoding="utf-8")
    assert "SEPARADOR_DOCUMENTO" not in texto
    assert "split_part" not in texto
    assert "setval" not in texto
    assert "TRUNCATE" not in texto
    assert "cargar_empresas" not in texto
    assert "fragmentar_empresas" not in texto


def test_documentos_modificados_no_borran_ausentes() -> None:
    preparado = _preparado()
    fila = preparado.documentos[0]
    almacenado = (
        fila.empresa_id, fila.documento_id, "Título antiguo", fila.version,
        fila.categoria, fila.formato, fila.ruta, fila.origen, fila.sha256,
        None, "t0",
    )
    plan = planificar_documentos((almacenado,), (fila,))
    assert plan.actualizar == (fila,)
    assert plan.insertar == ()
    assert TOLERANCIA_EMBEDDING == 1e-5


def test_registra_el_contrato_vacio_y_lo_conserva() -> None:
    """El doble no valida PostgreSQL: solo el orden y la ausencia de UPDATE."""
    cursor = _CursorMemoria()
    preparado = _preparado()
    primera = _persistir(_Conexion(cursor), preparado)  # type: ignore[arg-type]
    assert primera.accion_contrato == "registrado"
    assert cursor.contratos[1][0] == 1
    assert cursor.contratos[1][7] == "t-contrato"
    creado = cursor.contratos[1]
    segunda = _persistir(_Conexion(cursor), preparado)  # type: ignore[arg-type]
    assert segunda.accion_contrato == "conservado"
    assert cursor.contratos[1] == creado
    bloqueos = [consulta for consulta in cursor.consultas if consulta.startswith("LOCK TABLE")]
    assert bloqueos
    assert bloqueos[0].index("contrato_vectorial") < bloqueos[0].index("empresas")
    assert all(
        "UPDATE public.contrato_vectorial" not in consulta
        and "DELETE FROM public.contrato_vectorial" not in consulta
        for consulta in cursor.consultas
    )


def test_conserva_created_at_de_un_contrato_identico() -> None:
    cursor = _CursorMemoria()
    _sembrar_contrato(cursor, creado="creado-original")
    cuentas = _persistir(_Conexion(cursor), _preparado())  # type: ignore[arg-type]
    assert cuentas.accion_contrato == "conservado"
    assert cursor.contratos[1][7] == "creado-original"
    assert not any("INSERT INTO public.contrato_vectorial" in consulta for consulta in cursor.consultas)


@pytest.mark.parametrize(
    "campo",
    ["modelo", "revision", "dimensiones", "longitud_maxima", "tipo_datos", "normalizacion"],
)
def test_rechaza_contrato_distinto_sin_reescribirlo(campo: str) -> None:
    valores = {
        "modelo": "otro-modelo",
        "revision": "a" * 40,
        "dimensiones": 384,
        "longitud_maxima": 128,
        "tipo_datos": "float32",
        "normalizacion": "l2",
    }
    valores[campo] = 256 if campo in {"dimensiones", "longitud_maxima"} else f"distinto-{campo}"
    cursor = _CursorMemoria()
    _sembrar_contrato(cursor, contrato=replace(_contrato(), **{campo: valores[campo]}), creado="fijo")
    with pytest.raises(IngestaError, match=campo) as fallo:
        _registrar_contrato(cursor, _contrato())  # type: ignore[arg-type]
    assert "reindexación explícitas" in str(fallo.value)
    assert cursor.contratos[1][7] == "fijo"
    assert not any("UPDATE public.contrato_vectorial" in consulta for consulta in cursor.consultas)

    con_fragmentos = _CursorMemoria()
    _sembrar_contrato(
        con_fragmentos,
        contrato=replace(_contrato(), **{campo: valores[campo]}),
        creado="fijo",
    )
    con_fragmentos.fragmentos["e" * 64] = (1, "e" * 64)
    with pytest.raises(IngestaError, match=campo):
        _persistir(_Conexion(con_fragmentos), _preparado())  # type: ignore[arg-type]
    assert con_fragmentos.contratos[1][7] == "fijo"
    assert "e" * 64 in con_fragmentos.fragmentos


def test_rechaza_fragmentos_sin_contrato_sin_atribuir_identidad() -> None:
    cursor = _CursorMemoria()
    cursor.fragmentos["f" * 64] = (3, "f" * 64)
    with pytest.raises(IngestaError, match="sin contrato"):
        _registrar_contrato(cursor, _contrato())  # type: ignore[arg-type]
    assert cursor.contratos == {}
    assert not any("INSERT INTO public.contrato_vectorial" in consulta for consulta in cursor.consultas)


def test_rechaza_contrato_adicional_y_un_cambio_durante_la_transaccion() -> None:
    extra = _CursorMemoria()
    extra.contratos_extra = 1
    with pytest.raises(IngestaError, match="como máximo"):
        _registrar_contrato(extra, _contrato())  # type: ignore[arg-type]
    assert extra.contratos == {}

    cursor = _CursorMemoria()

    def alterar(cursor_abierto: _CursorMemoria, contrato: ContratoVectorial) -> Any:
        estado = _registrar_contrato(cursor_abierto, contrato)  # type: ignore[arg-type]
        fila = cursor_abierto.contratos[1]
        cursor_abierto.contratos[1] = (*fila[:7], "alterado")
        return estado

    # La verificación final debe ver el created_at original, no uno reescrito.
    from src import ingest as modulo

    original = modulo._registrar_contrato
    modulo._registrar_contrato = alterar  # type: ignore[method-assign]
    try:
        with pytest.raises(IngestaError, match="cambió durante la transacción"):
            _persistir(_Conexion(cursor), _preparado())  # type: ignore[arg-type]
    finally:
        modulo._registrar_contrato = original


def test_resumen_distingue_contrato_registrado_y_conservado() -> None:
    preparado = _preparado()
    for accion in ("registrado", "conservado"):
        cuentas = CuentasIngesta(
            empresas_insertadas=0,
            documentos_insertados=0,
            documentos_actualizados=0,
            documentos_conservados=3,
            fragmentos_insertados=0,
            fragmentos_actualizados=0,
            fragmentos_eliminados=0,
            fragmentos_conservados=3,
            accion_contrato=accion,
        )
        assert _resumen(preparado, cuentas, 0.2).accion_contrato == accion
