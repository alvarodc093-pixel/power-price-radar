"""Precio marginal del mercado diario (OMIE), un fichero por día.

Cada fichero `marginalpdbc_AAAAMMDD.1` trae una línea por periodo:

    AAAA;MM;DD;periodo;precio Portugal;precio España;

El periodo se cuenta desde la medianoche de Madrid. Hasta el 30-9-2025 había
un periodo por hora (23 o 25 los días de cambio de hora); desde el 1-10-2025
el mercado casa cuartos de hora y hay 96 (92 o 100). La duración de cada
periodo se deduce del número de líneas y de las horas que tiene el día.

Cuando OMIE corrige un día lo vuelve a publicar como `.2` (o `.3`) y la
versión anterior deja de existir (404): se prueban en orden. Si el día aún no
se ha casado, responde 200 con su página HTML en lugar del fichero: se detecta
por la cabecera y no se guarda en la caché.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from radar.config import ZONA
from radar.ingesta.http import ClienteHttp, ErrorFuente

logger = logging.getLogger(__name__)

URL = "https://www.omie.es/es/file-download"
CABECERA = "MARGINALPDBC"
VERSIONES = (1, 2, 3)


def nombre_fichero(dia: date, version: int = 1) -> str:
    return f"marginalpdbc_{dia:%Y%m%d}.{version}"


def horas_del_dia(dia: date) -> int:
    """23, 24 o 25 según el cambio de hora en Madrid."""
    inicio = pd.Timestamp(dia).tz_localize(ZONA)
    fin = pd.Timestamp(dia + timedelta(days=1)).tz_localize(ZONA)
    return int((fin - inicio) / pd.Timedelta(hours=1))


def parsear(texto: str, dia: date) -> pd.DataFrame:
    """Periodos del día con su inicio en UTC y el precio de cada país (€/MWh)."""
    filas = []
    for linea in texto.splitlines():
        partes = linea.strip().rstrip(";").split(";")
        if len(partes) < 6 or not partes[0].isdigit():
            continue  # cabecera «MARGINALPDBC;» y cierre «*»
        filas.append((int(partes[3]), float(partes[4]), float(partes[5])))
    if not filas:
        raise ValueError(f"OMIE {dia}: el fichero no tiene periodos")

    periodos = pd.DataFrame(filas, columns=["periodo", "precio_pt", "precio_es"])
    minutos_dia = horas_del_dia(dia) * 60
    if minutos_dia % len(periodos):
        raise ValueError(
            f"OMIE {dia}: {len(periodos)} periodos no reparten {minutos_dia} minutos"
        )
    duracion = minutos_dia // len(periodos)
    medianoche = pd.Timestamp(dia).tz_localize(ZONA).tz_convert("UTC")
    periodos["inicio_utc"] = medianoche + pd.to_timedelta(
        (periodos["periodo"] - 1) * duracion, unit="min"
    )
    periodos["minutos"] = duracion
    return periodos[["inicio_utc", "minutos", "precio_es", "precio_pt"]]


def descargar_dia(cliente: ClienteHttp, dia: date, cache: Path) -> str | None:
    """Texto del fichero del día, de la caché si ya se bajó; None si no existe."""
    guardados = sorted(cache.glob(f"marginalpdbc_{dia:%Y%m%d}.*"))
    if guardados:
        return guardados[-1].read_text(encoding="latin-1")
    for version in VERSIONES:
        nombre = nombre_fichero(dia, version)
        try:
            resp = cliente.get(
                URL, params={"parents[0]": "marginalpdbc", "filename": nombre}
            )
        except ErrorFuente as exc:
            if exc.estado == 404:
                continue  # sustituido por una versión corregida
            raise
        texto = resp.content.decode("latin-1")
        if not texto.lstrip().startswith(CABECERA):
            logger.info("OMIE %s: aún no publicado", dia)
            return None
        cache.mkdir(parents=True, exist_ok=True)
        (cache / nombre).write_text(texto, encoding="latin-1")
        return texto
    raise ErrorFuente(f"OMIE {dia}: ninguna versión del fichero disponible")


def a_horas(periodos: pd.DataFrame) -> pd.DataFrame:
    """Precio medio de cada hora UTC (los cuartos de hora se promedian)."""
    horas = periodos.assign(hora_utc=periodos["inicio_utc"].dt.floor("h"))
    medias = horas.groupby("hora_utc")[["precio_es", "precio_pt"]].mean().round(2)
    return medias.reset_index()


def precios(
    cliente: ClienteHttp, desde: date, hasta: date, cache: Path
) -> pd.DataFrame:
    """Precios horarios de España y Portugal entre dos días, ambos incluidos."""
    partes = []
    dia = desde
    while dia <= hasta:
        texto = descargar_dia(cliente, dia, cache)
        if texto is not None:
            partes.append(parsear(texto, dia))
        dia += timedelta(days=1)
    if not partes:
        return pd.DataFrame(columns=["hora_utc", "precio_es", "precio_pt"])
    return a_horas(pd.concat(partes, ignore_index=True))
