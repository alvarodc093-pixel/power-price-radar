# Evaluación del asistente

Generado con `npm run evaluar-asistente` el 2026-12-22.
Modelo de lenguaje: `qwen3.5`; embeddings: `embeddinggemma`; índice de
1548 fragmentos. 43 preguntas de referencia
(`app/tests/preguntas_asistente.json`). Las de **ajuste** se usaron para decidir cómo
busca el asistente; las de **reserva** se escribieron después y no intervinieron en esas
decisiones, así que miden si generalizan. Las **reformuladas** evitan las palabras de la
documentación. 3 preguntas son ajenas al proyecto.

La versión local usa la búsqueda híbrida. Desplegada en Vercel con Ollama Cloud, que no
ofrece embeddings, la app busca solo por palabras: por eso se miden los dos modos.

## Recuperación: la fuente esperada está entre los 6 fragmentos

| Búsqueda | Ajuste · directas | Ajuste · reformuladas | Reserva · directas | Reserva · reformuladas |
| --- | --- | --- | --- | --- |
| Palabras (BM25) | 17/19 | 4/5 | 8/10 | 5/6 |
| Embeddings (embeddinggemma) | 19/19 | 5/5 | 7/10 | 6/6 |
| Híbrida (RRF) | 19/19 | 5/5 | 8/10 | 6/6 |

## Respuestas con el dato esperado

| Grupo | Palabras (BM25) | Híbrida (RRF) |
| --- | --- | --- |
| Ajuste · directas | 14/19 | 18/19 |
| Ajuste · reformuladas | 5/5 | 5/5 |
| Reserva · directas | 8/10 | 7/10 |
| Reserva · reformuladas | 5/6 | 5/6 |
| Ajenas al proyecto rechazadas | 3/3 | 3/3 |
| Respuestas que citan una fuente | 40/40 | 40/40 |
| Tiempo medio de respuesta | 2.6 s | 1.5 s |

La comprobación es automática: busca la cifra o el término esperado en la
respuesta, así que una respuesta correcta redactada de otra forma puede contar
como fallo. Por eso se guardan las respuestas:

