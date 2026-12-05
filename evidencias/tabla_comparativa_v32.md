# Comparativa de evaluacion v3.2

Golden Set: `2026-12-01.eventhub.4`.
Empresa: EventHub. Top-K: 4. Reranking desactivado.

La v3.2 combina cuatro ejecuciones nuevas (eh-01, eh-05, eh-06 y eh-09) y once resultados historicos del CRAG corregido.
No constituye una reevaluacion integral de las 15 preguntas.

## Resultados por categoria

| Categoria | Sistema | Correctas sin error | Respondidas con fuente valida | Correctas con fuente | Abstenciones correctas | Errores fatales |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| interna | RAG basico | 3/6 | 6/6 (100.0 %) | 3/6 | 0/6 | 0 |
| interna | CRAG original | 1/6 | 1/6 (16.7 %) | 1/6 | 0/6 | 5 |
| interna | CRAG corregido historico | 2/6 | 3/6 (50.0 %) | 2/6 | 0/6 | 3 |
| interna | CRAG v3.2 parcial | 3/6 | 6/6 (100.0 %) | 3/6 | 0/6 | 0 |
| externa | RAG basico | 5/5 | 0/5 (0.0 %) | 0/5 | 5/5 | 0 |
| externa | CRAG original | 3/5 | 2/5 (40.0 %) | 2/5 | 0/5 | 2 |
| externa | CRAG corregido historico | 3/5 | 3/5 (60.0 %) | 3/5 | 0/5 | 1 |
| externa | CRAG v3.2 parcial | 4/5 | 4/5 (80.0 %) | 4/5 | 0/5 | 0 |
| ambigua | RAG basico | 2/4 | 2/4 (50.0 %) | 0/4 | 2/4 | 0 |
| ambigua | CRAG original | 0/4 | 1/4 (25.0 %) | 0/4 | 0/4 | 3 |
| ambigua | CRAG corregido historico | 3/4 | 1/4 (25.0 %) | 0/4 | 3/4 | 0 |
| ambigua | CRAG v3.2 parcial | 3/4 | 1/4 (25.0 %) | 0/4 | 3/4 | 0 |
| total | RAG basico | 10/15 | 8/15 (53.3 %) | 3/15 | 7/15 | 0 |
| total | CRAG original | 4/15 | 4/15 (26.7 %) | 3/15 | 0/15 | 10 |
| total | CRAG corregido historico | 8/15 | 7/15 (46.7 %) | 5/15 | 3/15 | 4 |
| total | CRAG v3.2 parcial | 10/15 | 11/15 (73.3 %) | 7/15 | 3/15 | 0 |

## Interpretacion

- Una respuesta con fuente valida puede ser parcial o incorrecta. No equivale a un acierto.
- Las abstenciones justificadas se separan de las terminaciones por error.
- Los contratos del RAG basico y CRAG difieren en las preguntas externas.
- Se mantienen los pendientes historicos de informacion inventada en eh-07 y eh-10.
- La revision semantica es asistida, no independiente.
- Las preguntas ambiguas no se han vuelto a ejecutar.

## Cuatro ejecuciones nuevas

| ID | Resultado | Fuentes internas | Fuentes externas | Gemini | Tavily | Tiempo (s) | Errores |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| eh-01 | Correcta | 3 | 0 | 3 | 0 | 52.644 | 0 |
| eh-05 | Parcial | 2 | 0 | 3 | 0 | 41.908 | 0 |
| eh-06 | Parcial | 1 | 0 | 3 | 0 | 45.432 | 0 |
| eh-09 | Correcta | 0 | 4 | 3 | 1 | 43.588 | 0 |

eh-05 no recupera la evidencia sobre la reemision del bono. eh-06 no recupera la evidencia sobre el cambio de fecha tras validar el torno.
Ambas respuestas se califican como incompletas.

Las tres consultas internas omiten la busqueda web. eh-09 responde con fuentes externas, incluida la pagina oficial de accesibilidad del Teatro Real.

## Reproduccion

```bash
python scripts/comparar_v32.py
```

Este script no llama a Gemini, Tavily ni PostgreSQL.
Las trazas nuevas se conservan en `trazas_validacion_v32.json`.
