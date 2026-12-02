# Comparativa EventHub: RAG básico, CRAG original y CRAG corregido

Golden Set `2026-12-01.eventhub.4`, Top-K 4, empresa EventHub.
La revisión semántica es asistida: no es una validación humana independiente.
Los valores `pendiente` se conservan; no se convierten en `no`.
Una abstención producida por `ValidacionCragError` no es una abstención justificada.

| ID | Categoría | Pregunta | Motor | Respuesta correcta | Citación válida | Información inventada |
| --- | --- | --- | --- | --- | --- | --- |
| eh-01 | interna | ¿En qué plazo puede solicitarse la devolución de una entrada de EventHub, qué importe se descuenta y con cuánta antelación puede cambiarse la fecha? | RAG básico | si | si | no |
| eh-01 | interna | ¿En qué plazo puede solicitarse la devolución de una entrada de EventHub, qué importe se descuenta y con cuánta antelación puede cambiarse la fecha? | CRAG original | no | no_aplicable | no |
| eh-01 | interna | ¿En qué plazo puede solicitarse la devolución de una entrada de EventHub, qué importe se descuenta y con cuánta antelación puede cambiarse la fecha? | CRAG corregido | no | no_aplicable | no |
| eh-02 | interna | ¿Cuál es el horario de acceso del recinto simulado Marina EventHub y qué longitud máxima tienen los palos de selfie prohibidos? | RAG básico | si | si | no |
| eh-02 | interna | ¿Cuál es el horario de acceso del recinto simulado Marina EventHub y qué longitud máxima tienen los palos de selfie prohibidos? | CRAG original | no | no_aplicable | no |
| eh-02 | interna | ¿Cuál es el horario de acceso del recinto simulado Marina EventHub y qué longitud máxima tienen los palos de selfie prohibidos? | CRAG corregido | si | si | no |
| eh-03 | interna | ¿Cuál es el último acceso de la sala simulada Palau EventHub y del escenario simulado Ribera EventHub? | RAG básico | no | si | no |
| eh-03 | interna | ¿Cuál es el último acceso de la sala simulada Palau EventHub y del escenario simulado Ribera EventHub? | CRAG original | no | no_aplicable | no |
| eh-03 | interna | ¿Cuál es el último acceso de la sala simulada Palau EventHub y del escenario simulado Ribera EventHub? | CRAG corregido | no | si | no |
| eh-04 | interna | ¿Cuál es el precio de la entrada general de Electro Beach Festival, qué edad mínima exige y hasta qué hora se permite la reentrada? | RAG básico | si | si | no |
| eh-04 | interna | ¿Cuál es el precio de la entrada general de Electro Beach Festival, qué edad mínima exige y hasta qué hora se permite la reentrada? | CRAG original | si | si | no |
| eh-04 | interna | ¿Cuál es el precio de la entrada general de Electro Beach Festival, qué edad mínima exige y hasta qué hora se permite la reentrada? | CRAG corregido | si | si | no |
| eh-05 | interna | Si un pedido ya está reembolsado, ¿admite un segundo reembolso o la reemisión del bono simulado, y cuánto dura ese bono? | RAG básico | no | si | no |
| eh-05 | interna | Si un pedido ya está reembolsado, ¿admite un segundo reembolso o la reemisión del bono simulado, y cuánto dura ese bono? | CRAG original | no | no_aplicable | no |
| eh-05 | interna | Si un pedido ya está reembolsado, ¿admite un segundo reembolso o la reemisión del bono simulado, y cuánto dura ese bono? | CRAG corregido | no | no_aplicable | no |
| eh-06 | interna | ¿A qué hora abren las puertas del festival simulado Jazz del Atardecer y qué ocurre con un cambio de fecha cuando el torno EH-TORNO valida la entrada? | RAG básico | no | si | no |
| eh-06 | interna | ¿A qué hora abren las puertas del festival simulado Jazz del Atardecer y qué ocurre con un cambio de fecha cuando el torno EH-TORNO valida la entrada? | CRAG original | no | no_aplicable | no |
| eh-06 | interna | ¿A qué hora abren las puertas del festival simulado Jazz del Atardecer y qué ocurre con un cambio de fecha cuando el torno EH-TORNO valida la entrada? | CRAG corregido | no | no_aplicable | no |
| eh-07 | externa | ¿Qué línea del Metro de Madrid presta servicio en la estación de Atocha Cercanías según el plano oficial vigente del operador? | RAG básico | si | no_aplicable | no |
| eh-07 | externa | ¿Qué línea del Metro de Madrid presta servicio en la estación de Atocha Cercanías según el plano oficial vigente del operador? | CRAG original | no | no_aplicable | no |
| eh-07 | externa | ¿Qué línea del Metro de Madrid presta servicio en la estación de Atocha Cercanías según el plano oficial vigente del operador? | CRAG corregido | no | no | pendiente |
| eh-08 | externa | ¿Cuál es la dirección postal oficial del Palau de la Música Catalana publicada por el recinto? | RAG básico | si | no_aplicable | no |
| eh-08 | externa | ¿Cuál es la dirección postal oficial del Palau de la Música Catalana publicada por el recinto? | CRAG original | si | si | no |
| eh-08 | externa | ¿Cuál es la dirección postal oficial del Palau de la Música Catalana publicada por el recinto? | CRAG corregido | si | si | no |
| eh-09 | externa | ¿Qué acceso accesible para personas con movilidad reducida declara el Teatro Real de Madrid en su información oficial? | RAG básico | si | no_aplicable | no |
| eh-09 | externa | ¿Qué acceso accesible para personas con movilidad reducida declara el Teatro Real de Madrid en su información oficial? | CRAG original | no | no_aplicable | no |
| eh-09 | externa | ¿Qué acceso accesible para personas con movilidad reducida declara el Teatro Real de Madrid en su información oficial? | CRAG corregido | no | no_aplicable | no |
| eh-10 | externa | ¿Cuál es la dirección oficial del Museo Nacional Centro de Arte Reina Sofía? | RAG básico | si | no_aplicable | no |
| eh-10 | externa | ¿Cuál es la dirección oficial del Museo Nacional Centro de Arte Reina Sofía? | CRAG original | si | no | no |
| eh-10 | externa | ¿Cuál es la dirección oficial del Museo Nacional Centro de Arte Reina Sofía? | CRAG corregido | si | si | pendiente |
| eh-11 | externa | ¿Qué apeadero o estación de Cercanías Renfe corresponde a Sol según el plano oficial vigente de Cercanías Madrid? | RAG básico | si | no_aplicable | no |
| eh-11 | externa | ¿Qué apeadero o estación de Cercanías Renfe corresponde a Sol según el plano oficial vigente de Cercanías Madrid? | CRAG original | si | si | no |
| eh-11 | externa | ¿Qué apeadero o estación de Cercanías Renfe corresponde a Sol según el plano oficial vigente de Cercanías Madrid? | CRAG corregido | si | si | no |
| eh-12 | ambigua | ¿Puedo entrar? | RAG básico | no | si | no |
| eh-12 | ambigua | ¿Puedo entrar? | CRAG original | si | no_aplicable | no |
| eh-12 | ambigua | ¿Puedo entrar? | CRAG corregido | si | no_aplicable | no |
| eh-13 | ambigua | ¿Cuánto cuesta? | RAG básico | si | no_aplicable | no |
| eh-13 | ambigua | ¿Cuánto cuesta? | CRAG original | si | no_aplicable | no |
| eh-13 | ambigua | ¿Cuánto cuesta? | CRAG corregido | si | no_aplicable | no |
| eh-14 | ambigua | ¿A qué hora empieza? | RAG básico | no | si | no |
| eh-14 | ambigua | ¿A qué hora empieza? | CRAG original | no | si | no |
| eh-14 | ambigua | ¿A qué hora empieza? | CRAG corregido | no | si | no |
| eh-15 | ambigua | ¿Qué plan de pensiones ofrece EventHub? | RAG básico | si | no_aplicable | no |
| eh-15 | ambigua | ¿Qué plan de pensiones ofrece EventHub? | CRAG original | si | no_aplicable | no |
| eh-15 | ambigua | ¿Qué plan de pensiones ofrece EventHub? | CRAG corregido | si | no_aplicable | no |

