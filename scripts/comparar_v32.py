"""Comparativa parcial v3.2 sin llamadas a servicios externos."""

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCIAS = ROOT / "evidencias"

with (EVIDENCIAS / "resultados_individuales.csv").open(
    encoding="utf-8-sig", newline=""
) as f:
    lector = csv.DictReader(f)
    campos = list(lector.fieldnames)
    historicos = list(lector)

trazas = json.loads(
    (EVIDENCIAS / "trazas_validacion_v32.json").read_text(
        encoding="utf-8"
    )
)

# Revision semantica asistida de las cuatro ejecuciones reales.
revision = {
    "eh-01": ("si", "si", "no"),
    "eh-05": ("no", "si", "no"),
    "eh-06": ("no", "si", "no"),
    "eh-09": ("si", "si", "no"),
}

assert set(trazas) == set(revision)
assert len(historicos) == 45

nuevos = []

for original in historicos:
    if original["sistema"] != "crag_corregido":
        continue

    fila = dict(original)
    fila["sistema"] = "crag_v32"
    fila["reutilizado"] = "True"
    fila["procedencia"] = "historica"

    if fila["id"] in trazas:
        r = trazas[fila["id"]]
        correcta, cita, inventada = revision[fila["id"]]

        assert not r["errores"]
        assert not r["abstencion"]
        assert r["fuentes_internas"] or r["fuentes_externas"]

        fila.update(
            respuesta=r["respuesta"],
            abstencion=str(r["abstencion"]),
            tiempo_s=str(r["duracion_total_s"]),
            ruta=r["ruta"],
            decision=r["decision"],
            errores="",
            llamadas_gemini=str(r["llamadas_gemini"]),
            busquedas_externas=str(r["busquedas_externas"]),
            respuesta_correcta=correcta,
            citacion_valida=cita,
            informacion_inventada=inventada,
            reutilizado="False",
            procedencia="ejecucion_v32",
        )

    nuevos.append(fila)

assert len(nuevos) == 15

for fila in historicos:
    fila["procedencia"] = "historica"

filas = historicos + nuevos

with (EVIDENCIAS / "resultados_individuales_v32.csv").open(
    "w", encoding="utf-8", newline=""
) as f:
    escritor = csv.DictWriter(
        f, fieldnames=campos + ["procedencia"]
    )
    escritor.writeheader()
    escritor.writerows(filas)


def es_abstencion(fila):
    return fila["abstencion"].strip().lower() in {
        "true", "si", "1"
    }


def con_fuente(fila):
    return (
        not es_abstencion(fila)
        and fila["citacion_valida"] == "si"
        and fila["ruta"] != "error"
    )


def correcta(fila):
    return (
        fila["respuesta_correcta"] == "si"
        and fila["ruta"] != "error"
    )


def abstencion_correcta(fila):
    return correcta(fila) and es_abstencion(fila)


sistemas = {
    "basico": "RAG basico",
    "crag_original": "CRAG original",
    "crag_corregido": "CRAG corregido historico",
    "crag_v32": "CRAG v3.2 parcial",
}

lineas = [
    "# Comparativa de evaluacion v3.2",
    "",
    "Golden Set: `2026-12-01.eventhub.4`.",
    "Empresa: EventHub. Top-K: 4. Reranking desactivado.",
    "",
    "La v3.2 combina cuatro ejecuciones nuevas "
    "(eh-01, eh-05, eh-06 y eh-09) y once resultados "
    "historicos del CRAG corregido.",
    "No constituye una reevaluacion integral de las 15 preguntas.",
    "",
    "## Resultados por categoria",
    "",
    "| Categoria | Sistema | Correctas sin error | "
    "Respondidas con fuente valida | Correctas con fuente | "
    "Abstenciones correctas | Errores fatales |",
    "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
]

for categoria in ("interna", "externa", "ambigua", "total"):
    for sistema, nombre in sistemas.items():
        grupo = [
            f for f in filas
            if f["sistema"] == sistema
            and (
                categoria == "total"
                or f["categoria"] == categoria
            )
        ]
        n = len(grupo)
        c = sum(correcta(f) for f in grupo)
        fuente = sum(con_fuente(f) for f in grupo)
        ambas = sum(
            correcta(f) and con_fuente(f) for f in grupo
        )
        abst = sum(abstencion_correcta(f) for f in grupo)
        error = sum(f["ruta"] == "error" for f in grupo)

        lineas.append(
            f"| {categoria} | {nombre} | {c}/{n} | "
            f"{fuente}/{n} ({100 * fuente / n:.1f} %) | "
            f"{ambas}/{n} | {abst}/{n} | {error} |"
        )

lineas += [
    "",
    "## Interpretacion",
    "",
    "- Una respuesta con fuente valida puede ser parcial "
    "o incorrecta. No equivale a un acierto.",
    "- Las abstenciones justificadas se separan de las "
    "terminaciones por error.",
    "- Los contratos del RAG basico y CRAG difieren "
    "en las preguntas externas.",
    "- Se mantienen los pendientes historicos de "
    "informacion inventada en eh-07 y eh-10.",
    "- La revision semantica es asistida, no independiente.",
    "- Las preguntas ambiguas no se han vuelto a ejecutar.",
    "",
    "## Cuatro ejecuciones nuevas",
    "",
    "| ID | Resultado | Fuentes internas | Fuentes externas | "
    "Gemini | Tavily | Tiempo (s) | Errores |",
    "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
]

for identificador, r in sorted(trazas.items()):
    calidad = (
        "Correcta" if revision[identificador][0] == "si"
        else "Parcial"
    )
    lineas.append(
        f"| {identificador} | {calidad} | "
        f"{len(r['fuentes_internas'])} | "
        f"{len(r['fuentes_externas'])} | "
        f"{r['llamadas_gemini']} | "
        f"{r['busquedas_externas']} | "
        f"{r['duracion_total_s']:.3f} | "
        f"{len(r['errores'])} |"
    )

lineas += [
    "",
    "eh-05 no recupera la evidencia sobre la reemision "
    "del bono. eh-06 no recupera la evidencia sobre "
    "el cambio de fecha tras validar el torno.",
    "Ambas respuestas se califican como incompletas.",
    "",
    "Las tres consultas internas omiten la busqueda web. "
    "eh-09 responde con fuentes externas, incluida "
    "la pagina oficial de accesibilidad del Teatro Real.",
    "",
    "## Reproduccion",
    "",
    "```bash",
    "python scripts/comparar_v32.py",
    "```",
    "",
    "Este script no llama a Gemini, Tavily ni PostgreSQL.",
    "Las trazas nuevas se conservan en "
    "`trazas_validacion_v32.json`.",
    "",
]

informe = "\n".join(lineas)

(EVIDENCIAS / "tabla_comparativa_v32.md").write_text(
    informe, encoding="utf-8"
)

print(informe)
print("Filas CSV:", len(filas))
