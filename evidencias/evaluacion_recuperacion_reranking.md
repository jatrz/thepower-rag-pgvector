# Evaluación de recuperación con reranking

Revisión asistida, no validación humana independiente. Cero llamadas a Gemini y Tavily.
Modelo: `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` revisión `1427fd652930e4ba29e8149678df786c240d8825`. Ejecución secuencial.

| Sistema | Precision@4 | Recall@4 | MRR@4 | nDCG@4 |
| --- | ---: | ---: | ---: | ---: |
| coseno | 0.5417 | 0.7222 | 1.0000 | 0.7874 |
| reranking | 0.5000 | 0.6167 | 0.9167 | 0.7050 |

Recall@10 medio de los candidatos, común a ambos órdenes: 0.8889.

Una mejora de recuperación no demuestra mejores respuestas finales ni menos búsquedas web.