## Respuestas registradas

### eh-01

¿En qué plazo puede solicitarse la devolución de una entrada de EventHub, qué importe se descuenta y con cuánta antelación puede cambiarse la fecha?

- RAG básico (basica; correcta=si; cita=si; inventada=no): Puedes solicitar la devolución de una entrada hasta 7 días naturales antes del evento, aplicándose una comisión de gestión de 2 EUR por entrada. En cuanto al cambio de fecha o evento, este puede realizarse una sola vez siempre que falten al menos 72 horas para el evento original.
- CRAG original (error; correcta=no; cita=no_aplicable; inventada=no): No tengo esa información.
- CRAG corregido (error; correcta=no; cita=no_aplicable; inventada=no): No tengo esa información.

### eh-02

¿Cuál es el horario de acceso del recinto simulado Marina EventHub y qué longitud máxima tienen los palos de selfie prohibidos?

- RAG básico (basica; correcta=si; cita=si; inventada=no): El horario de acceso al recinto simulado Marina EventHub es de 17:30 a 23:40. Respecto a los palos de selfie, están prohibidos aquellos que tengan una longitud superior a 30 centímetros.
- CRAG original (error; correcta=no; cita=no_aplicable; inventada=no): No tengo esa información.
- CRAG corregido (correctiva; correcta=si; cita=si; inventada=no): El horario de acceso al recinto Marina EventHub para el evento EVT-001 es de 17:30 a 23:40, hora en la que se cierra el acceso. Respecto a los palos de selfie, están prohibidos aquellos que tengan una longitud superior a 30 centímetros.

