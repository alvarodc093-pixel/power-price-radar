"""Cuánto vale la previsión: dos usos simulados sobre el año de test.

1. **Consumo flexible.** Una fábrica, una depuradora o una flota eléctrica
   necesita un bloque de K horas seguidas de consumo al día y puede elegir
   cuándo. Con la previsión de mañana elige el bloque más barato; se paga al
   precio real.
2. **Batería.** Una batería de 1 MW / K MWh hace un ciclo al día: carga en
   el bloque de K horas más barato y descarga en el más caro posterior, con
   un rendimiento de ida y vuelta del 88 %.

Cada uso se compara con cuatro señales para decidir:
    - «horario fijo» (consumo) o «no operar» (batería): sin información;
    - «precios de hoy»: decidir mañana con la curva de hoy, sin modelo;
    - «radar»: la previsión del modelo;
    - «previsión perfecta»: el precio real, el máximo alcanzable.

La parte del ahorro posible que se captura, (fijo − radar) / (fijo −
perfecta), resume el valor del modelo en una cifra que no depende del
nivel de precios del año.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

HORAS_BLOQUE = 4
INICIO_FIJO = 9  # turno de mañana: de 9:00 a 13:00
RENDIMIENTO = 0.88


def mejor_bloque(senal: np.ndarray, k: int = HORAS_BLOQUE) -> int:
    """Hora de inicio del bloque de k horas seguidas con la señal más baja."""
    sumas = np.convolve(senal, np.ones(k), mode="valid")
    return int(np.argmin(sumas))


def mejor_ciclo(
    senal: np.ndarray, k: int = HORAS_BLOQUE, rendimiento: float = RENDIMIENTO
) -> tuple[int, int, float]:
    """(inicio de carga, inicio de descarga, margen) con la descarga después."""
    sumas = np.convolve(senal, np.ones(k), mode="valid")
    mejor = (0, k, -np.inf)
    for carga in range(len(sumas)):
        for descarga in range(carga + k, len(sumas)):
            margen = sumas[descarga] * rendimiento - sumas[carga]
            if margen > mejor[2]:
                mejor = (carga, descarga, float(margen))
    return mejor


def dias_completos(pred: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Días con las 24 horas (los de cambio de hora de marzo se quedan fuera)."""
    return {
        fecha: dia.sort_values("hora")
        for fecha, dia in pred.groupby("fecha")
        if len(dia) == 24 and dia["hora"].tolist() == list(range(24))
    }


def simular(
    pred: pd.DataFrame, columna_hoy: str = "precio_1d", k: int = HORAS_BLOQUE
) -> pd.DataFrame:
    """Coste del bloque y margen de la batería por día, con cada señal.

    `pred` necesita fecha, hora, precio (real), prediccion (radar) y la
    columna con el precio de hoy a la misma hora.
    """
    filas = []
    for fecha, dia in dias_completos(pred).items():
        real = dia["precio"].to_numpy(float)
        senales = {
            "radar": dia["prediccion"].to_numpy(float),
            "hoy": dia[columna_hoy].to_numpy(float),
            "perfecta": real,
        }
        fila: dict[str, Any] = {
            "fecha": fecha,
            "consumo_fijo": real[INICIO_FIJO : INICIO_FIJO + k].sum() / k,
        }
        for nombre, senal in senales.items():
            inicio = mejor_bloque(senal, k)
            fila[f"consumo_{nombre}"] = real[inicio : inicio + k].sum() / k
            fila[f"hora_{nombre}"] = inicio
            carga, descarga, margen_previsto = mejor_ciclo(senal, k)
            # Si la señal no promete margen, la batería no opera ese día.
            fila[f"bateria_{nombre}"] = (
                real[descarga : descarga + k].sum() * RENDIMIENTO
                - real[carga : carga + k].sum()
                if margen_previsto > 0
                else 0.0
            )
        filas.append(fila)
    return pd.DataFrame(filas).round(2)


def resumen(dias: pd.DataFrame, k: int = HORAS_BLOQUE) -> dict[str, Any]:
    """Cifras anuales para 1 MW: € por MWh consumido y € de margen de la batería."""
    consumo = {
        s: float(dias[f"consumo_{s}"].mean())
        for s in ("fijo", "hoy", "radar", "perfecta")
    }
    posible = consumo["fijo"] - consumo["perfecta"]
    bateria = {
        s: float(dias[f"bateria_{s}"].sum()) for s in ("hoy", "radar", "perfecta")
    }
    mwh_anuales = k * 365
    return {
        "dias": len(dias),
        "horas_bloque": k,
        "consumo_eur_mwh": {s: round(v, 2) for s, v in consumo.items()},
        "ahorro_anual_eur_por_mw": {
            s: round((consumo["fijo"] - consumo[s]) * mwh_anuales)
            for s in ("hoy", "radar", "perfecta")
        },
        "captura_consumo": {
            s: round((consumo["fijo"] - consumo[s]) / posible, 4) if posible else None
            for s in ("hoy", "radar")
        },
        "bateria_margen_eur": {s: round(v) for s, v in bateria.items()},
        "captura_bateria": {
            s: round(bateria[s] / bateria["perfecta"], 4)
            if bateria["perfecta"]
            else None
            for s in ("hoy", "radar")
        },
        "acierto_hora_bloque": round(
            float((dias["hora_radar"] == dias["hora_perfecta"]).mean()), 4
        ),
        "acierto_hora_bloque_hoy": round(
            float((dias["hora_hoy"] == dias["hora_perfecta"]).mean()), 4
        ),
    }
