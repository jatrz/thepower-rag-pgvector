# Análisis de latencias

Las repeticiones calientes son secuenciales y locales. No incluyen generación ni búsqueda web.

| Etapa | Media (s) | Mediana (s) | n |
| --- | ---: | ---: | ---: |
| embedding | 0.0606 | 0.0449 | 18 |
| postgresql | 0.0103 | 0.0078 | 18 |
| inferencia_reranking | 0.5324 | 0.5066 | 18 |
| busqueda_total | 0.1038 | 0.0834 | 18 |

## Experimentos anteriores

### comparativa-1209cf51180a.json

Tiempos de experimentos anteriores. No se suman con la inferencia nueva ni se atribuyen al reranking.

- recuperar: media 0.0952 s (n=15)
- evaluar_documentos: media 18.9253 s (n=15)
- reescribir_consulta: media 17.8724 s (n=14)
- buscar_web: media 0.5281 s (n=14)
- generar: media 6.4849 s (n=15)

### comparativa-6061a09b1788.json

Tiempos de experimentos anteriores. No se suman con la inferencia nueva ni se atribuyen al reranking.

- recuperar: media 0.2783 s (n=15)
- evaluar_documentos: media 16.4362 s (n=15)
- reescribir_consulta: media 15.2005 s (n=14)
- buscar_web: media 0.8788 s (n=14)
- generar: media 9.7055 s (n=15)
