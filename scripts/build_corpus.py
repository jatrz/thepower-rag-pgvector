"""Construye el corpus documental ficticio de Enterprise RAG v2.

Uso, desde la raíz de thepower-rag-pgvector:

    py -3 scripts/build_corpus.py

Crea o actualiza únicamente data/corpus/. Lee los JSON de data/ para
reproducir sin cambios los nueve documentos existentes y no los modifica.
No instala dependencias, no genera embeddings y no ejecuta la ingesta.

Los PDF se escriben con la biblioteca estándar, en fuentes Type1 y
codificación WinAnsi, para que el texto sea seleccionable y extraíble.
La comprobación de extracción usa pypdf si ya está instalado; este script
no lo instala ni lo añade a requirements.txt.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CORPUS = RAIZ / "data" / "corpus"
VERSION = "1.0"
MIN_PALABRAS = 300
MAX_PALABRAS = 500

PAGE_W = 595
PAGE_H = 842
LEFT = 56
RIGHT = 539
BOTTOM = 58


def palabras(texto: str) -> int:
    return len(texto.split())


def normalizar(texto: str) -> str:
    return " ".join(texto.split())


def dentro_del_corpus(ruta: Path) -> None:
    destino = ruta.resolve()
    base = CORPUS.resolve()
    if destino != base and base not in destino.parents:
        raise RuntimeError(f"Ruta fuera del corpus: {ruta}")


# Anchos AFM aproximados de Helvetica, en milésimas de em.
_ANCHOS = {
    " ": 278,
    "i": 222,
    "í": 278,
    "l": 222,
    "I": 278,
    "j": 222,
    "f": 278,
    "t": 278,
    "r": 333,
    "s": 500,
    ".": 278,
    ",": 278,
    ":": 278,
    ";": 278,
    "'": 191,
    '"': 355,
    "-": 333,
    "–": 500,
    "(": 333,
    ")": 333,
    "/": 278,
    "1": 556,
    "a": 556,
    "á": 556,
    "b": 556,
    "c": 500,
    "d": 556,
    "e": 556,
    "é": 556,
    "g": 556,
    "h": 556,
    "m": 833,
    "n": 556,
    "ñ": 556,
    "o": 556,
    "ó": 556,
    "p": 556,
    "q": 556,
    "u": 556,
    "ú": 556,
    "ü": 556,
    "v": 500,
    "w": 722,
    "x": 500,
    "y": 500,
    "z": 500,
    "A": 667,
    "Á": 667,
    "B": 667,
    "C": 722,
    "D": 722,
    "E": 667,
    "É": 667,
    "F": 611,
    "G": 778,
    "H": 722,
    "J": 500,
    "K": 667,
    "L": 556,
    "M": 833,
    "N": 722,
    "Ñ": 722,
    "O": 778,
    "Ó": 778,
    "P": 667,
    "Q": 778,
    "R": 722,
    "S": 667,
    "T": 611,
    "U": 722,
    "Ú": 722,
    "V": 667,
    "W": 944,
    "X": 667,
    "Y": 667,
    "Z": 611,
}


def ancho(texto: str, tamano: float, negrita: bool) -> float:
    factor = 1.08 if negrita else 1.0
    total = 0.0
    for caracter in texto:
        mil = _ANCHOS.get(caracter, _ANCHOS.get(caracter.lower(), 580))
        total += mil * factor * tamano / 1000
    return total


def partir_lineas(texto: str, tamano: float, negrita: bool, maximo: float) -> list[str]:
    palabras_texto = texto.split()
    if not palabras_texto:
        return []
    lineas: list[str] = []
    actual = palabras_texto[0]
    for palabra in palabras_texto[1:]:
        candidato = f"{actual} {palabra}"
        if ancho(candidato, tamano, negrita) <= maximo:
            actual = candidato
        else:
            lineas.append(actual)
            actual = palabra
    lineas.append(actual)
    return lineas


def literal_pdf(texto: str) -> bytes:
    try:
        bruto = texto.encode("cp1252")
    except UnicodeEncodeError as error:
        raise RuntimeError(f"Carácter no representable en WinAnsi: {texto!r}") from error
    salida = bytearray(b"(")
    for byte in bruto:
        if byte in b"\\()":
            salida.extend(b"\\" + bytes([byte]))
        else:
            salida.append(byte)
    salida.append(ord(")"))
    return bytes(salida)


def literal_utf16(texto: str) -> bytes:
    codificado = b"\xfe\xff" + texto.encode("utf-16-be")
    return b"<" + codificado.hex().encode("ascii") + b">"


class DocumentoPdf:
    def __init__(self, empresa: str, titulo: str, identificador: str, version: str) -> None:
        self.empresa = empresa
        self.titulo = titulo
        self.identificador = identificador
        self.version = version
        self._paginas: list[bytearray] = []
        self._flujo = bytearray()
        self._y = 0.0
        self._nueva_pagina()

    def _nueva_pagina(self) -> None:
        if self._flujo:
            self._paginas.append(self._flujo)
        self._flujo = bytearray()
        self._flujo.extend(b"0.94 0.95 0.96 rg\n0 778 595 64 re f\n")
        self._flujo.extend(b"0.16 0.28 0.42 RG\n1.2 w\n56 778 m 539 778 l S\n")
        self._texto(self.empresa, 11, True, 814, "0.12 0.24 0.38")
        self._texto(self.titulo, 9, False, 800, "0.20 0.24 0.30")
        self._texto(
            f"Identificador {self.identificador}  ·  Versión {self.version}",
            8,
            False,
            788,
            "0.28 0.32 0.38",
        )
        self._y = 748

    def _texto(self, texto: str, tamano: float, negrita: bool, y: float, color: str) -> None:
        fuente = b"/F2" if negrita else b"/F1"
        self._flujo.extend(
            f"BT {color} rg {fuente.decode()} {tamano:.2f} Tf 1 0 0 1 {LEFT:.2f} {y:.2f} Tm ".encode(
                "ascii"
            )
            + literal_pdf(texto)
            + b" Tj ET\n"
        )

    def _espacio(self, alto: float) -> None:
        if self._y - alto < BOTTOM:
            self._nueva_pagina()

    def _parrafo(self, texto: str, tamano: float, negrita: bool, color: str, interlineado: float) -> None:
        fuente = b"/F2" if negrita else b"/F1"
        maximo = RIGHT - LEFT
        for linea in partir_lineas(texto, tamano, negrita, maximo):
            self._espacio(interlineado)
            self._flujo.extend(
                f"BT {color} rg {fuente.decode()} {tamano:.2f} Tf 1 0 0 1 {LEFT:.2f} {self._y:.2f} Tm ".encode(
                    "ascii"
                )
                + literal_pdf(linea + " ")
                + b" Tj ET\n"
            )
            self._y -= interlineado

    def metadatos(self, categoria: str) -> None:
        self._parrafo(self.titulo, 16, True, "0.10 0.16 0.26", 22)
        self._y -= 4
        for linea in (
            f"Empresa: {self.empresa}",
            f"Identificador documental: {self.identificador}",
            f"Versión documental: {self.version}",
            f"Categoría: {categoria}",
            "Naturaleza: documento interno ficticio. No constituye asesoramiento jurídico.",
        ):
            self._parrafo(linea, 9, False, "0.22 0.26 0.32", 13)
        self._y -= 6
        self._flujo.extend(
            f"0.75 0.78 0.82 RG\n0.6 w\n56 {self._y:.2f} m 539 {self._y:.2f} l S\n".encode("ascii")
        )
        self._y -= 16

    def seccion(self, numero: int, titulo: str, parrafos: tuple[str, ...]) -> None:
        self._espacio(42)
        self._parrafo(f"{numero}. {titulo}", 12, True, "0.12 0.24 0.38", 16)
        self._y -= 2
        for parrafo in parrafos:
            self._parrafo(parrafo, 10.5, False, "0.12 0.12 0.14", 14.5)
            self._y -= 6

    def bytes(self) -> bytes:
        if self._flujo:
            self._paginas.append(self._flujo)
            self._flujo = bytearray()
        total = len(self._paginas)
        contenidos = []
        for indice, pagina in enumerate(self._paginas, 1):
            pie = bytearray()
            pie.extend(b"0.75 0.78 0.82 RG\n0.6 w\n56 46 m 539 46 l S\n")
            pie.extend(
                b"BT 0.35 0.38 0.42 rg /F1 8 Tf 1 0 0 1 56 32 Tm "
                + literal_pdf(
                    f"{self.identificador}  ·  versión {self.version}  ·  documento interno ficticio"
                )
                + b" Tj ET\n"
            )
            pie.extend(
                b"BT 0.35 0.38 0.42 rg /F1 8 Tf 1 0 0 1 500 32 Tm "
                + literal_pdf(f"{indice}/{total}")
                + b" Tj ET\n"
            )
            contenidos.append(bytes(pagina) + bytes(pie))
        return _ensamblar_pdf(self.titulo, self.empresa, self.identificador, contenidos)


def _ensamblar_pdf(titulo: str, empresa: str, identificador: str, contenidos: list[bytes]) -> bytes:
    objetos: list[bytes] = [b""]
    objetos.append(b"<< /Type /Catalog /Pages 2 0 R /Lang (es-ES) >>")
    objetos.append(b"")  # pages, se completa al conocer los hijos
    objetos.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    objetos.append(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"
    )
    info = (
        b"<< /Title "
        + literal_utf16(titulo)
        + b" /Author "
        + literal_utf16(empresa)
        + b" /Subject "
        + literal_utf16(identificador)
        + b" /Producer (scripts/build_corpus.py) >>"
    )
    objetos.append(info)
    hijos = []
    for contenido in contenidos:
        pagina = len(objetos)
        objetos.append(b"")
        flujo = len(objetos)
        objetos.append(b"<< /Length %d >>\nstream\n" % len(contenido) + contenido + b"\nendstream")
        objetos[pagina] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] "
            f"/Contents {flujo} 0 R /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>"
        ).encode("ascii")
        hijos.append(f"{pagina} 0 R".encode("ascii"))
    objetos[2] = b"<< /Type /Pages /Kids [" + b" ".join(hijos) + f"] /Count {len(contenidos)} >>".encode(
        "ascii"
    )

    # El octeto nulo marca el archivo como binario para Git y evita que
    # autocrlf altere los saltos de línea obligatorios de la tabla xref.
    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\x00\n")
    desplazamientos = [0]
    for numero, objeto in enumerate(objetos):
        if numero == 0:
            continue
        desplazamientos.append(len(pdf))
        pdf.extend(f"{numero} 0 obj\n".encode("ascii"))
        pdf.extend(objeto)
        pdf.extend(b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(objetos)}\n".encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for desplazamiento in desplazamientos[1:]:
        pdf.extend(f"{desplazamiento:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer << /Size {len(objetos)} /Root 1 0 R /Info 5 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(pdf)


SECCIONES_EXISTENTES = {
    "ha-vacaciones": (
        "Ámbito y finalidad",
        "Saldo anual",
        "Solicitud y límites de ausencia",
        "Traslado, cese y permisos distintos",
    ),
    "ha-turnos": (
        "Turnos y pausa",
        "Planificación y cambios",
        "Noches y fichaje",
        "Festivos",
    ),
    "ha-seguridad-alimentaria": (
        "Higiene personal",
        "Controles y alérgenos",
        "Estado de salud",
        "No conformidades",
    ),
    "cs-vacaciones": (
        "Ámbito y finalidad",
        "Cupo y libre disposición",
        "Solicitud y cobertura",
        "Cese y permisos distintos",
    ),
    "cs-guarderia": (
        "Naturaleza de la ayuda",
        "Importe y límites",
        "Solicitud",
        "Suspensión",
    ),
    "cs-formacion": (
        "Plan anual",
        "Horas mínimas",
        "Oferta y autorizaciones",
        "Registro y seguimiento",
    ),
    "rn-vacaciones": (
        "Ámbito y finalidad",
        "Saldo anual",
        "Solicitud y cobertura",
        "Traslado y normas relacionadas",
    ),
    "rn-dietas": (
        "Ámbito",
        "Dietas",
        "Kilometraje y peajes",
        "Partes y pago",
    ),
    "rn-teletrabajo": (
        "Ámbito",
        "Solicitud y jornadas",
        "Medios y confidencialidad",
        "Condiciones y revisión",
    ),
}

CATEGORIAS_EXISTENTES = {
    "ha-vacaciones": "vacaciones",
    "ha-turnos": "turnos",
    "ha-seguridad-alimentaria": "seguridad_alimentaria",
    "cs-vacaciones": "vacaciones",
    "cs-guarderia": "guarderia",
    "cs-formacion": "formacion",
    "rn-vacaciones": "vacaciones",
    "rn-dietas": "dietas",
    "rn-teletrabajo": "teletrabajo",
}

ARCHIVOS_EXISTENTES = {
    "ha-vacaciones": ("hornos_alba/01_vacaciones.pdf", "pdf"),
    "ha-turnos": ("hornos_alba/02_turnos.md", "markdown"),
    "ha-seguridad-alimentaria": ("hornos_alba/03_seguridad_alimentaria.pdf", "pdf"),
    "cs-vacaciones": ("clinica_sonrisa/01_vacaciones.md", "markdown"),
    "cs-guarderia": ("clinica_sonrisa/02_guarderia.md", "markdown"),
    "cs-formacion": ("clinica_sonrisa/03_formacion.md", "markdown"),
    "rn-vacaciones": ("ruta_norte/01_vacaciones.md", "markdown"),
    "rn-dietas": ("ruta_norte/02_dietas.md", "markdown"),
    "rn-teletrabajo": ("ruta_norte/03_teletrabajo.md", "markdown"),
}


def documentos_nuevos() -> list[dict]:
    return [
        {
            "empresa_id": 1,
            "empresa_nombre": "Hornos Alba",
            "documento_id": "ha-permisos-licencias",
            "titulo": "Permisos y licencias",
            "version": VERSION,
            "categoria": "permisos_licencias",
            "formato": "pdf",
            "ruta": "hornos_alba/04_permisos_licencias.pdf",
            "origen": "nuevo",
            "secciones": (
                (
                    "Ámbito",
                    (
                        "Hornos Alba regula los permisos y las licencias como ausencias distintas del saldo de vacaciones. Los permisos por matrimonio, mudanza o deber inexcusable se tramitan aparte y no reducen el cupo de veintitrés días laborables. El trámite es interno: no sustituye el convenio del sector ni constituye asesoramiento jurídico.",
                    ),
                ),
                (
                    "Matrimonio y pareja de hecho",
                    (
                        "El permiso por matrimonio o por inscripción de pareja de hecho es de quince días naturales consecutivos y no puede partirse ni cambiarse por dinero. Se anota en el parte de planificación con al menos diez días naturales de antelación. La jefatura de turno confirma la cobertura en tres días laborables. En julio, agosto y la semana anterior a Navidad computa en el límite del treinta por ciento de ausencias simultáneas de cada línea. Esos quince días no descuentan vacaciones.",
                    ),
                ),
                (
                    "Mudanza y deber inexcusable",
                    (
                        "La mudanza da derecho a un día laborable, una sola vez por año natural, entre los cinco días naturales anteriores al cambio de domicilio y los diez posteriores. En los diez días laborables siguientes se entrega a Recursos Humanos un justificante del nuevo domicilio. Si coincide con un festivo local ya cubierto por el cuadrante, no se traslada. El deber inexcusable autoriza solo el tiempo indispensable acreditado con la citación. Si ocupa un turno completo, la jefatura reorganiza el relevo el mismo día. Ninguno de estos permisos reduce las vacaciones ni autoriza por sí solo una doble jornada.",
                    ),
                ),
                (
                    "Consultas médicas",
                    (
                        "Las consultas médicas propias permiten hasta cuatro horas retribuidas por cita, con un máximo de dieciséis horas por trimestre natural. Se avisa antes del turno, salvo urgencia, y el justificante se entrega en dos días laborables. Si la ausencia supera la mitad del turno, cuenta para la cobertura de la línea. Fiebre, vómitos, diarrea o una herida abierta en las manos no usan este cauce: no se manipula alimento y se avisa de inmediato a la jefatura de turno.",
                    ),
                ),
                (
                    "Licencia no retribuida",
                    (
                        "La licencia no retribuida dura entre cinco y veinte días laborables. Exige doce meses de antigüedad, treinta días naturales de preaviso y confirmación escrita de la cobertura. No se concede en julio, agosto ni en la semana anterior a Navidad, y solo puede haber una persona por línea. No crea vacaciones adicionales ni permite acumular la pausa de veinte minutos al final de la jornada.",
                    ),
                ),
                (
                    "Registro y límites operativos",
                    (
                        "Recursos Humanos archiva la resolución con el parte de planificación. Una denegación indica el motivo y admite una sola revisión si hay documentación nueva en cinco días laborables. Estos permisos no modifican el fichaje ni la prohibición de dobles jornadas. Solo una avería grave o un pico imprevisto de pedidos puede justificar una doble jornada, y la hora extraordinaria se compensa preferentemente con descanso.",
                    ),
                ),
            ),
        },
        {
            "empresa_id": 1,
            "empresa_nombre": "Hornos Alba",
            "documento_id": "ha-incorporacion",
            "titulo": "Incorporación de empleados",
            "version": VERSION,
            "categoria": "incorporacion",
            "formato": "markdown",
            "ruta": "hornos_alba/05_incorporacion.md",
            "origen": "nuevo",
            "secciones": (
                (
                    "Sesión de acogida",
                    (
                        "La incorporación en Hornos Alba ordena el alta de obrador, expedición y oficinas antes de que la persona asuma una tarea autónoma. La acogida dura seis horas, se programa en una mañana anterior al primer turno operativo y no cuenta como jornada de producción ni como noche trabajada. Asisten la persona incorporada, Recursos Humanos y la jefatura del centro, que revisan el contrato, el calendario individual y el centro asignado. Esta guía es organizativa y no constituye asesoramiento jurídico.",
                    ),
                ),
                (
                    "Prueba y vacaciones",
                    (
                        "El periodo de prueba interno es de dos meses en el contrato indefinido y de un mes en el temporal de duración superior a seis meses. Se observan el fichaje, la pausa y las normas de elaboración, sin modificar el saldo de vacaciones. Ese saldo alcanza solo a quien mantiene un contrato indefinido o temporal de duración superior a seis meses. Un contrato de seis meses o menos no entra en el cupo por el alta. Si después supera ese umbral, el derecho se calcula de forma proporcional a los meses efectivamente trabajados.",
                    ),
                ),
                (
                    "Uniforme y primera entrada",
                    (
                        "Antes del primer turno en elaboración se entregan dos uniformes de uso exclusivo, una cofia y calzado antideslizante. No se manipula masa, relleno ni producto terminado hasta firmar la inducción de seguridad alimentaria. Joyas, esmalte de uñas y dispositivos personales quedan fuera de la zona de elaboración. Oficinas recibe el acceso a las aplicaciones internas en dos días laborables desde el alta.",
                    ),
                ),
                (
                    "Turno, fichaje y referencia",
                    (
                        "El fichaje se practica el primer día operativo y cualquier incidencia de entrada o salida se corrige el mismo día mediante un parte firmado. La planificación de la semana siguiente se consulta los jueves antes de las catorce horas. Un cambio de turno exige cuarenta y ocho horas de preaviso y el visto bueno de la jefatura de producción. Durante quince días naturales hay una persona de referencia. No puede autorizar que se omita la pausa de veinte minutos ni que fermentación y hornos encadenen más de cinco noches consecutivas.",
                    ),
                ),
                (
                    "Cierre de la primera semana",
                    (
                        "Al cerrar la primera semana, la jefatura anota en la ficha AC-HA las tareas observadas y las entregas pendientes de uniforme o de formación. La ficha no recoge diagnósticos ni se publica en el tablón. Fiebre, vómitos, diarrea o una herida abierta en las manos se comunican de inmediato y impiden manipular alimento, sin esperar a ese cierre.",
                    ),
                ),
            ),
        },
        {
            "empresa_id": 1,
            "empresa_nombre": "Hornos Alba",
            "documento_id": "ha-formacion",
            "titulo": "Formación y desarrollo profesional",
            "version": VERSION,
            "categoria": "formacion",
            "formato": "markdown",
            "ruta": "hornos_alba/06_formacion.md",
            "origen": "nuevo",
            "secciones": (
                (
                    "Plan anual",
                    (
                        "Hornos Alba organiza la formación para que obrador, expedición y oficinas compartan criterios de elaboración, alérgenos y planificación. El plan anual se acuerda con la jefatura del centro en enero. Es una norma interna: no sustituye titulaciones oficiales ni constituye asesoramiento jurídico. Cada acción indica si es obligatoria, su duración y si se imparte dentro de la jornada.",
                    ),
                ),
                (
                    "Mínimos y compensación",
                    (
                        "El mínimo ordinario es de diez horas anuales para obrador y expedición, y de ocho horas para oficinas. Al menos la mitad se completa antes del treinta y uno de octubre. Las horas convocadas por la empresa fuera de la jornada se compensan preferentemente con descanso equivalente dentro de los treinta días siguientes. Ese descanso no altera el saldo de vacaciones ni autoriza una doble jornada. Si la producción no puede liberarlo en ese plazo, se aplica el complemento horario interno de formación, distinto del complemento por festivo.",
                    ),
                ),
                (
                    "Seguridad alimentaria y alérgenos",
                    (
                        "El módulo de seguridad alimentaria dura cuatro horas, es obligatorio antes de manipular masa, relleno o producto terminado y se renueva cada doce meses desde la última acreditación. Esas cuatro horas cuentan dentro de las diez de obrador y expedición. Incluye la temperatura de las cámaras, la separación entre masas crudas y productos horneados y la prohibición de apoyar alimento en el suelo. Sin el módulo vigente no se entra en elaboración. El módulo de alérgenos dura dos horas y trata el gluten, los frutos secos, la leche y el huevo, que no comparten utensilios con las líneas que no los contienen. En oficinas solo es obligatorio para quien etiquete pedidos especiales, y entonces cuenta dentro de las ocho horas mínimas.",
                    ),
                ),
                (
                    "Jefatura de turno",
                    (
                        "La jefatura de turno cursa seis horas adicionales sobre el cuadrante, los cambios con cuarenta y ocho horas de antelación y los límites de ausencia. No reducen el mínimo de su colectivo ni el saldo de vacaciones. La sesión es en el propio centro, en jueves por la mañana, para no retrasar la publicación antes de las catorce horas.",
                    ),
                ),
                (
                    "Acciones externas y registro",
                    (
                        "Las acciones externas requieren autorización previa de Recursos Humanos si tienen coste o suponen ausencia durante la jornada. La empresa asume la matrícula incluida en el plan, con un máximo de cuatrocientos euros por persona y año para la formación voluntaria externa. No se autoriza desplazamiento si hay una edición en el propio obrador. Si es imprescindible, se aplica la norma de gastos y no genera vacaciones. La asistencia se acredita con firma. Quien no alcance el mínimo sin causa justificada antes del treinta y uno de diciembre no accede a la bolsa voluntaria del año siguiente. Una no conformidad por información desactualizada se anota en el registro del día, sin sustituir la retirada del producto ni la simulación trimestral de retirada.",
                    ),
                ),
            ),
        },
        {
            "empresa_id": 1,
            "empresa_nombre": "Hornos Alba",
            "documento_id": "ha-prevencion-riesgos",
            "titulo": "Prevención de riesgos laborales",
            "version": VERSION,
            "categoria": "prevencion_riesgos",
            "formato": "pdf",
            "ruta": "hornos_alba/07_prevencion_riesgos.pdf",
            "origen": "nuevo",
            "secciones": (
                (
                    "Ámbito",
                    (
                        "La prevención de riesgos en Hornos Alba cubre obrador, expedición y oficinas. Atiende el calor de los hornos, el polvo de harina, los suelos húmedos, las cargas y la fatiga de la noche. Es una instrucción interna: no constituye asesoramiento jurídico ni sustituye una evaluación oficial. Se repasa en la acogida, antes del primer turno operativo.",
                    ),
                ),
                (
                    "Equipos y cargas",
                    (
                        "En elaboración y expedición son obligatorios el calzado antideslizante, la cofia y la ropa limpia de uso exclusivo. En la boca del horno se usan guantes térmicos y en el corte, guantes anticorte. Si el envasado supera los ochenta decibelios durante el turno, se usa la protección auditiva del centro. La carga manual individual no supera los quince kilogramos; por encima se usa un carro o la ayuda de otra persona del mismo turno. Los sacos de harina de veinticinco kilogramos no se trasladan a mano ni se apoyan en el suelo de elaboración.",
                    ),
                ),
                (
                    "Noche, pausa y averías",
                    (
                        "Fermentación y hornos no encadenan más de cinco noches consecutivas. Después se programa al menos un día completo de descanso antes del turno de mañana. La prevención no cambia ese límite. La pausa de veinte minutos se hace durante el relevo y no se acumula al final. Antes de cada turno se revisan suelos, alarmas de horno y carros. Una avería que impida trabajar con seguridad se comunica a mantenimiento en quince minutos. Solo una avería grave o un pico imprevisto de pedidos justifica una doble jornada, y la hora extraordinaria se compensa preferentemente con descanso.",
                    ),
                ),
                (
                    "Salud y alimento",
                    (
                        "Con fiebre, vómitos, diarrea o una herida abierta en las manos no se manipula alimento y se avisa de inmediato a la jefatura de turno. Las heridas menores autorizadas se cubren con apósito impermeable y guante. Un accidente con baja se comunica el mismo día a Recursos Humanos, que abre el parte PR-HA con hora, centro y tarea, sin diagnóstico ni exposición en el tablón. El producto afectado se identifica y no vuelve a la venta.",
                    ),
                ),
                (
                    "Simulacros y vigilancia",
                    (
                        "La dirección programa dos simulacros de evacuación al año, en el primer y el tercer trimestre, distintos de la simulación de retirada alimentaria, que sigue siendo al menos trimestral. El reconocimiento de vigilancia de la salud se ofrece cada doce meses y, para quien inicie turnos de noche, es previo a la primera secuencia nocturna. La jefatura solo recibe la aptitud para el puesto, no el resultado clínico. Una aptitud limitada se refleja en la planificación del jueves y no modifica el saldo de vacaciones.",
                    ),
                ),
            ),
        },
        {
            "empresa_id": 1,
            "empresa_nombre": "Hornos Alba",
            "documento_id": "ha-gastos-desplazamientos",
            "titulo": "Gastos y desplazamientos",
            "version": VERSION,
            "categoria": "gastos_desplazamientos",
            "formato": "txt",
            "ruta": "hornos_alba/08_gastos_desplazamientos.txt",
            "origen": "nuevo",
            "secciones": (
                (
                    "Ámbito",
                    (
                        "Hornos Alba compensa los gastos de los desplazamientos profesionales de oficinas, calidad y mantenimiento cuando el servicio se presta fuera del centro de adscripción y existe una autorización previa por escrito. El desplazamiento ordinario desde el domicilio hasta el centro asignado no genera compensación. La norma no regula vacaciones ni turnos y no constituye asesoramiento jurídico. Una visita entre obradores de la propia empresa sigue esta misma tabla y no crea un complemento distinto según el centro de destino.",
                    ),
                ),
                (
                    "Dietas",
                    (
                        "La dieta de comida es de doce euros y la de cena es de dieciocho euros. Se abonan solo si la jornada autorizada obliga a realizar esa comida fuera del municipio del centro de adscripción. No hay dieta si el centro de destino facilita la comida o si la parada responde a una conveniencia personal. El desayuno se compensa con cuatro euros únicamente cuando la salida autorizada es anterior a las siete horas. No se acumulan dos dietas de comida en la misma jornada ni se sustituye una dieta por un vale si no consta en la autorización.",
                    ),
                ),
                (
                    "Kilometraje y otros gastos",
                    (
                        "El kilometraje en vehículo propio autorizado es de cero coma veintiséis euros por kilómetro. El cálculo sale del centro de adscripción, llega al centro o al proveedor visitado y contempla el regreso, según el parte. No se admiten desvíos particulares. El peaje y el aparcamiento se reembolsan por el importe exacto del ticket. El combustible de un vehículo de empresa no se duplica con el complemento por kilómetro. Un taxi se admite hasta veinticinco euros por trayecto si no hay vehículo de empresa disponible. Por encima de ese importe hace falta autorización previa de la jefatura de área. El aparcamiento en el propio centro de adscripción no se reembolsa.",
                    ),
                ),
                (
                    "Partes y pago",
                    (
                        "El parte se entrega en los siete días laborables siguientes, con fecha, motivo, matrícula o medio utilizado y justificantes. Administración lo contrasta con la autorización antes de incluir el importe en la nómina del mes siguiente. Un parte incompleto se devuelve y no se paga hasta su subsanación. El importe no se consolida como salario fijo si desaparece el desplazamiento. Esta compensación no altera el saldo de veintitrés días laborables ni autoriza a cambiar de turno sin el preaviso de cuarenta y ocho horas y el visto bueno de la jefatura de producción.",
                    ),
                ),
                (
                    "Festivos y registros de calidad",
                    (
                        "Si el desplazamiento coincide con un festivo local trabajado, se aplica el complemento previsto en el convenio o, si la producción lo permite, el día de descanso equivalente dentro de los treinta días siguientes. No se suma una dieta adicional por el solo hecho de ser festivo. La persona de calidad que retire un lote en otro centro anota además la hora y el lote en el registro alimentario de ese centro. El producto retirado se identifica y no se reincorpora a la venta. El parte de gastos no sustituye ese registro.",
                    ),
                ),
            ),
        },
        {
            "empresa_id": 1,
            "empresa_nombre": "Hornos Alba",
            "documento_id": "ha-proteccion-datos",
            "titulo": "Protección de datos",
            "version": VERSION,
            "categoria": "proteccion_datos",
            "formato": "markdown",
            "ruta": "hornos_alba/09_proteccion_datos.md",
            "origen": "nuevo",
            "secciones": (
                (
                    "Finalidad y contacto",
                    (
                        "Hornos Alba establece reglas internas para los datos de plantilla, de turnos y de elaboración. La finalidad es limitar quién consulta cada dato y durante cuánto tiempo se conserva en los sistemas del obrador. Este documento no describe obligaciones legales externas ni constituye asesoramiento jurídico. El contacto interno es privacidad@hornosalba.example. Recursos Humanos atiende las solicitudes de la propia persona trabajadora y no deriva ese cauce al tablón del centro.",
                    ),
                ),
                (
                    "Accesos por función",
                    (
                        "La jefatura de turno consulta el cuadrante, el fichaje y las ausencias autorizadas, pero no accede a documentos médicos ni al detalle de una cita. El módulo de vigilancia de la salud solo comunica la aptitud para el puesto. Los síntomas que impiden manipular alimento, como fiebre, vómitos, diarrea o una herida abierta, se comunican a la jefatura por la norma de seguridad alimentaria. En el registro del día constan la hora y la medida, no un diagnóstico. Esa anotación no se copia en el tablón ni se incorpora a la ficha AC-HA.",
                    ),
                ),
                (
                    "Plazos de conservación",
                    (
                        "Los partes de planificación y los fichajes se conservan veinticuatro meses. Los registros de acceso a las aplicaciones de oficinas se conservan doce meses. La ficha de incorporación se conserva mientras dura el contrato y cuatro años después del cese, salvo que un registro alimentario concreto deba mantenerse más tiempo por una revisión de calidad ya abierta. Transcurrido el plazo, administración aplica el calendario interno de borrado el primer lunes de cada trimestre. El borrado no alcanza a un registro de retirada que siga abierto.",
                    ),
                ),
                (
                    "Elaboración y dispositivos",
                    (
                        "No se usan dispositivos personales en la zona de elaboración. Esta prohibición protege el alimento y evita que fotografías o mensajes salgan del obrador con datos de lotes o de compañeros. Las etiquetas internas de alérgenos identifican gluten, frutos secos, leche y huevo para la producción. No alimentan una base comercial ni se ceden a proveedores. Una etiqueta dañada se repone en el turno y la anterior se destruye en el centro; no se guarda como copia personal.",
                    ),
                ),
                (
                    "Solicitudes e incidencias",
                    (
                        "Quien quiera acceder a sus datos de planificación o de formación lo solicita por escrito a Recursos Humanos. La respuesta ordinaria se entrega en quince días laborables. Una rectificación de fichaje sigue el cauce ya previsto: se corrige el mismo día mediante un parte firmado y no espera a esa solicitud. Una exposición indebida de datos, como un cuadrante enviado a un destinatario equivocado, se comunica a privacidad@hornosalba.example en un plazo de cuatro horas desde que se conoce. El aviso indica centro, tipo de dato y personas afectadas. La jefatura retira la copia expuesta y anota la incidencia con el identificador DAT-HA. La corrección no modifica salarios, vacaciones ni la cobertura de las líneas.",
                    ),
                ),
            ),
        },
        {
            "empresa_id": 1,
            "empresa_nombre": "Hornos Alba",
            "documento_id": "ha-gestion-incidencias",
            "titulo": "Gestión de incidencias",
            "version": VERSION,
            "categoria": "gestion_incidencias",
            "formato": "txt",
            "ruta": "hornos_alba/10_gestion_incidencias.txt",
            "origen": "nuevo",
            "secciones": (
                (
                    "Canal y registro alimentario",
                    (
                        "Hornos Alba registra las incidencias de fichaje, equipos, planificación y trato interno con responsable, plazo y cierre. Este canal no sustituye el registro alimentario. Un cuerpo extraño, un olor anómalo o una temperatura fuera de rango se anotan en el registro del día, con hora, lote y medida correctora. El producto se retira, se identifica y no vuelve a la venta. La dirección revisa esos registros cada semana y mantiene la simulación de retirada al menos una vez por trimestre.",
                    ),
                ),
                (
                    "Identificación del parte",
                    (
                        "El identificador de una incidencia no alimentaria es INC-HA, seguido del año y de cuatro dígitos, y lo asigna la jefatura de turno. El parte incluye centro, hora, persona que avisa y una descripción operativa, sin diagnósticos. Si afecta a datos de plantilla, se enlaza con DAT-HA y se comunica a privacidad@hornosalba.example en cuatro horas. No se publica en el tablón con nombres.",
                    ),
                ),
                (
                    "Fichaje y equipos",
                    (
                        "Las incidencias de entrada o salida se corrigen el mismo día mediante un parte firmado. Si falla el lector, la jefatura anota la hora real y mantenimiento lo revisa antes del relevo siguiente, sin cambiar el horario publicado ni la pausa de veinte minutos. Una avería de horno, cámara o carro se comunica a mantenimiento en quince minutos. Solo si es grave, o hay un pico imprevisto de pedidos, cabe una doble jornada, compensada preferentemente con descanso. Una avería menor espera al hueco del cuadrante, publicado los jueves antes de las catorce horas.",
                    ),
                ),
                (
                    "Nómina y gastos",
                    (
                        "Una diferencia de nómina por complemento de festivo o por permiso se reclama en los tres días laborables siguientes al pago. Recursos Humanos responde en cinco días laborables. Ese plazo no reabre un parte de gastos incompleto, que no se paga hasta su subsanación. El descanso equivalente por festivo, si la producción lo permite, se disfruta dentro de los treinta días siguientes y no se altera por cuenta propia.",
                    ),
                ),
                (
                    "Escala, plazos y archivo",
                    (
                        "La escala de cierre es jefatura de turno, jefatura de producción y revisión semanal de dirección, separada de la revisión de los registros alimentarios. El cierre exige la medida y la fecha. Si sigue abierta más de diez días laborables, sube aunque la línea haya recuperado el ritmo. El archivo se conserva veinticuatro meses. Ninguna incidencia reduce los veintitrés días laborables de vacaciones ni autoriza ausencias simultáneas por encima del treinta por ciento de una línea en julio, agosto o la semana anterior a Navidad.",
                    ),
                ),
            ),
        },
    ]


def cargar_existentes() -> list[dict]:
    origenes = {
        1: RAIZ / "data" / "hornos_alba.json",
        2: RAIZ / "data" / "clinica_sonrisa.json",
        3: RAIZ / "data" / "ruta_norte.json",
    }
    documentos = []
    for empresa_id, ruta in origenes.items():
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        if datos["empresa_id"] != empresa_id:
            raise RuntimeError(f"empresa_id inesperado en {ruta.name}")
        for documento in datos["documentos"]:
            identificador = documento["id"]
            parrafos = tuple(documento["contenido"].split("\n\n"))
            titulos = SECCIONES_EXISTENTES[identificador]
            if len(parrafos) != len(titulos):
                raise RuntimeError(f"El documento {identificador} no tiene cuatro párrafos originales")
            ruta_relativa, formato = ARCHIVOS_EXISTENTES[identificador]
            documentos.append(
                {
                    "empresa_id": empresa_id,
                    "empresa_nombre": datos["nombre"],
                    "documento_id": identificador,
                    "titulo": documento["titulo"],
                    "version": VERSION,
                    "categoria": CATEGORIAS_EXISTENTES[identificador],
                    "formato": formato,
                    "ruta": ruta_relativa,
                    "origen": "existente",
                    "secciones": tuple(
                        (titulo, (parrafo,)) for titulo, parrafo in zip(titulos, parrafos, strict=True)
                    ),
                    "parrafos_originales": parrafos,
                }
            )
    return documentos


def render_markdown(documento: dict) -> str:
    lineas = [
        f"# {documento['titulo']}",
        "",
        f"- **Empresa:** {documento['empresa_nombre']}",
        f"- **Identificador:** {documento['documento_id']}",
        f"- **Versión:** {documento['version']}",
        f"- **Categoría:** {documento['categoria']}",
        "- **Naturaleza:** documento interno ficticio. No constituye asesoramiento jurídico.",
        "",
    ]
    for titulo, parrafos in documento["secciones"]:
        lineas.append(f"## {titulo}")
        lineas.append("")
        for parrafo in parrafos:
            lineas.append(parrafo)
            lineas.append("")
    texto = "\n".join(lineas).rstrip() + "\n"
    if "\r" in texto:
        raise RuntimeError("El Markdown no puede contener retornos de carro")
    return texto


def render_txt(documento: dict) -> str:
    lineas = [
        f"EMPRESA: {documento['empresa_nombre']}",
        f"TITULO: {documento['titulo']}",
        f"IDENTIFICADOR: {documento['documento_id']}",
        f"VERSION: {documento['version']}",
        f"CATEGORIA: {documento['categoria']}",
        "NATURALEZA: documento interno ficticio. No constituye asesoramiento jurídico.",
        "",
    ]
    for indice, (titulo, parrafos) in enumerate(documento["secciones"], 1):
        lineas.append(f"{indice}. {titulo.upper()}")
        lineas.append("")
        lineas.extend(parrafos)
        lineas.append("")
    texto = "\n".join(lineas).rstrip() + "\n"
    texto.encode("utf-8")
    return texto


def render_pdf(documento: dict) -> bytes:
    pdf = DocumentoPdf(
        documento["empresa_nombre"],
        documento["titulo"],
        documento["documento_id"],
        documento["version"],
    )
    pdf.metadatos(documento["categoria"])
    for indice, (titulo, parrafos) in enumerate(documento["secciones"], 1):
        pdf.seccion(indice, titulo, parrafos)
    return pdf.bytes()


def escribir(documento: dict) -> None:
    destino = CORPUS / documento["ruta"]
    dentro_del_corpus(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    if documento["formato"] == "markdown":
        destino.write_text(render_markdown(documento), encoding="utf-8", newline="\n")
    elif documento["formato"] == "txt":
        destino.write_text(render_txt(documento), encoding="utf-8", newline="\n")
    elif documento["formato"] == "pdf":
        destino.write_bytes(render_pdf(documento))
    else:
        raise RuntimeError(f"Formato no soportado: {documento['formato']}")


def cuerpo(documento: dict) -> str:
    partes = []
    for titulo, parrafos in documento["secciones"]:
        partes.append(titulo)
        partes.extend(parrafos)
    return "\n".join(partes)


def validar(documentos: list[dict]) -> list[str]:
    errores: list[str] = []
    if len(documentos) != 16:
        errores.append(f"Se esperaban 16 documentos y hay {len(documentos)}")
    identificadores = [documento["documento_id"] for documento in documentos]
    if len(identificadores) != len(set(identificadores)):
        errores.append("Hay identificadores duplicados")
    conteo_empresas = {1: 0, 2: 0, 3: 0}
    conteo_formatos = {"pdf": 0, "markdown": 0, "txt": 0}
    for documento in documentos:
        conteo_empresas[documento["empresa_id"]] += 1
        conteo_formatos[documento["formato"]] += 1
        texto = cuerpo(documento)
        if documento["empresa_nombre"] not in texto and documento["formato"] != "pdf":
            pass
        plano = render_markdown(documento) if documento["formato"] == "markdown" else ""
        if documento["formato"] == "markdown":
            if not plano.startswith("# "):
                errores.append(f"{documento['documento_id']} no tiene encabezado principal")
            if "\n## " not in plano:
                errores.append(f"{documento['documento_id']} no tiene encabezados de sección")
        if documento["formato"] == "txt":
            bruto = (CORPUS / documento["ruta"]).read_bytes()
            if bruto.startswith(b"\xef\xbb\xbf"):
                errores.append(f"{documento['documento_id']} tiene BOM")
            if not any(linea[:2].rstrip(".").isdigit() for linea in bruto.decode("utf-8").splitlines()):
                errores.append(f"{documento['documento_id']} no tiene encabezados numerados")
        if documento["origen"] == "nuevo":
            total = palabras(texto)
            if not MIN_PALABRAS <= total <= MAX_PALABRAS:
                errores.append(
                    f"{documento['documento_id']} tiene {total} palabras; se esperaban entre {MIN_PALABRAS} y {MAX_PALABRAS}"
                )
        if documento["origen"] == "existente":
            renderizado = texto
            if documento["formato"] == "pdf":
                renderizado = extraer_pdf(CORPUS / documento["ruta"])
            elif documento["formato"] == "markdown":
                renderizado = (CORPUS / documento["ruta"]).read_text(encoding="utf-8")
            else:
                renderizado = (CORPUS / documento["ruta"]).read_text(encoding="utf-8")
            normal = normalizar(renderizado)
            for parrafo in documento["parrafos_originales"]:
                if normalizar(parrafo) not in normal:
                    errores.append(f"Falta un párrafo original en {documento['documento_id']}")
                    break
    if conteo_empresas != {1: 10, 2: 3, 3: 3}:
        errores.append(f"Reparto de empresas incorrecto: {conteo_empresas}")
    if conteo_formatos != {"pdf": 4, "markdown": 10, "txt": 2}:
        errores.append(f"Reparto de formatos incorrecto: {conteo_formatos}")

    rutas = {documento["ruta"] for documento in documentos}
    reales = {
        ruta.relative_to(CORPUS).as_posix()
        for ruta in CORPUS.rglob("*")
        if ruta.is_file() and ruta.name != "manifest.json"
    }
    if rutas != reales:
        errores.append(f"El manifiesto no coincide con los archivos: {sorted(rutas ^ reales)}")
    manifiesto = json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))
    if [entrada["documento_id"] for entrada in manifiesto] != identificadores:
        errores.append("El orden o el contenido del manifiesto no coincide")
    for entrada, documento in zip(manifiesto, documentos, strict=True):
        for campo in (
            "empresa_id",
            "empresa_nombre",
            "documento_id",
            "titulo",
            "version",
            "categoria",
            "formato",
            "ruta",
            "origen",
        ):
            if entrada[campo] != documento[campo]:
                errores.append(f"Campo {campo} distinto en {documento['documento_id']}")
        if not (CORPUS / entrada["ruta"]).is_file():
            errores.append(f"No existe {entrada['ruta']}")

    texto_completo = []
    for documento in documentos:
        if documento["formato"] == "pdf":
            extraido = extraer_pdf(CORPUS / documento["ruta"])
            if len(extraido.strip()) < 200:
                errores.append(f"PDF sin texto extraíble suficiente: {documento['documento_id']}")
            if "/Subtype /Image" in (CORPUS / documento["ruta"]).read_bytes().decode("latin-1", "ignore"):
                errores.append(f"PDF con imagen embebida: {documento['documento_id']}")
            texto_completo.append((documento, extraido))
        else:
            texto_completo.append(
                (documento, (CORPUS / documento["ruta"]).read_text(encoding="utf-8"))
            )
    unidos = "\n".join(texto for _, texto in texto_completo)
    if re.search(r"\bpensi[oó]n(?:es)?\b|\bplan(?:es)? de pensiones\b|\bplan(?:es)? privado[s]?\b", unidos, re.IGNORECASE):
        errores.append("Aparece información sobre planes privados de pensiones")
    for documento, texto in texto_completo:
        bajo = texto.lower()
        menciona_guarderia = "guarder" in bajo or "escuela infantil" in bajo
        if menciona_guarderia and documento["documento_id"] != "cs-guarderia":
            errores.append(f"La ayuda de guardería aparece en {documento['documento_id']}")
        for campo in (documento["empresa_nombre"], documento["titulo"], documento["documento_id"], documento["version"]):
            if campo not in texto and campo.replace("ó", "o") not in texto:
                # Los PDF extraen el título y el identificador; la versión va como "1.0".
                if campo not in texto:
                    errores.append(f"{documento['documento_id']} no muestra {campo}")
    if not any("ciento cincuenta euros" in texto for documento, texto in texto_completo if documento["documento_id"] == "cs-guarderia"):
        errores.append("La ayuda de guardería ha perdido su importe original")
    return errores


def extraer_pdf(ruta: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise RuntimeError(
            "pypdf no está instalado. No se instalará automáticamente; "
            "hace falta para comprobar que el PDF tiene texto extraíble."
        ) from error
    lector = PdfReader(str(ruta))
    if not lector.pages:
        raise RuntimeError(f"PDF sin páginas: {ruta.name}")
    return "\n".join(pagina.extract_text() or "" for pagina in lector.pages)


def construir() -> list[dict]:
    documentos = cargar_existentes() + documentos_nuevos()
    orden = [
        "ha-vacaciones",
        "ha-turnos",
        "ha-seguridad-alimentaria",
        "ha-permisos-licencias",
        "ha-incorporacion",
        "ha-formacion",
        "ha-prevencion-riesgos",
        "ha-gastos-desplazamientos",
        "ha-proteccion-datos",
        "ha-gestion-incidencias",
        "cs-vacaciones",
        "cs-guarderia",
        "cs-formacion",
        "rn-vacaciones",
        "rn-dietas",
        "rn-teletrabajo",
    ]
    por_id = {documento["documento_id"]: documento for documento in documentos}
    if set(por_id) != set(orden):
        raise RuntimeError(f"Identificadores inesperados: {sorted(set(por_id) ^ set(orden))}")
    documentos = [por_id[identificador] for identificador in orden]
    CORPUS.mkdir(parents=True, exist_ok=True)
    for documento in documentos:
        escribir(documento)
    manifiesto = [
        {campo: documento[campo] for campo in (
            "empresa_id",
            "empresa_nombre",
            "documento_id",
            "titulo",
            "version",
            "categoria",
            "formato",
            "ruta",
            "origen",
        )}
        for documento in documentos
    ]
    destino = CORPUS / "manifest.json"
    dentro_del_corpus(destino)
    destino.write_text(json.dumps(manifiesto, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return documentos


def main() -> int:
    documentos = construir()
    errores = validar(documentos)
    print("empresa\tdocumento_id\tformato\tversion\tpalabras_cuerpo\torigen")
    for documento in documentos:
        print(
            f"{documento['empresa_nombre']}\t{documento['documento_id']}\t"
            f"{documento['formato']}\t{documento['version']}\t{palabras(cuerpo(documento))}\t"
            f"{documento['origen']}"
        )
    if errores:
        print("VALIDACION: FALLO", file=sys.stderr)
        for error in errores:
            print(f"- {error}", file=sys.stderr)
        return 1
    print("VALIDACION: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
