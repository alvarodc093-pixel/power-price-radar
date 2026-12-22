"""Rutas, periodo de estudio y puntos meteorológicos del proyecto."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[2]
load_dotenv(RAIZ / ".env")

DIR_RAW = RAIZ / "data" / "raw"
DIR_PROCESADO = RAIZ / "data" / "processed"
DIR_APP_DATOS = RAIZ / "app" / "data"
DIR_POWERBI = RAIZ / "powerbi"

# El mercado diario se casa en hora local peninsular: todo el proyecto trabaja
# con días naturales de Madrid aunque guarde las marcas de tiempo en UTC.
ZONA = "Europe/Madrid"

# Desde 2023 OMIE publica un fichero por día; antes solo hay ZIP anuales. Cuatro
# años bastan para ver el cambio de régimen (fin de la excepción ibérica,
# primeras horas a precio cero y negativo, mercado cuartohorario).
DESDE = date(2023, 1, 1)

CONTACTO = os.getenv("CONTACTO_USER_AGENT", "").strip()
USER_AGENT = "power-price-radar/0.1 (proyecto de análisis de datos)" + (
    f"; {CONTACTO}" if CONTACTO else ""
)


@dataclass(frozen=True)
class Punto:
    nombre: str
    latitud: float
    longitud: float
    grupo: str  # eolico, solar o demanda


# Zonas con más potencia instalada de cada tecnología (REE, potencia instalada
# por comunidad) y las grandes ciudades para la temperatura, que mueve la
# demanda por calefacción y aire acondicionado.
PUNTOS = [
    Punto("Lugo", 43.01, -7.56, "eolico"),
    Punto("Burgos", 42.34, -3.70, "eolico"),
    Punto("Zaragoza", 41.65, -0.88, "eolico"),
    Punto("Albacete", 38.99, -1.86, "eolico"),
    Punto("Tarifa", 36.01, -5.60, "eolico"),
    Punto("Badajoz", 38.88, -6.97, "solar"),
    Punto("Ciudad Real", 38.99, -3.93, "solar"),
    Punto("Sevilla", 37.39, -5.98, "solar"),
    Punto("Murcia", 37.99, -1.13, "solar"),
    Punto("Toledo", 39.86, -4.03, "solar"),
    Punto("Madrid", 40.42, -3.70, "demanda"),
    Punto("Barcelona", 41.39, 2.17, "demanda"),
    Punto("Valencia", 39.47, -0.38, "demanda"),
    Punto("Bilbao", 43.26, -2.93, "demanda"),
    Punto("Málaga", 36.72, -4.42, "demanda"),
]

VARIABLES_METEO = ["temperature_2m", "wind_speed_100m", "shortwave_radiation"]
