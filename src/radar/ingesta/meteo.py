"""Previsiones meteorológicas por hora (Open-Meteo), sin clave.

Para entrenar se usa el archivo de previsiones (`historical-forecast-api`), no
el de observaciones: guarda lo que los modelos meteorológicos pronosticaban
cada hora. Con el tiempo observado el modelo de precios aprendería con un
viento o un sol que nadie conocía la mañana anterior, y en producción se
equivocaría más de lo que dice su evaluación.

Para la previsión del día siguiente se usa la API de pronóstico, con las
mismas variables. Todas las horas se piden en UTC.

El archivo responde despacio a peticiones de un año entero (a menudo más de
dos minutos), así que cada año se pide por trimestres y se guarda unido en
un fichero. Las peticiones van de una en una: con varias a la vez responde
429 «Too many concurrent requests».
"""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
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


def trimestres(inicio: date, fin: date) -> list[tuple[date, date]]:
    """Tramos de trimestre natural que cubren [inicio, fin]."""
    tramos = []
    actual = inicio
    while actual <= fin:
        mes_fin = (actual.month - 1) // 3 * 3 + 3
        ultimo = (pd.Timestamp(actual.year, mes_fin, 1) + pd.offsets.MonthEnd(0)).date()
        tramos.append((actual, min(ultimo, fin)))
        actual = (pd.Timestamp(ultimo) + pd.Timedelta(days=1)).date()
    return tramos


def historico_punto(
    cliente: ClienteHttp, punto: Punto, anio: int, desde: date, hasta: date, cache: Path
) -> pd.DataFrame:
    inicio = max(desde, date(anio, 1, 1))
    fin = min(hasta, date(anio, 12, 31))
    ruta = cache / f"{punto.nombre.replace(' ', '_')}_{anio}.json"
    if ruta.exists() and anio < hasta.year:
        cuerpo = json.loads(ruta.read_text(encoding="utf-8"))
    else:
        horario: dict[str, list[Any]] = {v: [] for v in ["time", *VARIABLES_METEO]}
        for a, b in trimestres(inicio, fin):
            params = _parametros(punto) | {"start_date": str(a), "end_date": str(b)}
            parte = cliente.get(URL_HISTORICO, params=params).json()["hourly"]
            for variable, valores in horario.items():
                valores.extend(parte[variable])
        cuerpo = {"hourly": horario}
        cache.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(cuerpo), encoding="utf-8")
    return parsear(cuerpo, punto)


def historico(
    cliente: ClienteHttp, desde: date, hasta: date, cache: Path, hilos: int = 1
) -> pd.DataFrame:
    """Previsiones archivadas de todos los puntos, por año y punto."""
    tareas = [(p, a) for a in range(desde.year, hasta.year + 1) for p in PUNTOS]
    with ThreadPoolExecutor(hilos) as grupo:
        partes = list(
            grupo.map(
                lambda t: historico_punto(cliente, t[0], t[1], desde, hasta, cache),
                tareas,
            )
        )
    logger.info("Open-Meteo: %d puntos y años", len(tareas))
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
