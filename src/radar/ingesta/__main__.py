"""Descarga todas las fuentes del periodo y deja una tabla por fuente en data/raw.

Uso:
    python -m radar.ingesta                       # desde 2023-01-01 hasta mañana
    python -m radar.ingesta --desde 2026-11-01    # solo un tramo

Los ficheros diarios de OMIE, los Excel de MIBGAS de años cerrados y las
previsiones meteorológicas de años cerrados se guardan en una caché y no se
vuelven a pedir; REE se pide entero porque son pocas peticiones.
"""

from __future__ import annotations

import argparse
import logging
from datetime import date, timedelta

import pandas as pd

from radar import config
from radar.ingesta import meteo, mibgas, omie, ree
from radar.ingesta.http import ClienteHttp

logger = logging.getLogger("radar.ingesta")

SALIDAS = {
    "precios": "precios.csv",
    "demanda": "demanda.csv",
    "generacion": "generacion.csv",
    "gas": "gas.csv",
    "meteo": "meteo.csv",
}


def hoy_madrid() -> date:
    return pd.Timestamp.now(tz=config.ZONA).date()


def guardar(tabla: pd.DataFrame, nombre: str) -> None:
    config.DIR_RAW.mkdir(parents=True, exist_ok=True)
    ruta = config.DIR_RAW / SALIDAS[nombre]
    tabla.to_csv(ruta, index=False)
    logger.info("Escrito %s: %d filas", ruta.name, len(tabla))


def ingerir(desde: date, hasta: date, fuentes: list[str]) -> None:
    cache = config.DIR_RAW / "cache"
    # OMIE sirve ficheros estáticos: una pausa corta basta para no cargar su web.
    lento = ClienteHttp(pausa_s=0.3)
    rapido = ClienteHttp(pausa_s=0.5)
    ayer = hoy_madrid() - timedelta(days=1)
    if "precios" in fuentes:
        guardar(omie.precios(lento, desde, hasta, cache / "omie"), "precios")
    if "demanda" in fuentes:
        guardar(ree.demanda(rapido, desde, min(hasta, ayer)), "demanda")
    if "generacion" in fuentes:
        guardar(ree.generacion(rapido, desde, min(hasta, ayer)), "generacion")
    if "gas" in fuentes:
        guardar(mibgas.gas(rapido, desde, hasta, cache / "mibgas"), "gas")
    if "meteo" in fuentes:
        # El archivo de previsiones pondera cada llamada por días y variables
        # (un trimestre cuenta como unas 6) y admite 600 por minuto: con una
        # llamada cada 1,5 s se queda en unas 260.
        cliente_meteo = ClienteHttp(pausa_s=1.5, timeout_s=180)
        guardar(meteo.historico(cliente_meteo, desde, hasta, cache / "meteo"), "meteo")


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--desde", type=date.fromisoformat, default=config.DESDE)
    parser.add_argument(
        "--hasta",
        type=date.fromisoformat,
        default=hoy_madrid() + timedelta(days=1),
        help="último día (incluido); por defecto mañana, si OMIE ya lo ha casado",
    )
    parser.add_argument(
        "--fuentes", nargs="+", choices=list(SALIDAS), default=list(SALIDAS)
    )
    args = parser.parse_args(argv)
    ingerir(args.desde, args.hasta, args.fuentes)


if __name__ == "__main__":
    main()