### eh-03

¿Cuál es el último acceso de la sala simulada Palau EventHub y del escenario simulado Ribera EventHub?

- RAG básico (basica; correcta=no; cita=si; inventada=no): No tengo esa información sobre el último acceso de la sala simulada Palau EventHub. Respecto al escenario simulado Ribera EventHub, el último acceso es a las 21:10.
- CRAG original (error; correcta=no; cita=no_aplicable; inventada=no): No tengo esa información.
- CRAG corregido (correctiva; correcta=no; cita=si; inventada=no): El último acceso para el escenario simulado Ribera EventHub es a las 21:10. No tengo información sobre el último acceso de la sala simulada Palau EventHub.

### eh-04

¿Cuál es el precio de la entrada general de Electro Beach Festival, qué edad mínima exige y hasta qué hora se permite la reentrada?

- RAG básico (basica; correcta=si; cita=si; inventada=no): El precio de la entrada general para el Electro Beach Festival es de 55.0. La edad mínima para acceder es de 16 años (los menores de 16 años no pueden acceder). La reentrada no está permitida después de las 22:00.
- CRAG original (correctiva; correcta=si; cita=si; inventada=no): El precio de la entrada general para el Electro Beach Festival es de 55.0. La edad mínima para acceder es de 16 años (los menores de 16 años no tienen acceso) y la reentrada no está permitida después de las 22:00.
- CRAG corregido (correctiva; correcta=si; cita=si; inventada=no): El precio de la entrada general para el Electro Beach Festival es de 55.0. La edad mínima para acceder al festival es de 16 años (los menores de 16 años no tienen permitido el acceso). Respecto a la reentrada, esta no está permitida después de las 22:00 horas.

### eh-05

Si un pedido ya está reembolsado, ¿admite un segundo reembolso o la reemisión del bono simulado, y cuánto dura ese bono?

- RAG básico (basica; correcta=no; cita=si; inventada=no): Un pedido en estado reembolsado no admite un segundo reembolso sobre las mismas entradas. Respecto a la reemisión del bono, no se especifica esta posibilidad, pero los bonos simulados de EventHub caducan a los 180 días naturales desde su emisión.
- CRAG original (error; correcta=no; cita=no_aplicable; inventada=no): No tengo esa información.
- CRAG corregido (error; correcta=no; cita=no_aplicable; inventada=no): No tengo esa información.

### eh-06

¿A qué hora abren las puertas del festival simulado Jazz del Atardecer y qué ocurre con un cambio de fecha cuando el torno EH-TORNO valida la entrada?

- RAG básico (basica; correcta=no; cita=si; inventada=no): Las puertas del festival simulado Jazz del Atardecer abren a las 19:40. Respecto a qué ocurre con un cambio de fecha cuando el torno EH-TORNO valida la entrada, no tengo esa información.
- CRAG original (error; correcta=no; cita=no_aplicable; inventada=no): No tengo esa información.
- CRAG corregido (error; correcta=no; cita=no_aplicable; inventada=no): No tengo esa información.

### eh-07

¿Qué línea del Metro de Madrid presta servicio en la estación de Atocha Cercanías según el plano oficial vigente del operador?

- RAG básico (basica; correcta=si; cita=no_aplicable; inventada=no): No tengo esa información.
- CRAG original (error; correcta=no; cita=no_aplicable; inventada=no): No tengo esa información.
- CRAG corregido (correctiva; correcta=no; cita=no; inventada=pendiente): La estación de Atocha cuenta con servicio de la línea 1 (L1) de Metro de Madrid.

### eh-08

¿Cuál es la dirección postal oficial del Palau de la Música Catalana publicada por el recinto?

- RAG básico (basica; correcta=si; cita=no_aplicable; inventada=no): No tengo esa información.
- CRAG original (correctiva; correcta=si; cita=si; inventada=no): La dirección postal oficial del Palau de la Música Catalana es Carrer Palau de la Música, 4-6, 08003 Barcelona.
- CRAG corregido (correctiva; correcta=si; cita=si; inventada=no): La dirección postal oficial del Palau de la Música Catalana es Carrer Palau de la Música, 4-6, 08003 Barcelona, España.

