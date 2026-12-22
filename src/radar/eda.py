"""Cifras del análisis exploratorio, compartidas por el notebook y la app.

Cuatro preguntas sobre el mercado diario español desde 2023:
    1. ¿Cuánto ha cambiado el nivel de precios y cuántas horas salen a cero?
    2. ¿Cómo es el día tipo y cómo lo ha deformado la solar («curva de pato»)?
    3. ¿Cuánto pesa el gas frente a las renovables en el precio diario?
    4. ¿Cuánto se separan la hora más cara y la más barata (lo que gana una
       batería)?
"""

from __future__ import annotations

from typing import Any

import pandas as pd
from scipy.stats import spearmanr

ESTACIONES = {
    12: "Invierno",
    1: "Invierno",
    2: "Invierno",
    3: "Primavera",
    4: "Primavera",
    5: "Primavera",
    6: "Verano",
    7: "Verano",
    8: "Verano",
    9: "Otoño",
    10: "Otoño",
    11: "Otoño",
}


def por_anio(horas: pd.DataFrame, dias: pd.DataFrame) -> pd.DataFrame:
    h = horas.dropna(subset=["precio_es"]).assign(anio=lambda d: d["fecha"].str[:4])
    d = dias.assign(
        anio=dias["fecha"].str[:4], spread=dias["precio_max"] - dias["precio_min"]
    )
    tabla = pd.DataFrame(
        {
            "precio_medio": h.groupby("anio")["precio_es"].mean(),
            "horas": h.groupby("anio").size(),
            "horas_cero": h.groupby("anio")["precio_es"].apply(
                lambda p: int((p <= 0).sum())
            ),
            "horas_negativas": h.groupby("anio")["precio_es"].apply(
                lambda p: int((p < 0).sum())
            ),
            "gas_medio": d.groupby("anio")["precio_gas"].mean(),
            "renovable_pct": d.groupby("anio")["renovable_pct"].mean(),
            "spread_medio": d.groupby("anio")["spread"].mean(),
        }
    )
    tabla["pct_horas_cero"] = tabla["horas_cero"] / tabla["horas"] * 100
    return tabla.round(2).reset_index()


def mensual(dias: pd.DataFrame) -> pd.DataFrame:
    d = dias.assign(mes=dias["fecha"].str[:7])
    return (
        d.groupby("mes")
        .agg(
            precio_medio=("precio_medio", "mean"),
            gas_medio=("precio_gas", "mean"),
            horas_cero=("horas_cero", "sum"),
            renovable_pct=("renovable_pct", "mean"),
            solar_gwh=("solar_fv_gwh", "mean"),
            eolica_gwh=("eolica_gwh", "mean"),
        )
        .round(2)
        .reset_index()
    )


def perfil_horario(horas: pd.DataFrame) -> pd.DataFrame:
    """Precio medio por hora, año y estación: la forma del día tipo."""
    h = horas.dropna(subset=["precio_es"]).assign(
        anio=lambda d: d["fecha"].str[:4],
        estacion=lambda d: pd.to_datetime(d["fecha"]).dt.month.map(ESTACIONES),
    )
    return (
        h.groupby(["anio", "estacion", "hora"])["precio_es"]
        .mean()
        .round(2)
        .rename("precio_medio")
        .reset_index()
    )


def relaciones(dias: pd.DataFrame) -> dict[str, Any]:
    """Correlación de Spearman del precio diario con gas y renovables, por año."""
    salida: dict[str, Any] = {}
    for anio, d in dias.dropna(subset=["precio_medio"]).groupby(dias["fecha"].str[:4]):
        validos = d.dropna(subset=["precio_gas", "renovable_pct"])
        if len(validos) < 30:
            continue
        salida[anio] = {
            "gas": round(
                float(spearmanr(validos["precio_gas"], validos["precio_medio"])[0]), 3
            ),
            "renovable": round(
                float(spearmanr(validos["renovable_pct"], validos["precio_medio"])[0]),
                3,
            ),
            "dias": len(validos),
        }
    return salida


def precio_por_renovable(dias: pd.DataFrame, tramos: int = 8) -> pd.DataFrame:
    """Precio medio del día según la cuota renovable, en tramos de igual tamaño."""
    d = dias.dropna(subset=["renovable_pct", "precio_medio"]).copy()
    d["tramo"] = pd.qcut(d["renovable_pct"], tramos, duplicates="drop")
    tabla = d.groupby("tramo", observed=True).agg(
        renovable_pct=("renovable_pct", "mean"),
        precio_medio=("precio_medio", "mean"),
        dias=("fecha", "size"),
    )
    return tabla.round(2).reset_index(drop=True)


def dias_destacados(dias: pd.DataFrame) -> dict[str, Any]:
    d = dias.dropna(subset=["precio_medio"])
    caro = d.loc[d["precio_medio"].idxmax()]
    barato = d.loc[d["precio_medio"].idxmin()]
    mas_ceros = d.loc[d["horas_cero"].idxmax()]
    return {
        "mas_caro": {
            "fecha": caro["fecha"],
            "precio_medio": float(caro["precio_medio"]),
        },
        "mas_barato": {
            "fecha": barato["fecha"],
            "precio_medio": float(barato["precio_medio"]),
        },
        "mas_horas_cero": {
            "fecha": mas_ceros["fecha"],
            "horas_cero": int(mas_ceros["horas_cero"]),
        },
    }


def hallazgos(horas: pd.DataFrame, dias: pd.DataFrame) -> dict[str, Any]:
    """Todas las cifras del EDA en un diccionario serializable."""
    anual = por_anio(horas, dias)
    perfil = perfil_horario(horas)
    ultimo = anual["anio"].max()
    perfil_ultimo = perfil[
        (perfil["anio"] == ultimo) & (perfil["estacion"] == "Primavera")
    ]
    return {
        "por_anio": anual.to_dict("records"),
        "mensual": mensual(dias).to_dict("records"),
        "perfil_horario": perfil.to_dict("records"),
        "relaciones": relaciones(dias),
        "precio_por_renovable": precio_por_renovable(dias).to_dict("records"),
        "dias_destacados": dias_destacados(dias),
        "hora_mas_barata_primavera": int(
            perfil_ultimo.loc[perfil_ultimo["precio_medio"].idxmin(), "hora"]
        )
        if len(perfil_ultimo)
        else None,
        # Solo días con precio: la tabla diaria lleva también el día siguiente
        # al último publicado, con su previsión meteorológica.
        "rango": {
            "desde": dias.loc[dias["precio_medio"].notna(), "fecha"].min(),
            "hasta": dias.loc[dias["precio_medio"].notna(), "fecha"].max(),
        },
    }
