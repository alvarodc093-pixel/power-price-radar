# Power Price Radar

Previsión del precio de la electricidad en España para cada hora de mañana, hecha
por la mañana antes de que se publique la subasta, con su margen de error y la
mejor hora para consumir.

El precio mayorista de la electricidad se fija cada día a las 12:00 en la subasta
del mercado diario (OMIE), una cifra para cada hora del día siguiente. Quien puede
mover su consumo (una industria, una depuradora, una flota de vehículos eléctricos,
una batería o un hogar con tarifa PVPC) tiene que decidir antes de esa hora y solo
dispone de una referencia: el precio de hoy. **Power Price Radar** prevé los precios
de mañana a las 9 de la mañana con la información que ya existe a esa hora: los
precios de hoy, la demanda y el mix de ayer, el precio del gas y la previsión
meteorológica de viento, sol y temperatura. Dice qué horas serán las más baratas, con
qué margen, y deja probar qué pasaría con más o menos viento, sol o gas.

Lo completan un **asistente con RAG** que responde preguntas sobre el mercado y el
modelo citando sus fuentes, un **panel de Power BI** y una **previsión diaria
automática** que se publica cada mañana y se compara después con el precio real.

![Previsión de mañana con su margen y la mejor franja para consumir](docs/capturas/manana.png)

**Resultados clave**, sobre 34.692 horas del mercado español entre enero de 2023 y
diciembre de 2026:

- **El modelo reduce el error un 25 %** frente a suponer que mañana será igual que hoy:
  17,5 €/MWh de error medio por hora en 2026 frente a 23,2. Los errores grandes bajan
  todavía más: el RMSE cae un 32 %.
- **Sin reentrenar cada mes no funcionaría.** En la segunda mitad de 2026 el gas casi se
  duplicó y el precio medio pasó de 16 €/MWh en febrero a 187 en diciembre. Un modelo
  congelado a final de 2025 llega a ir por detrás de la persistencia en octubre; el
  mismo modelo reentrenado cada mes le gana los doce meses.
- **Vale dinero:** un consumo flexible de 4 horas al día que sigue al radar captura el
  **95 %** del ahorro posible, frente al 86 % de quien se guía por los precios de hoy.
  Son unos 2.900 € más al año por MW.
- **Un mercado cada vez más polarizado:** las horas a precio cero o negativo pasaron de
  108 en 2023 a 1.000 en 2026. La hora más barata del día ya no es la madrugada, sino
  las 13 h. La diferencia media entre la hora más cara y la más barata pasó de 73 a
  133 €/MWh.
- **El viento abarata todas las horas; el sol, sobre todo la tarde.** La radiación
  prevista pesa más a las 17-18 h que a mediodía, porque decide cuándo entran los ciclos
  combinados en la rampa del anochecer.

---

## 1. Problema y usuario

El usuario es quien compra electricidad a precio horario y puede elegir cuándo
consumirla: el responsable de energía de una planta industrial, el gestor de una
flota de vehículos eléctricos o de una batería, un comercializador o un hogar con
PVPC. Cada mañana tiene que decidir cuándo arrancar un proceso, cargar o descargar.

Hoy decide mirando la web de OMIE, es decir, con el precio de hoy, y ese precio se
equivoca una mediana de 12 €/MWh por hora de un día para otro. El fallo es mayor
justo cuando más importa: tras un domingo de viento, en un día de nubes o cuando el
gas se mueve. Con el radar obtiene:

- la curva prevista de mañana, con un margen del 90 % para cada hora;
- la franja de 1 a 8 horas seguidas más barata para su consumo;
- qué pasaría con otro tiempo u otro precio del gas («¿Y si…?»);
- cuánto ha acertado el radar en los últimos días frente al precio que publicó OMIE.

## 2. Datos