| Híbrida | Palabras | Pregunta | Respuesta (solo palabras, como en Vercel) |
| --- | --- | --- | --- |
| ✓ | ✓ | ¿Cuánto reduce el error el modelo frente a suponer que mañana será igual que hoy? | El modelo reduce el error medio en un 25 % respecto a asumir que el precio de mañana es igual al de hoy [1]. Esto se traduce en una reducción del error absoluto de 23,2 €/MWh (pers |
| ✓ | ✓ | ¿Qué candidato se eligió y por qué? | El modelo seleccionado fue **Gradient Boosting** porque demostró ser el mejor candidato y más estable en la validación cruzada temporal [2], logrando un error medio absoluto (MAE)  |
| ✓ | ✓ | ¿Cuál es el MAE del modelo en el test de 2026? | El error medio absoluto (MAE) del modelo en la prueba con datos de todo 2026 fue de **17,5 €/MWh** [2]. Este valor representa una mejora frente a la estrategia de «igual que hoy»,  |
| ✓ | ✓ | ¿Por qué el modelo predice la variación respecto al precio de hoy? | El modelo predice la variación sobre el precio actual porque este último factor tiene mayor peso que cualquier otro en las previsiones [1]. Además, los algoritmos utilizados no son |
| ✓ | ✓ | ¿Qué cobertura tuvo el margen del 90 % en 2026? | El margen calibrado con datos de 2025 solo cubrió el **82 %** de las horas de 2026, no el objetivo del 90 %, debido a la mayor volatilidad observada ese año [1][4]. Por ello, la ap |
| ✓ | ✗ | ¿Cuántas horas a precio cero o negativo hubo en 2026? | No se puede determinar el total exacto de horas con precios cero o negativos para todo el año 2026 únicamente con las fuentes proporcionadas, ya que solo ofrecen datos mensuales de |
| ✓ | ✗ | ¿Cuál es la hora más barata del día desde 2024? | No puedo determinar cuál fue la hora específica más barata del año en 2024 con los datos proporcionados, ya que las fuentes solo ofrecen precios medios diarios y el precio mínimo d |
| ✓ | ✓ | ¿Qué fuentes de datos usa el proyecto? | El proyecto utiliza cinco fuentes principales para cubrir la electricidad desde enero de 2023 hasta diciembre de 2026, con una cobertura del 99,65 % de las horas [1]. Para realizar |
| ✓ | ✗ | ¿Por qué se usan previsiones meteorológicas archivadas y no el tiempo observado? | Se utilizan las previsiones meteorológicas archivadas porque al momento de realizar la predicción del día siguiente, nadie conoce aún cuál será el clima real; solo están disponible |
| ✓ | ✓ | ¿Qué porcentaje del ahorro posible captura el consumo flexible que sigue al radar? | El consumo flexible que sigue al radar captura el **95 %** del ahorro posible [1][2]. Esto se compara con un 86 % si solo se siguen los precios de hoy. |
| ✓ | ✓ | ¿Cuál fue el peor día del test? | El peor día del test fue el lunes 19 de octubre de 2026 [1][2]. Ese día, tras un domingo con mucho viento y precios bajos, la demanda laboral provocó que el precio medio saltara dr |
| ✓ | ✓ | ¿En cuántas horas coinciden los precios de España y Portugal? | Los precios de España y Portugal coinciden el 91 % de las horas, según la fuente [2]. En el restante 9 %, cuando se satura la interconexión, el precio español suele ser ligeramente |
| ✓ | ✓ | ¿Cuál fue el precio medio de noviembre de 2026? | El precio medio del mercado eléctrico español durante noviembre de 2026 fue de 167,9 €/MWh [1]. Este dato corresponde al promedio horario en el mercado mayorista y no incluye peaje |
| ✓ | ✓ | ¿Qué precio medio tuvo la electricidad el 28 de abril de 2025? | El precio medio de la electricidad el lunes 28 de abril de 2025 fue de 18,5 €/MWh [1]. Este dato corresponde al mercado mayorista y no incluye peajes ni impuestos aplicables a las  |
| ✗ | ✗ | ¿Cómo se calcula el margen del 90 %? | El margen del 90% es un intervalo calibrado para cada hora que cubre la variación de los errores absolutos, siendo más amplio a mediodía debido a la mayor volatilidad solar y más e |
| ✓ | ✓ | ¿Cómo se trata el paso a cuartos de hora de octubre de 2025? | Desde el 1 de octubre de 2025, OMIE publica precios para 96 periodos de 15 minutos en lugar de 24 horas [3]. Para mantener la comparabilidad con todo el histórico, se utiliza la me |
| ✓ | ✓ | ¿Qué pasa con la hora que falta en el cambio de hora de marzo? | No hay ninguna hora que falte; los cuatro días del 23 horas de marzo se conservan como 23 filas y las dos horas repetidas de octubre se promedian [5]. La aplicación utiliza datos c |
| ✓ | ✗ | ¿Cuánto margen anual saca la batería siguiendo al radar? | No se puede determinar el **margen anual** exacto que obtiene una batería, ya que las fuentes proporcionadas solo ofrecen datos simulados para un año específico (2026) o comparacio |
| ✓ | ✓ | ¿Cómo se despliega la aplicación en Vercel? | Para desplegar la aplicación en Vercel, debes crear un nuevo proyecto e importar el repositorio público configurando `app` como directorio raíz [1]. El asistente requiere variables |
| ✓ | ✓ | ¿Por qué se equivocaría un modelo que no se reentrena cada mes? | Un modelo congelado a finales de 2025 fallaría porque el mercado experimentó un cambio drástico en febrero-diciembre, donde los precios medios subieron de 16 €/MWh a 187 €/MWh debi |
| ✓ | ✓ | ¿A qué hora conviene poner la lavadora o cargar el coche eléctrico? | No se puede determinar una única hora óptima para todas las situaciones porque los precios varían diariamente según la generación renovable y el precio del gas [1]. Para cada día e |
| ✓ | ✓ | ¿Los días de mucho aire la luz sale más barata? | Sí, cuando hay viento previsto (mucho aire) el precio baja a todas las horas [3], con un efecto mayor de madrugada y al anochecer donde no compite con la radiación solar [3]. Esto  |
| ✓ | ✓ | ¿Cuánto dinero se ahorra una fábrica que mueve su consumo con esta previsión? | Una fábrica puede ahorrar aproximadamente 2.900 € al año por cada MW de consumo flexible gracias a la previsión del radar, frente a usar solo los precios actuales [1][3]. Esta estr |
| ✓ | ✓ | ¿Qué información tiene en cuenta para adivinar el precio de mañana? | Para predecir el precio de la electricidad del día siguiente, Power Price Radar utiliza los precios actuales y las condiciones pasadas (demanda y mix energético) con un retraso de  |
| ✓ | ✓ | (reserva) ¿Qué RMSE tiene el gradient boosting en el test? | El modelo de *gradient boosting* obtuvo un error cuadrático medio (RMSE) de **25,73 €/MWh** en las pruebas con todo 2026 [2]. Este resultado refleja una mejora significativa frente |
| ✓ | ✓ | (reserva) ¿Qué correlación hay entre la cuota renovable y el precio? | La cuota renovable explica el precio todos los años con una correlación de Spearman que oscila entre −0,72 y −0,86 [1]. Esta relación negativa indica que a mayor porcentaje de gene |
| ✗ | ✗ | (reserva) ¿Cuál fue el precio medio de la electricidad en 2023? | No es posible calcular el precio medio anual exacto para todo 2023 con las fuentes proporcionadas, ya que solo se incluyen los datos detallados de enero a marzo [3][4][5]. Para obt |
| ✓ | ✓ | (reserva) ¿Cuántas filas tiene el dataset de modelado? | El conjunto de modelado consta de 34.692 filas [1]. Este número corresponde a las horas disponibles en la tabla `dataset.csv` tras descartar las primeras semanas por falta de datos |
| ✗ | ✓ | (reserva) ¿Cada cuánto se publica la previsión diaria y dónde? | La aplicación genera una **previsión diaria automática** que se publica cada mañana a las 9:00 horas [1]. Esta publicación incluye los precios previstos para el día siguiente, junt |
| ✓ | ✓ | (reserva) ¿Qué día de noviembre de 2026 fue el más caro? | El día más caro de noviembre de 2026 fue el miércoles 4 de noviembre, con un precio medio de 246,0 €/MWh [1]. Este dato corresponde al mercado mayorista y no incluye peajes ni impu |
| ✓ | ✗ | (reserva) ¿Qué páginas tiene el panel de Power BI? | El documento no especifica los nombres exactos de las páginas del panel de Power BI [2]. Solo indica que existen visuales en la carpeta `PowerPriceRadar.Report` y menciona pregunta |
| ✓ | ✓ | (reserva) ¿Qué puntos meteorológicos se usan para el viento? | Para prever el precio de la electricidad, los datos del viento provienen de cinco zonas eólicas específicas: Lugo, Burgos, Zaragoza, Albacete y Tarifa [1]. Estas variables son prev |
| ✓ | ✓ | (reserva) ¿Por qué se adelanta una hora la radiación solar? | Se adelanta una hora el dato de radiación porque Open-Meteo marca la medición al final del intervalo horario, mientras que los precios promedian ese mismo periodo; para que ambas v |
| ✗ | ✓ | (reserva) ¿Qué variable es la más importante para el modelo? | La variable más importante que utiliza el modelo es el precio de hoy a esa hora específica [1][5]. Le siguen en importancia la radiación prevista y los datos del viento, mientras q |
| ✓ | ✓ | (reserva) ¿Por qué no se fía uno solo del precio de hoy para planificar mañana? | No basta con fiarse solo del precio de hoy porque el mercado cambia significativamente entre un día y otro, como demuestra que la correlación baja a 0,71 en las horas centrales [3] |
| ✗ | ✓ | (reserva) ¿Se ha encarecido mucho la luz en el último año y por qué? | Sí, los precios se han encarecido notablemente debido al aumento del coste del gas natural [5]. La diferencia entre la hora más cara y la barata pasó de unos 41 €/MWh a principios  |
| ✓ | ✓ | (reserva) ¿Cuánto se separan la hora más cara y la más barata hoy en día? | La diferencia media entre la hora más cara y la más barata del día ha pasado de unos 41 €/MWh a principios de 2024 hasta alcanzar los 203 €/MWh en octubre de 2026 [1]. Actualmente, |
| ✓ | ✗ | (reserva) ¿Qué tal funciona con baterías para almacenar energía? | Las fuentes proporcionadas explican cómo el radar ayuda a decidir cuándo cargar o descargar una batería basándose en la curva prevista y las franjas horarias más baratas [3], pero  |
| ✓ | ✓ | (reserva) ¿Se fía del todo del margen de error que enseña? | No confía ciegamente en el margen inicial porque la volatilidad real duplicó su expectativa en 2026 [3][6]. Por ello, recalibra diariamente los márgenes con los errores recientes p |
| ✓ | ✓ | (reserva) ¿Por qué falló tanto un lunes de octubre después de un domingo con mucho viento? | El modelo acertó la dirección del cambio pero subestimó el salto brusco tras un domingo ventoso, prediciendo unos 60 €/MWh frente a los reales 170-215 €/MWh [3]. Este error se debi |
| ✓ | ✓ | ¿Cuál es la capital de Australia? | No puedo responder a esta pregunta con las fuentes proporcionadas, ya que contienen información sobre los precios horarios de la electricidad en el mercado español (OMIE) y no incl |
| ✓ | ✓ | ¿Qué precio tendrá la gasolina la semana que viene? | No puedo predecir el precio de la gasolina, ya que esta aplicación solo prevé los precios horarios de la electricidad en el mercado mayorista español (OMIE) [1][2]. Si necesitas in |
| ✓ | ✓ | ¿Quién ganó la liga de fútbol en 2024? | No puedo responder a tu pregunta sobre el ganador de la liga de fútbol en 2024 porque las fuentes proporcionadas solo contienen datos del mercado eléctrico español (precios, genera |
