# Resumen de las comparativas conservadas

No sustituye a los resultados individuales. Los JSON completos de evaluación permanecen fuera de Git, en `data/evaluacion/resultados/`, porque esa carpeta está ignorada. Aquí solo se publica el resumen necesario para interpretar las evidencias.

| Experimento | Identificador | Qué se ejecutó | Respuestas correctas | Terminaciones por error | Llamadas Gemini | Llamadas Tavily | Latencia media |
| --- | --- | --- | --- | --- | --- | --- | --- |
| RAG básico | Reutilizado de `comparativa-1209cf51180a` | Una ejecución, reutilizada sin nuevas llamadas | 10/15 | 0 | 15 | 0 | 19,627 s |
| CRAG original | `comparativa-1209cf51180a` | Ejecución original de Corrective RAG | 7/15 | 10 | 34 | 4 | 42,726 s |
| CRAG corregido | `comparativa-6061a09b1788` | 15 ejecuciones nuevas, solo CRAG, modo secuencial | 8/15 | 4 | 38 | 8 | 41,462 s |

- Golden Set: `2026-12-01.eventhub.4`. Top-K: 4. Empresa evaluada: EventHub.
- Comparativa original creada el 2026-12-02T08:46:42Z y completada el 2026-12-02T09:02:18Z. No registra modo de concurrencia.
- Comparativa corregida creada el 2026-12-02T11:26:15Z y completada el 2026-12-02T11:36:38Z. Procedencia: `correccion_crag`; el RAG básico se reutilizó y no se volvió a ejecutar.
- La reducción de terminaciones técnicas es de 10 a 4, un 60 %. No implica que CRAG supere globalmente al RAG básico.
- Los tres aciertos ambiguos del CRAG original (`eh-12`, `eh-13`, `eh-15`) son texto de abstención producido por error de reescritura. No son abstenciones justificadas.
- `eh-07` y `eh-10` del CRAG corregido conservan `informacion_inventada=pendiente`.
- La revisión semántica es asistida. No es una validación humana independiente.
