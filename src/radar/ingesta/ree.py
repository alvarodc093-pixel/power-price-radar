"""Demanda y generación del sistema eléctrico (API REData de Red Eléctrica).

- Demanda peninsular en tiempo real: un valor cada 5 minutos (MW) con la
  demanda real, la prevista y la programada. Se pide por meses y se resume en
  la media de cada hora, que es la energía de esa hora en MWh.
- Estructura de la generación nacional: MWh por tecnología y día. REData no la
  da por horas (responde 400 a `time_trunc=hour`), así que entra al modelo
  como contexto del día anterior: cuánta nuclear, hidráulica o eólica hubo.

Las fechas llegan con su desfase horario (+01:00 o +02:00) y se pasan a UTC.
"""

from __future__ import annotations

import logging
import unicodedata
from datetime import date, timedelta
from typing import Any

import pandas as pd

from radar.ingesta.http import ClienteHttp, ErrorFuente

logger = logging.getLogger(__name__)

URL_BASE = "https://apidatos.ree.es/es/datos"
URL_DEMANDA = f"{URL_BASE}/demanda/demanda-tiempo-real"
URL_GENERACION = f"{URL_BASE}/generacion/estructura-generacion"

# Tecnologías que se guardan por separado; el resto se suma en «otras».
TECNOLOGIAS = {
    "hidraulica": "hidraulica",
    "nuclear": "nuclear",
    "ciclo combinado": "ciclo_combinado",
    "eolica": "eolica",
    "solar fotovoltaica": "solar_fv",
    "solar termica": "solar_termica",
    "cogeneracion": "cogeneracion",
    "carbon": "carbon",
    "generacion total": "total",
}


def _normalizar(titulo: str) -> str:
    sin_tildes = unicodedata.normalize("NFD", titulo)
    return "".join(c for c in sin_tildes if not unicodedata.combining(c)).lower()


def _parametros(desde: date, hasta: date, trunc: str) -> dict[str, str]:
    return {
        "start_date": f"{desde:%Y-%m-%d}T00:00",
        "end_date": f"{hasta:%Y-%m-%d}T23:59",
        "time_trunc": trunc,
    }


def _series(cuerpo: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    if "included" not in cuerpo:
        detalle = cuerpo.get("errors", [{}])[0].get("description", str(cuerpo)[:200])
        raise ErrorFuente(f"REE sin datos: {detalle}")
    return {
        i["attributes"]["title"]: i["attributes"]["values"] for i in cuerpo["included"]
    }


def parsear_demanda(cuerpo: dict[str, Any]) -> pd.DataFrame:
    """Demanda real y prevista, media de cada hora UTC (MWh)."""
    series = _series(cuerpo)
    columnas = {"Real": "demanda", "Prevista": "demanda_prevista"}
    partes = []
    for titulo, columna in columnas.items():
        valores = series.get(titulo, [])
        if not valores:
            continue
        df = pd.DataFrame(valores)
        partes.append(
            pd.Series(
                df["value"].to_numpy(dtype=float),
                index=pd.to_datetime(df["datetime"], utc=True),
                name=columna,
            )
        )
    if not partes:
        return pd.DataFrame(columns=["hora_utc", *columnas.values()])
    cinco = pd.concat(partes, axis=1)
    horas = cinco.groupby(cinco.index.floor("h")).mean().round(0)
    horas.index.name = "hora_utc"
    return horas.reset_index()


def parsear_generacion(cuerpo: dict[str, Any]) -> pd.DataFrame:
    """MWh de cada tecnología por día (fecha local de Madrid)."""
    filas: dict[str, dict[str, float]] = {}
    for titulo, valores in _series(cuerpo).items():
        columna = TECNOLOGIAS.get(_normalizar(titulo), "otras")
        for v in valores:
            dia = v["datetime"][:10]  # la fecha local va delante del desfase
            fila = filas.setdefault(dia, {})
            fila[columna] = fila.get(columna, 0.0) + float(v["value"])
    df = pd.DataFrame.from_dict(filas, orient="index").sort_index()
    df.index.name = "fecha"
    columnas = [*dict.fromkeys(TECNOLOGIAS.values()), "otras"]
    return df.reindex(columns=columnas).round(1).reset_index()


def meses(desde: date, hasta: date) -> list[tuple[date, date]]:
    """Tramos de mes natural que cubren [desde, hasta]."""
    tramos = []
    inicio = desde
    while inicio <= hasta:
        siguiente = (inicio.replace(day=1) + timedelta(days=32)).replace(day=1)
        tramos.append((inicio, min(siguiente - timedelta(days=1), hasta)))
        inicio = siguiente
    return tramos


def demanda(cliente: ClienteHttp, desde: date, hasta: date) -> pd.DataFrame:
    partes = []
    for inicio, fin in meses(desde, hasta):
        resp = cliente.get(URL_DEMANDA, params=_parametros(inicio, fin, "hour"))
        partes.append(parsear_demanda(resp.json()))
        logger.info("REE demanda %s: %d horas", f"{inicio:%Y-%m}", len(partes[-1]))
    return pd.concat(partes, ignore_index=True).drop_duplicates("hora_utc")


def generacion(cliente: ClienteHttp, desde: date, hasta: date) -> pd.DataFrame:
    """Por años naturales: la API admite un año de datos diarios por petición."""
    partes = []
    for anio in range(desde.year, hasta.year + 1):
        inicio = max(desde, date(anio, 1, 1))
        fin = min(hasta, date(anio, 12, 31))
        resp = cliente.get(URL_GENERACION, params=_parametros(inicio, fin, "day"))
        partes.append(parsear_generacion(resp.json()))
        logger.info("REE generación %d: %d días", anio, len(partes[-1]))
    return pd.concat(partes, ignore_index=True).drop_duplicates("fecha")
