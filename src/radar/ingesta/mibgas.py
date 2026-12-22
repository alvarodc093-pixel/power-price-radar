"""Precio del gas en el mercado ibérico (MIBGAS), un Excel por año.

Se usa el producto diario GDAES_D+1: gas con entrega mañana en el punto
virtual de balance español (PVB), negociado cada día del año. Su precio de
referencia es la media ponderada de la sesión. Los ciclos combinados marcan
el precio de la electricidad muchas horas, así que el gas es la variable de
coste más directa del mercado.

El fichero del año en curso se vuelve a bajar en cada ingesta (se amplía cada
día); los de años cerrados se reutilizan de la caché.
"""

from __future__ import annotations

import io
import logging
from datetime import date
from pathlib import Path

import pandas as pd

from radar.ingesta.http import ClienteHttp

logger = logging.getLogger(__name__)

URL = "https://www.mibgas.es/es/file-access/MIBGAS_Data_{anio}.xlsx"
HOJA = "Trading Data PVB&VTP"
PRODUCTO = "GDAES_D+1"


def parsear(contenido: bytes) -> pd.DataFrame:
    """Precio de referencia del gas por día de negociación (€/MWh)."""
    hoja = pd.read_excel(io.BytesIO(contenido), sheet_name=HOJA)
    hoja.columns = [str(c).split("\n")[0].strip() for c in hoja.columns]
    diario = hoja[(hoja["Product"] == PRODUCTO) & (hoja["Area"] == "ES")].copy()
    # Algún día la sesión no tiene referencia y solo hay precio de subasta.
    precio = diario["Reference Price"].fillna(diario["Auction Price"])
    return (
        pd.DataFrame(
            {
                "fecha": pd.to_datetime(diario["Trading day"]).dt.date.astype(str),
                "precio_gas": precio.astype(float).round(2),
            }
        )
        .dropna()
        .drop_duplicates("fecha")
        .sort_values("fecha", ignore_index=True)
    )


def descargar_anio(cliente: ClienteHttp, anio: int, cache: Path, hoy: date) -> bytes:
    ruta = cache / f"MIBGAS_Data_{anio}.xlsx"
    if ruta.exists() and anio < hoy.year:
        return ruta.read_bytes()
    resp = cliente.get(URL.format(anio=anio), params={"path": f"AGNO_{anio}/XLS"})
    cache.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(resp.content)
    return resp.content


def gas(cliente: ClienteHttp, desde: date, hasta: date, cache: Path) -> pd.DataFrame:
    partes = []
    for anio in range(desde.year, hasta.year + 1):
        partes.append(parsear(descargar_anio(cliente, anio, cache, hasta)))
        logger.info("MIBGAS %d: %d sesiones", anio, len(partes[-1]))
    todo = pd.concat(partes, ignore_index=True).drop_duplicates("fecha")
    rango = (todo["fecha"] >= desde.isoformat()) & (todo["fecha"] <= hasta.isoformat())
    return todo[rango].reset_index(drop=True)
