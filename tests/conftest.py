"""Datos crudos sintéticos con la misma forma que los de radar.ingesta."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from radar.config import PUNTOS


def raw_sintetico(dias: int = 120, inicio: str = "2025-01-01", semilla: int = 0):
    """Precio que baja con el viento y el sol y sube con el gas, hora a hora."""
    rng = np.random.default_rng(semilla)
    horas_utc = pd.date_range(inicio, periods=dias * 24, freq="h", tz="UTC")
    n = len(horas_utc)
    hora = horas_utc.hour.to_numpy()
    viento = rng.uniform(5, 40, n)
    sol = np.clip(np.sin((hora - 6) / 12 * np.pi), 0, None) * 800
    gas_dia = 30 + np.cumsum(rng.normal(0, 0.5, dias))
    gas_h = np.repeat(gas_dia, 24)
    precio = 2.2 * gas_h - 1.2 * viento - 0.06 * sol + rng.normal(0, 3, n)

    precios = pd.DataFrame(
        {
            "hora_utc": horas_utc,
            "precio_es": precio.round(2),
            "precio_pt": precio.round(2),
        }
    )
    demanda = pd.DataFrame(
        {
            "hora_utc": horas_utc,
            "demanda": 25000 + 5000 * np.sin(hora / 24 * 2 * np.pi),
            "demanda_prevista": 25000.0,
        }
    )
    filas_meteo = []
    for punto in PUNTOS:
        filas_meteo.append(
            pd.DataFrame(
                {
                    "hora_utc": horas_utc,
                    "punto": punto.nombre,
                    "grupo": punto.grupo,
                    "temperature_2m": 15.0,
                    "wind_speed_100m": viento,
                    "shortwave_radiation": sol,
                }
            )
        )
    fechas = pd.date_range(inicio, periods=dias, freq="D").strftime("%Y-%m-%d")
    generacion = pd.DataFrame(
        {
            "fecha": fechas,
            "hidraulica": 50000.0,
            "nuclear": 150000.0,
            "ciclo_combinado": 80000.0,
            "eolica": 160000.0 + (40 - gas_dia) * 3000,
            "solar_fv": 90000.0,
            "solar_termica": 3000.0,
            "cogeneracion": 20000.0,
            "carbon": 1000.0,
            "total": 600000.0,
            "otras": 46000.0,
        }
    )
    gas = pd.DataFrame({"fecha": fechas, "precio_gas": gas_dia.round(2)})
    return {
        "precios": precios,
        "demanda": demanda,
        "generacion": generacion,
        "gas": gas,
        "meteo": pd.concat(filas_meteo, ignore_index=True),
    }


@pytest.fixture
def raw() -> dict[str, pd.DataFrame]:
    return raw_sintetico()
