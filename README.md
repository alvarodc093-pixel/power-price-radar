# Power Price Radar

Previsión del precio horario de la electricidad en el mercado diario español
(OMIE) para el día siguiente, con lo que se sabe por la mañana: los precios de
hoy, la demanda de ayer, la previsión meteorológica y el precio del gas.

## Estructura

```
src/radar/      pipeline en Python (ingesta, preparación, modelo, exportación)
data/raw/       descargas de las fuentes (no se versionan)
data/processed/ tablas limpias
notebooks/      preprocesamiento, análisis exploratorio y modelo
tests/          tests del pipeline
```

## Puesta en marcha

```bash
python -m venv .venv
.venv\Scripts\activate         # Windows
pip install -r requirements.txt
```