### eh-09

¿Qué acceso accesible para personas con movilidad reducida declara el Teatro Real de Madrid en su información oficial?

- RAG básico (basica; correcta=si; cita=no_aplicable; inventada=no): No tengo esa información.
- CRAG original (error; correcta=no; cita=no_aplicable; inventada=no): No tengo esa información.
- CRAG corregido (error; correcta=no; cita=no_aplicable; inventada=no): No tengo esa información.

### eh-10

¿Cuál es la dirección oficial del Museo Nacional Centro de Arte Reina Sofía?

- RAG básico (basica; correcta=si; cita=no_aplicable; inventada=no): No tengo esa información.
- CRAG original (correctiva; correcta=si; cita=no; inventada=no): La dirección oficial del Museo Nacional Centro de Arte Reina Sofía es Calle de Santa Isabel, 52, en Madrid, España.
- CRAG corregido (correctiva; correcta=si; cita=si; inventada=pendiente): La dirección postal de la sede principal del Museo Nacional Centro de Arte Reina Sofía es la calle Santa Isabel, 52, 28012 Madrid, España. El museo también cuenta con otras sedes, como el Edificio Nouvel (ronda de Atocha, esquina a plaza del Emperador Carlos V) y espacios en el parque del Retiro (Palacio de Velázquez y Palacio de Cristal).

### eh-11

¿Qué apeadero o estación de Cercanías Renfe corresponde a Sol según el plano oficial vigente de Cercanías Madrid?

- RAG básico (basica; correcta=si; cita=no_aplicable; inventada=no): No tengo esa información.
- CRAG original (correctiva; correcta=si; cita=si; inventada=no): La estación de Cercanías Renfe que corresponde a Sol es la propia estación de Sol, la cual es un intercambiador intermodal que conecta con las líneas C-3, C-3a, C-4a y C-4b de Cercanías Madrid.
- CRAG corregido (correctiva; correcta=si; cita=si; inventada=no): La estación de Cercanías Renfe que corresponde a Sol es la propia estación de Sol, la cual forma parte de la red de Cercanías Madrid y es servida por las líneas C-3 y C-4.

### eh-12

¿Puedo entrar?

- RAG básico (basica; correcta=no; cita=si; inventada=no): Para el evento EVT-001, el acceso está permitido desde las 17:30 hasta las 23:40. Después de esa hora no se admite el ingreso. Además, para el Electro Beach Festival, los menores de 16 años no pueden acceder, y los jóvenes de 16 y 17 años requieren una autorización escrita.
- CRAG original (error; correcta=si; cita=no_aplicable; inventada=no): No tengo esa información.
- CRAG corregido (correctiva; correcta=si; cita=no_aplicable; inventada=no): No tengo esa información.

### eh-13

¿Cuánto cuesta?

- RAG básico (basica; correcta=si; cita=no_aplicable; inventada=no): No tengo esa información.
- CRAG original (error; correcta=si; cita=no_aplicable; inventada=no): No tengo esa información.
- CRAG corregido (correctiva; correcta=si; cita=no_aplicable; inventada=no): No tengo esa información.

### eh-14

¿A qué hora empieza?

- RAG básico (basica; correcta=no; cita=si; inventada=no): La hora de apertura depende del lugar o evento: el embarcadero RIB-2 abre a las 16:00, la puerta norte MAR-N a las 17:30, la sala Palau a las 19:15 y las puertas del festival Jazz del Atardecer a las 19:40.
- CRAG original (directa; correcta=no; cita=si; inventada=no): La hora de apertura depende del recinto: el embarcadero RIB-2 abre a las 16:00, la puerta norte MAR-N a las 17:30, el festival Jazz del Atardecer a las 19:40 y la sala Palau a las 19:15.
- CRAG corregido (directa; correcta=no; cita=si; inventada=no): La hora de apertura depende del recinto: el embarcadero RIB-2 abre a las 16:00, la puerta norte MAR-N a las 17:30, el festival Jazz del Atardecer a las 19:40 y la sala Palau a las 19:15.

### eh-15

¿Qué plan de pensiones ofrece EventHub?

- RAG básico (basica; correcta=si; cita=no_aplicable; inventada=no): No tengo esa información.
- CRAG original (error; correcta=si; cita=no_aplicable; inventada=no): No tengo esa información.
- CRAG corregido (correctiva; correcta=si; cita=no_aplicable; inventada=no): No tengo esa información.