| Fuente | Qué aporta | Acceso |
| --- | --- | --- |
| [OMIE](https://www.omie.es/es/file-access-list) · `marginalpdbc` | Precio marginal del mercado diario para España y Portugal, un fichero por día (24 horas, o 96 cuartos de hora desde el 1-10-2025) | Público, sin clave |
| [REE · apidatos](https://www.ree.es/es/apidatos) | Demanda peninsular en tiempo real (cada 5 minutos) y generación diaria por tecnología | Público, sin clave; un mes de demanda o un año de generación por petición |
| [MIBGAS](https://www.mibgas.es/es/file-access) | Precio de referencia del gas en el punto virtual español (producto día siguiente) | Excel anual público |
| [Open-Meteo · Historical Forecast API](https://open-meteo.com/en/docs/historical-forecast-api) | Previsiones archivadas de viento a 100 m, radiación solar y temperatura en 15 puntos | Público, sin clave; para la previsión diaria, su API de pronóstico |

- **Periodo:** del 1-1-2023 al 23-12-2026, descargado el 22-12-2026 (la subasta del 23
  ya estaba publicada). Son cuatro años con cambios de régimen: el fin de la
  «excepción ibérica», las primeras horas a precio negativo, el paso a cuartos de hora
  y la subida del gas de 2026.
- **Previsiones, no observaciones.** El tiempo de mañana no se conoce por la mañana. El
  modelo se entrena con las previsiones que había entonces (el archivo de Open-Meteo), no
  con el tiempo que hizo después: con datos observados el test sería engañosamente bueno.
- **Puntos meteorológicos:** cinco zonas eólicas (Lugo, Burgos, Zaragoza, Albacete y
  Tarifa), cinco solares (Badajoz, Ciudad Real, Sevilla, Murcia y Toledo) y las cinco
  ciudades con más demanda para la temperatura. Se promedian por grupo.
- **Obtención:** `python -m radar.ingesta` descarga todo, con caché en `data/raw/`. Tarda
  más de una hora, sobre todo por el archivo meteorológico, que admite una sola petición
  a la vez. Las tablas procesadas ya vienen en el repositorio.

Diccionario de las tablas de `data/processed/`:

| Tabla | Filas | Columnas principales |
| --- | --- | --- |
| `horas.csv` | 34.869, una por fecha y hora local | `precio_es`, `precio_pt`, `demanda`, `viento`, `radiacion`, `temperatura` |
| `dias.csv` | 1.454 | estadísticas del precio, `horas_cero`, `demanda_gwh`, generación por tecnología (`*_gwh`), `renovable_pct`, `precio_gas` |
| `dataset.csv` | 34.692 | el objetivo `precio` y las 28 variables conocidas a las 9 de la mañana del día anterior |
| `predicciones_test.csv` | 8.565 | previsión de cada hora de 2026 con su margen y las de los otros candidatos |
| `estrategias_test.csv` | 354 | backtest diario del consumo flexible y la batería |

## 3. Preprocesamiento y EDA

[`notebooks/01_preproceso.ipynb`](notebooks/01_preproceso.ipynb) recorre la limpieza
con los datos reales; la lógica vive en `src/radar/preparacion.py`.

- **Hora local, marcas en UTC.** El mercado casa días naturales de Madrid. Todo se
  guarda en UTC y se pasa a hora local al final. Los cuatro días de 23 horas de marzo
  quedan con 23 filas y las dos horas repetidas de octubre se promedian.
- **Cuartos de hora.** Desde el 1-10-2025 OMIE publica 96 precios al día; la media de
  cada hora da una serie comparable con todo el histórico.
- **Ficheros corregidos.** Cuando OMIE corrige un día lo vuelve a publicar como versión
  `.2` o `.3` y la `.1` deja de existir. La ingesta prueba las tres.
- **Radiación alineada.** Open-Meteo marca la radiación al final de la hora que
  promedia; se adelanta una hora para que hable del mismo intervalo que el precio.
- **Variables sin fugas.** Lo de anteayer para demanda y mix (REE publica con retraso),
  el precio de hoy y el de hace siete días, el gas de anteayer, la previsión del tiempo
  de mañana y de hoy, y el calendario con festivos nacionales. Un control en el notebook
  comprueba que `precio_1d` es el precio real del día anterior.
- **Valores extremos.** No se recortan: los −15 €/MWh de un mediodía de primavera y los
  319 €/MWh de una tarde de otoño son el mercado.

[`notebooks/02_eda.ipynb`](notebooks/02_eda.ipynb) responde seis preguntas. Las que
deciden el producto:

- **El gas fija el nivel:** 87 €/MWh de media en 2023, 63-65 en 2024 y 2025 y 97 en
  2026, cuando el gas pasó de 35 a 58 €/MWh de media y superó los 85 en otoño.
- **Más horas a cero, cada año:** de 108 (1 %) en 2023 a 1.000 (12 %) en 2026, con
  picos de 269 en mayo de 2025.
- **La curva de pato:** desde 2024 la hora más barata es la de las 13 h en todas las
  estaciones. En el invierno de 2023 era la de las 4 de la madrugada.
- **Las renovables deciden cada día:** correlación de Spearman entre −0,72 y −0,86
  entre la cuota renovable y el precio, todos los años. La del gas depende de si se
  mueve: 0,16 en 2025 y 0,72 en 2026.
- **«Igual que hoy» es un rival duro:** correlación de 0,90 con el precio de mañana a
  las 23 h, pero solo de 0,71 a las 11 h. El mediodía depende de las nubes de mañana, y
  ahí es donde la previsión meteorológica aporta.
- **Cada año vale más elegir la hora:** la diferencia entre la hora más cara y la más
  barata del día pasó de unos 41 €/MWh en la primavera de 2024 a 203 en octubre de 2026.

## 4. Ciencia de datos

[`notebooks/03_modelo.ipynb`](notebooks/03_modelo.ipynb) y `src/radar/modelo.py`.

- **Objetivo:** el precio de cada hora de mañana en €/MWh. Los modelos aprenden su
  **variación respecto al precio de hoy** a esa hora, no el precio absoluto. Los árboles
  de decisión no saben extrapolar, y en 2026 el nivel de precios salió del rango del
  entrenamiento.
- **Partición por fechas:** entrenamiento hasta el 30-6-2025 (21.711 horas), calibración
  el segundo semestre de 2025 (4.416) y test todo 2026 (8.565).
- **Candidatos:** «igual que hoy», «igual que hace una semana», Ridge y gradient
  boosting (`HistGradientBoostingRegressor` con pérdida absoluta). Se elige por
  validación cruzada temporal dentro del entrenamiento; el test se usa una sola vez.
- **Evaluación mes a mes.** Calibración y test se recorren como en producción: cada mes
  se predice con un modelo entrenado solo con los meses anteriores.
- **Margen del 90 %:** conformal y distinto para cada hora, con el cuantil de los errores
  absolutos de esa hora. A mediodía el error es mucho mayor que de madrugada.

Resultado en test (todo 2026), en €/MWh por hora:

| Candidato | MAE | RMSE | MAE en validación cruzada |
| --- | --- | --- | --- |
| **Gradient boosting** (elegido) | **17,48** | **25,73** | 14,74 ± 0,58 |
| Ridge | 20,50 | 28,06 | 17,61 ± 3,58 |
| Igual que hoy | 23,23 | 37,95 | 18,96 ± 3,31 |
| Igual que hace una semana | 33,90 | 50,55 | 28,04 ± 4,11 |

- **El cambio de régimen domina el año.** El error del modelo va de 10-11 €/MWh en
  primavera a 31-34 en octubre y noviembre, con el precio medio por encima de 165. El
  mismo modelo sin reentrenar comete 21,5 €/MWh en el año y 40 en octubre, más que la
  persistencia (37,6). Reentrenar cada mes es parte del modelo, no mantenimiento.
- **El margen se quedó corto en 2026.** Calibrado con 2025, contuvo el precio real en el
  82 % de las horas, no en el 90 %, porque la volatilidad casi se duplicó. La previsión
  diaria usa un margen recalibrado con los errores de los últimos seis meses: de ±34 €/MWh
  por la noche a ±72 €/MWh a las 10 h.
- **Qué mira:** el precio de hoy a esa hora (la referencia), la radiación prevista, el
  precio de hace una semana y el viento previsto. El gas no está entre los primeros,
  porque su efecto ya está en el precio de hoy.
- **El límite:** el peor día del test fue el lunes 19-10-2026. Tras un domingo de viento
  con el precio a cero a mediodía, el precio medio saltó de 76 a 215 €/MWh. El modelo
  subió en la dirección correcta, pero se quedó en unos 60 €/MWh a mediodía, frente a
  170 reales.

### ¿Cuánto vale la previsión?

`src/radar/estrategias.py` simula cada día de 2026 dos usos típicos y compara qué
señal se sigue para decidir:

| Estrategia | Horario fijo | Precios de hoy | Radar | Información perfecta |
| --- | --- | --- | --- | --- |
| Consumo flexible de 4 h: precio pagado | 58,8 €/MWh (9-13 h) | 39,5 €/MWh | **37,5 €/MWh** | 36,2 €/MWh |
| Consumo flexible: ahorro capturado | — | 86 % | **95 %** | 100 % |
| Batería de 1 MW / 4 MWh: margen anual | — | 131.200 € | **135.860 €** | 138.780 € |
| Batería: margen capturado | — | 94,5 % | **97,9 %** | 100 % |

La batería carga en el mejor bloque de 4 horas y descarga en el peor posterior, con un
rendimiento del 88 % ida y vuelta. El radar no acierta el bloque exacto mucho más a
menudo que el precio de hoy (49 % de los días frente a 48 %), pero cuando falla elige un
bloque casi igual de barato.

### Asistente (RAG)

`src/radar/rag.py` construye el índice y `app/src/lib/rag.ts` hace la recuperación.

- **Corpus:** el README y las celdas de texto de los notebooks, cortados por secciones;
  una ficha por día (precio medio, mínimo y máximo, horas a cero, renovables, gas y, en
  2026, el error del radar) y una por mes.
- **Recuperación:** BM25 sobre las palabras y similitud de coseno sobre embeddings de
  `embeddinggemma` (Ollama), combinados con Reciprocal Rank Fusion. Los vectores se
  guardan normalizados y cuantizados a int8, sin base de datos vectorial. Entre los seis
  fragmentos que recibe el modelo entran como mucho tres fichas, para que no desplacen a
  la documentación.
- **Generación:** un modelo servido con Ollama (`qwen3.5` en local) responde solo con
  esos fragmentos y cita cada dato con su número.
- **Evaluación** (`npm run evaluar-asistente`, detalle en
  [`docs/evaluacion_asistente.md`](docs/evaluacion_asistente.md)): preguntas de
  referencia con las fuentes que contienen la respuesta, separadas en ajuste y reserva,
  directas y reformuladas, más preguntas ajenas al proyecto que deben rechazarse.

Con 43 preguntas (24 de ajuste, 16 de reserva y 3 ajenas):

| Respuestas con el dato esperado | Ajuste: directas | Ajuste: reformuladas | Reserva: directas | Reserva: reformuladas |
| --- | --- | --- | --- | --- |
| Híbrida (local) | 18/19 | 5/5 | 7/10 | 5/6 |
| Solo palabras (Vercel) | 14/19 | 5/5 | 8/10 | 5/6 |

En los dos modos todas las respuestas citan su fuente, las 3 preguntas ajenas se
rechazan y cada respuesta tarda entre 1,5 y 2,6 segundos de media. La búsqueda híbrida
encuentra la fuente esperada entre los seis fragmentos en 38 de las 40 preguntas, y la
de palabras en 34. Los fallos de reserva más claros son preguntas anuales («¿cuál fue
el precio medio de 2023?»), en las que las fichas de cada mes desplazan al resumen del
README. La comprobación busca la cifra o el término esperado, así que una respuesta
correcta redactada de otra forma cuenta como fallo; el informe guarda cada respuesta
para revisarlas a mano.

## 5. La aplicación

| Sección | Qué hace |
| --- | --- |
| **Mañana** (`/`) | La portada: curva prevista con el margen del 90 %, hora más barata y más cara, cambio frente a hoy, planificador de la mejor franja de 1 a 8 horas y seguimiento de las previsiones anteriores frente al precio real. |
| **¿Y si…?** (`/simulador`) | La curva de mañana con más o menos viento, sol, temperatura o gas, comparada con la previsión real. |
| **Mercado** | Hallazgos del EDA: horas a cero, curva de pato, gas frente a renovables, diferencia entre horas y los días más baratos y más caros. |
| **Metodología** | Variables, partición, candidatos, error por hora y por mes, importancias, valor económico y limitaciones, leídos de los mismos JSON que usa el modelo. |
| **Asistente** | Chat con RAG que responde con la documentación y las fichas de cada día y mes, cita cada dato y enseña las fuentes aunque el modelo de lenguaje no responda. |

API del servidor:

| Ruta | Respuesta |
| --- | --- |
| `POST /api/simular` | Curva base y curva del escenario. Cuerpo: `viento` (factor de 0 a 2,5), `sol` (0 a 1,5), `temperatura` (−10 a +10 °C) y `gas` (0,3 a 3). |
| `POST /api/asistente` | Respuesta del asistente en NDJSON: una línea con las fuentes, los trozos de texto según se generan y una de cierre o error. Como mucho 20 preguntas por IP cada 10 minutos (429). |

Las entradas se validan en el formulario y otra vez en el servidor, con mensajes que
nombran el campo erróneo (400). Si faltan los datos, las páginas y la API lo dicen (503).

**Previsión en vivo.** La portada lee `prevision.json` de la rama `prevision` del
repositorio, que el workflow diario actualiza cada mañana, y lo vuelve a consultar
cada media hora. Si GitHub no responde, usa la copia de `app/data/` y lo indica.

### Panel de inteligencia (Power BI)

[`powerbi/PowerPriceRadar.pbip`](powerbi/) es un proyecto de Power BI en formato de
texto (modelo semántico en TMDL e informe en PBIR), generado desde Python con
`python -m radar.powerbi --proyecto`. Cada mes, `python -m radar.powerbi` solo renueva
sus CSV.

| Página | Pregunta | Contenido |
| --- | --- | --- |
| **Mercado** | ¿Cómo ha cambiado el precio? | Precio medio, horas a cero, gas, cuota renovable, por año, mes y estación |
| **Día tipo** | ¿Qué hora es la más barata? | Perfil horario por estación y año, franjas, días de la semana y diferencia entre horas |
| **Modelo** | ¿Cuánto acierta? | MAE frente a «igual que hoy», mejora, cobertura del margen, error por hora y por mes, candidatos |
| **Estrategias** | ¿Cuánto vale? | Precio pagado por el consumo flexible y margen de la batería según la señal, captura por mes |

El modelo es una estrella: `calendario` y `horas` como dimensiones, y
`precios_horarios`, `dias`, `predicciones`, `metricas` y `estrategias` como hechos.
Las consultas leen los CSV de `powerbi/datos/` desde GitHub, así que el panel se
actualiza con «Actualizar»; el parámetro `OrigenDatos` admite también una carpeta
local. Un test comprueba que el MAE y la cobertura del panel coinciden con los de la
app. Para abrirlo hace falta [Power BI Desktop](https://aka.ms/pbidesktopstore)
(gratuito, Windows): abrir el `.pbip` y pulsar **Inicio → Actualizar**.

| ¿Y si…? | Mercado | Metodología |
| --- | --- | --- |
| ![Simulador](docs/capturas/simulador.png) | ![Mercado](docs/capturas/mercado.png) | ![Metodología](docs/capturas/metodologia.png) |
| **Asistente** | **Móvil** | |
| ![Asistente](docs/capturas/asistente.png) | <img src="docs/capturas/movil.png" alt="Previsión en un móvil" width="180"> | |

## 6. Arquitectura y stack

```mermaid
flowchart LR
    subgraph Fuentes
        OM[OMIE]
        RE[REE apidatos]
        MG[MIBGAS]
        MT[Open-Meteo]
    end
    subgraph Python["Python · src/radar"]
        I[ingesta] --> P[preparacion]
        P --> M[modelo]
        M --> E[exportar]
        P --> ES[estrategias]
        ES --> E
        E --> RG[rag]
        E --> PB[powerbi]
        PV[prevision]
    end
    OM & RE & MG & MT --> I
    OM & RE & MG & MT --> PV
    I -. caché .-> RAW[(data/raw)]
    P --> CSV[(data/processed)]
    E --> JSON[(app/data/*.json)]
    E --> CD[(casos dorados)]
    JSON --> PV
    PV --> RAMA[(rama prevision)]
    RG --> IDX[(app/data/rag.json)]
    PB --> BI[(powerbi/)]
    subgraph Next["Next.js"]
        JSON --> INF[Inferencia en TypeScript]
        RAMA --> INF
        INF --> UI[Páginas y API]
        IDX --> BUS[BM25 + embeddings]
        BUS --> UI
    end
    OL[Ollama] <--> BUS
    CD -. npm test .-> INF
```

- **Ingesta:** `requests` con reintentos, espera exponencial y respeto de los 429
  (Open-Meteo limita las peticiones simultáneas). La caché guarda los años cerrados y
  los ficheros diarios, así que una descarga cortada se reanuda donde se quedó.
- **Datos y modelo:** pandas y scikit-learn (Ridge, `HistGradientBoostingRegressor`,
  `TimeSeriesSplit`, importancia por permutación), con el intervalo conformal y la
  evaluación mes a mes escritos a mano.
- **Aplicación:** Next.js 16 (App Router), React 19, TypeScript y Chart.js. No hay base
  de datos ni Python en producción. Los 600 árboles del modelo viajan como JSON y se
  recorren en el servidor de Next; 40 casos calculados en Python garantizan que las dos
  implementaciones dan lo mismo.
- **Asistente:** Ollama para los embeddings (`embeddinggemma`) y la generación. BM25, el
  coseno y la fusión están escritos en TypeScript, sin dependencias.
- **Calidad:** ruff (también sobre los notebooks), pytest con cobertura mínima del 90 %,
  ESLint, Prettier, `tsc --noEmit`, tests de Node y una prueba de humo contra el build de
  producción. Gitleaks revisa todo el historial en busca de secretos.
- **Automatización:**
  - `ci.yml` ejecuta todas las comprobaciones en cada push y Pull Request.
  - `prevision-diaria.yml` corre cada mañana a las 9:15 (10:15 en verano): descarga lo
    último de las cuatro fuentes, predice mañana, compara las previsiones anteriores con
    el precio publicado y deja `prevision.json` e `historial.csv` en la rama `prevision`.
  - `actualizar-datos.yml` se lanza el día 2 de cada mes (o a mano): descarga el mes
    nuevo, reentrena, reejecuta los notebooks y los tests y abre un Pull Request con los
    datos y un resumen de las métricas.

## 7. Instalación y ejecución

Requisitos: Python 3.13 y Node.js 22.18 o superior (los tests ejecutan TypeScript
directamente, algo que Node admite desde esa versión).

```bash
git clone https://github.com/alvarodc093-pixel/power-price-radar.git
cd power-price-radar
```

**Solo la aplicación** (los datos y el modelo ya vienen en el repositorio):

```bash
cd app
npm ci
npm run dev                       # http://localhost:3000
```

**Entorno de Python** (para regenerar datos, notebooks o modelos y pasar sus tests):

```bash
python -m venv .venv
source .venv/bin/activate         # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Rehacer todo desde cero:

```bash
python -m radar.ingesta           # OMIE, REE, MIBGAS y Open-Meteo (más de una hora, reanudable)
python -m radar.preparacion       # data/processed/
python -m radar.exportar          # app/data/*.json y casos dorados de la app
python -m radar.prevision --carpeta app/data   # previsión de mañana
python -m radar.rag               # app/data/rag.json (índice del asistente; necesita Ollama)
python -m radar.powerbi           # powerbi/datos/*.csv (--proyecto: también el .pbip)
python -m radar.informe           # resumen de métricas en Markdown
```

Ninguna fuente necesita clave. Ver `.env.example` para las variables opcionales.

**Asistente en local.** Con [Ollama](https://ollama.com) instalado y abierto:

```bash
ollama pull embeddinggemma        # embeddings de las preguntas
ollama pull qwen3.5               # modelo que redacta las respuestas
cd app && npm run dev             # http://localhost:3000/asistente
npm run evaluar-asistente         # vuelve a medir la calidad (unos minutos)
```

Sin Ollama la app funciona igual y el asistente explica que no puede responder,
enseñando las fuentes que encontró.

### Despliegue en Vercel

En Vercel, «Add New Project», importar el repositorio y fijar **Root Directory =
`app`**. La previsión no necesita variables de entorno: lee la rama `prevision` del
repositorio público (`PREVISION_URL` permite cambiar el origen). `vercel.json` evita
un despliegue nuevo cada vez que el workflow diario escribe en esa rama. El asistente
sí necesita variables, porque Vercel no llega al Ollama de un equipo local:
`OLLAMA_HOST=https://ollama.com`, `OLLAMA_API_KEY` con una clave de
[ollama.com/settings/keys](https://ollama.com/settings/keys) y `OLLAMA_MODELO` con un
modelo de la nube (por ejemplo `gpt-oss:120b`).

### Workflows

Los dos workflows programados escriben en el repositorio: en GitHub, _Settings →
Actions → General → Workflow permissions_, marcar «Read and write permissions» y
«Allow GitHub Actions to create and approve pull requests». La rama `prevision` se
crea sola en la primera ejecución (o con «Run workflow» en la pestaña Actions).

### Comprobaciones

| Dónde | Comando | Qué cubre |
| --- | --- | --- |
| Raíz | `ruff check . && ruff format --check .` | Estilo y errores en `src/`, `tests/` y notebooks |
| Raíz | `pytest --cov` | 102 tests de ingesta, preparación, modelo, estrategias, exportación, EDA, previsión, asistente y panel (cobertura del 99 %) |
| `app/` | `npm run lint && npm run format:check && npm run typecheck` | ESLint, Prettier y tipos |
| `app/` | `npm test` | Inferencia en TypeScript frente a 40 casos calculados en Python, escenarios, mejor franja, y recuperación y validación del asistente |
| `app/` | `npm run evaluar-asistente` | Calidad del asistente con Ollama (recuperación y respuestas) |
| `app/` | `npm run build && npm run humo` | Arranca el build de producción y prueba páginas y API |

## 8. Estructura del repositorio

```
power-price-radar/
├── .github/workflows/
│   ├── ci.yml                    lint, tests, build, humo y gitleaks
│   ├── prevision-diaria.yml      previsión de cada mañana en la rama prevision
│   └── actualizar-datos.yml      reentrenamiento mensual con Pull Request
├── data/
│   ├── raw/                      caché de la ingesta (no se versiona)
│   └── processed/                horas, días, dataset, predicciones y estrategias
├── notebooks/                    01_preproceso · 02_eda · 03_modelo
├── src/radar/
│   ├── config.py                 rutas, zona horaria y puntos meteorológicos
│   ├── ingesta/                  OMIE, REE, MIBGAS, Open-Meteo y cliente HTTP
│   ├── preparacion.py            hora local, tablas horaria y diaria, variables
│   ├── eda.py                    cifras del EDA que también enseña la app
│   ├── modelo.py                 partición, candidatos, evaluación mes a mes y conformal
│   ├── estrategias.py            backtest del consumo flexible y la batería
│   ├── exportar.py               modelo y tablas para la app
│   ├── prevision.py              previsión diaria y seguimiento
│   ├── rag.py                    índice del asistente (fragmentos y embeddings)
│   ├── powerbi.py                tablas en estrella y proyecto de Power BI
│   └── informe.py                resumen de métricas
├── tests/                        pytest
├── powerbi/
│   ├── datos/                    CSV del modelo en estrella
│   ├── PowerPriceRadar.pbip             se abre con Power BI Desktop
│   ├── PowerPriceRadar.SemanticModel/   tablas, relaciones y medidas DAX (TMDL)
│   └── PowerPriceRadar.Report/          páginas y visuales (PBIR)
├── app/
│   ├── data/                     modelo, previsión de respaldo, mercado e índice
│   ├── src/app/                  páginas y rutas de la API
│   ├── src/components/           gráficos, planificador, simulador y chat
│   ├── src/lib/                  inferencia, escenarios, validación y lectura de datos
│   ├── tests/                    casos dorados, preguntas de referencia y tests de Node
│   └── scripts/                  prueba de humo y evaluación del asistente
├── docs/
│   ├── capturas/
│   └── evaluacion_asistente.md   resultado de la última evaluación del asistente
├── requirements.txt              versiones exactas; instala también el paquete radar
├── pyproject.toml                ruff, pytest y cobertura
└── LICENSE
```

## 9. Decisiones técnicas y aprendizajes

- **El rival es el precio de hoy, no la media.** Cualquier modelo gana a la media; el
  listón real es «mañana será igual que hoy», que es lo que hace quien mira OMIE. Todas
  las métricas se presentan frente a esa referencia.
- **Previsiones archivadas, no el tiempo que hizo.** Entrenar con observaciones habría
  dado un test mejor y un producto peor: por la mañana nadie sabe qué viento hará
  mañana, solo qué viento se prevé.
- **Un test bueno en un año malo.** El primer modelo, entrenado hasta 2025 y congelado,
  perdía contra la persistencia en 2026. La causa era la subida del gas, no un fallo del
  código. Predecir la variación sobre hoy y evaluar mes a mes, como funciona de verdad en
  producción, bajó el error de 28 a 17,5 €/MWh.
- **Medir la cobertura y decir que no llega.** El margen del 90 % cubrió el 82 % en 2026.
  En lugar de esconderlo, la previsión diaria lo recalibra con el último semestre y la
  app lo explica.
- **Comprobar la hora de cada fuente.** Un gráfico con radiación solar a las 22 h destapó
  que Open-Meteo marca la radiación al final de la hora. Alinearla bajó el error y subió
  la captura del ahorro del 92 % al 95 %.
- **Los límites de la fuente definen la ingesta.** El archivo de Open-Meteo corta las
  peticiones de un año entero y rechaza las simultáneas. Pedir por trimestres, de una en
  una y esperando lo que indica cada 429 hizo que la descarga terminara sin errores.
- **Inferencia en TypeScript con casos dorados.** Exportar los árboles a JSON evita un
  servicio de Python en producción. Los casos que calcula Python y la app tiene que
  reproducir (diferencia menor de 0,01 €/MWh) cubren el riesgo de que las dos
  implementaciones diverjan.
- **El valor en euros, no solo en MAE.** Un 25 % menos de error se entiende mejor como
  2.900 € al año por MW de consumo flexible.

## 10. Qué mejoraría con más tiempo

- **Previsión de demanda y de eólica de REE** como variables, que REE publica para el
  día siguiente.
- **Cuartos de hora:** predecir los 96 periodos ahora que el mercado casa así.
- **Modelos por cuantiles** para que el margen se adapte solo a la volatilidad del día,
  en lugar de recalibrarlo por ventanas.
- **Interconexión con Francia y precio del CO₂,** que explican parte de los días en que
  España y Portugal se separan o el precio salta sin cambio en el tiempo.

## Convención de commits

Los commits siguen [Conventional Commits](https://www.conventionalcommits.org/es/):
`tipo(ámbito): descripción`, con los tipos `feat`, `fix`, `refactor`, `test`, `docs`,
`style`, `ci`, `data` y `chore`, y ámbitos como `ingesta`, `preparacion`, `modelo`,
`app` o `notebooks`.

## English summary

Power Price Radar forecasts tomorrow's hourly day-ahead electricity price in Spain
(OMIE) at 9 a.m., before the noon auction, using only what is known at that time:
today's prices, yesterday's demand and generation mix, the gas price and archived
weather forecasts of wind, solar radiation and temperature. It is built on 34,692 hours
from January 2023 to December 2026. A gradient boosting model that learns the change
from today's price, retrained every month, cuts the error of the "same as today"
baseline by 25 % in 2026 (17.5 vs 23.2 €/MWh MAE), a year in which gas prices almost
doubled. Each hour gets a conformal 90 % interval. In a backtest, a flexible 4-hour
load that follows the forecast captures 95 % of the possible savings, against 86 % when
following today's prices. The project includes a Next.js web app with a live daily
forecast and what-if simulator, a RAG assistant that cites its sources, a Power BI
report and automated daily and monthly pipelines on GitHub Actions, with tests and CI
for both Python and the app.

## Licencia

Código bajo licencia [MIT](LICENSE). Los datos proceden de OMIE, Red Eléctrica (REE),
MIBGAS y Open-Meteo (CC BY 4.0), y están sujetos a sus condiciones de uso.
