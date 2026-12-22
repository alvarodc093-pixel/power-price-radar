"""Previsiones meteorológicas por hora (Open-Meteo), sin clave.

Para entrenar se usa el archivo de previsiones (`historical-forecast-api`), no
el de observaciones: guarda lo que los modelos meteorológicos pronosticaban
cada hora. Con el tiempo observado el modelo de precios aprendería con un
viento o un sol que nadie conocía la mañana anterior, y en producción se
equivocaría más de lo que dice su evaluación.

Para la previsión del día siguiente se usa la API de pronóstico, con las
mismas variables. Todas las horas se piden en UTC.
"""

from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd

from radar.config import PUNTOS, VARIABLES_METEO, Punto
from radar.ingesta.http import ClienteHttp

logger = logging.getLogger(__name__)

URL_HISTORICO = "https://historical-forecast-api.open-meteo.com/v1/forecast"
URL_PRONOSTICO = "https://api.open-meteo.com/v1/forecast"


def _parametros(punto: Punto) -> dict[str, Any]:
    return {
        "latitude": punto.latitud,
        "longitude": punto.longitud,
        "hourly": ",".join(VARIABLES_METEO),
        "timezone": "GMT",
        "wind_speed_unit": "kmh",
    }


def parsear(cuerpo: dict[str, Any], punto: Punto) -> pd.DataFrame:
    horario = cuerpo["hourly"]
    df = pd.DataFrame({v: horario[v] for v in VARIABLES_METEO})
    df.insert(0, "hora_utc", pd.to_datetime(horario["time"]).tz_localize("UTC"))
    df.insert(1, "punto", punto.nombre)
    df.insert(2, "grupo", punto.grupo)
    return df


def historico_punto(
    cliente: ClienteHttp, punto: Punto, anio: int, desde: date, hasta: date, cache: Path
) -> pd.DataFrame:
    inicio = max(desde, date(anio, 1, 1))
    fin = min(hasta, date(anio, 12, 31))
    ruta = cache / f"{punto.nombre.replace(' ', '_')}_{anio}.json"
    if ruta.exists() and anio < hasta.year:
        cuerpo = json.loads(ruta.read_text(encoding="utf-8"))
    else:
        params = _parametros(punto) | {"start_date": str(inicio), "end_date": str(fin)}
        cuerpo = cliente.get(URL_HISTORICO, params=params).json()
        cache.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(cuerpo), encoding="utf-8")
    return parsear(cuerpo, punto)


def historico(
    cliente: ClienteHttp, desde: date, hasta: date, cache: Path
) -> pd.DataFrame:
    """Previsiones archivadas de todos los puntos, por año y punto."""
    partes = []
    for anio in range(desde.year, hasta.year + 1):
        for punto in PUNTOS:
            partes.append(historico_punto(cliente, punto, anio, desde, hasta, cache))
        logger.info("Open-Meteo %d: %d puntos", anio, len(PUNTOS))
    todo = pd.concat(partes, ignore_index=True).drop_duplicates(["hora_utc", "punto"])
    fechas = todo["hora_utc"].dt.date
    return todo[(fechas >= desde) & (fechas <= hasta)].reset_index(drop=True)


def pronostico(
    cliente: ClienteHttp, dias: int = 3, dias_atras: int = 1
) -> pd.DataFrame:
    """Pronóstico actual de todos los puntos: hoy, los próximos días y los pasados.

    Los días pasados son lo que el modelo meteorológico dio para ellos, la
    misma clase de dato que el archivo de previsiones del entrenamiento.
    """
    partes = []
    for punto in PUNTOS:
        params = _parametros(punto) | {"forecast_days": dias, "past_days": dias_atras}
        partes.append(parsear(cliente.get(URL_PRONOSTICO, params=params).json(), punto))
    return pd.concat(partes, ignore_index=True)
