"""Previsión de mañana y seguimiento de las previsiones anteriores.

Se ejecuta cada mañana, antes de que cierre la subasta de OMIE (12:00):

1. Descarga los últimos días de cada fuente: precios de OMIE hasta hoy,
   demanda y mix de REE hasta ayer, la sesión de gas más reciente y el
   pronóstico meteorológico de hoy y mañana.
2. Construye las variables de mañana con las mismas funciones que el
   entrenamiento (`radar.preparacion`).
3. Predice con `app/data/modelo.json`, el mismo fichero que usa la app, a
   través de `radar.modelo.predecir_json`: no hay un modelo en pickle que
   pueda desincronizarse del que ve el usuario.
4. Añade la previsión al historial y puntúa las anteriores cuyo precio real
   ya ha publicado OMIE.

Uso:
    python -m radar.prevision                       # escribe en app/data
    python -m radar.prevision --carpeta salida/     # p. ej. la rama de datos
"""

from __future__ import annotations

import argparse
import json
import logging
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from radar import config, estrategias
from radar import modelo as m
from radar import preparacion as prep
from radar.ingesta import meteo, mibgas, omie, ree
from radar.ingesta.http import ClienteHttp

logger = logging.getLogger("radar.prevision")

DIAS_ATRAS = 9  # T - 7 necesita los precios de hace ocho días
DIAS_SEGUIMIENTO = 60
COLUMNAS_HISTORIAL = ["fecha", "hora", "prediccion", "inferior", "superior", "precio"]


def descargar_recientes(hoy: date, cache: Path) -> dict[str, pd.DataFrame]:
    desde = hoy - timedelta(days=DIAS_ATRAS)
    cliente = ClienteHttp(pausa_s=0.3)
    ayer = hoy - timedelta(days=1)
    # Los ficheros de días ya casados no cambian; el de mañana puede no existir.
    precios = omie.precios(cliente, desde, hoy + timedelta(days=1), cache / "omie")
    return {
        "precios": precios,
        "demanda": ree.demanda(cliente, desde, ayer),
        "generacion": ree.generacion(cliente, desde, ayer),
        "gas": mibgas.gas(cliente, desde - timedelta(days=7), hoy, cache / "mibgas"),
        "meteo": meteo.pronostico(cliente, dias=2, dias_atras=DIAS_ATRAS),
    }


def variables_manana(raw: dict[str, pd.DataFrame], manana: str) -> pd.DataFrame:
    horas = prep.tabla_horaria(raw["precios"], raw["demanda"], raw["meteo"])
    dias = prep.tabla_diaria(horas, raw["generacion"], raw["gas"])
    # El gas de la última sesión se arrastra a los días sin sesión publicada.
    dias["precio_gas"] = dias["precio_gas"].ffill()
    return prep.construir_dataset(horas, dias, fechas_objetivo=[manana])


def _a_fila(serie: pd.Series) -> dict[str, float | None]:
    return {c: (None if pd.isna(serie[c]) else float(serie[c])) for c in m.VARIABLES}


def predecir(modelo_json: dict[str, Any], variables: pd.DataFrame) -> pd.DataFrame:
    """Previsión con su intervalo para cada hora de las variables dadas."""
    q90 = modelo_json["q90_hora"]
    filas = []
    for _, fila in variables.iterrows():
        pred = m.predecir_json(modelo_json, _a_fila(fila))
        hora = int(fila["hora"])
        filas.append(
            {
                "fecha": fila["fecha"],
                "hora": hora,
                "prediccion": round(pred, 2),
                "inferior": round(pred - q90[hora], 2),
                "superior": round(pred + q90[hora], 2),
            }
        )
    return pd.DataFrame(filas)


def actualizar_historial(
    historial: pd.DataFrame, nueva: pd.DataFrame, precios: pd.DataFrame
) -> pd.DataFrame:
    """Une la previsión nueva al historial y rellena los precios ya publicados."""
    nueva = nueva.assign(precio=np.nan)
    if not historial.empty:
        repetidas = historial["fecha"].isin(nueva["fecha"])
        historial = historial[~repetidas]
    todo = pd.concat([historial, nueva], ignore_index=True)[COLUMNAS_HISTORIAL]
    reales = prep.a_hora_local(precios.copy())
    reales = reales.groupby(["fecha", "hora"])["precio_es"].mean()
    clave = pd.MultiIndex.from_frame(todo[["fecha", "hora"]])
    publicados = pd.Series(reales.reindex(clave).to_numpy(), index=todo.index)
    todo["precio"] = todo["precio"].fillna(publicados)
    return todo.sort_values(["fecha", "hora"], ignore_index=True)


def seguimiento(
    historial: pd.DataFrame, dias: int = DIAS_SEGUIMIENTO
) -> dict[str, Any]:
    """Error diario de las previsiones ya puntuadas (las de los últimos `dias`)."""
    puntuadas = historial.dropna(subset=["precio"])
    fechas = sorted(puntuadas["fecha"].unique())[-dias:]
    puntuadas = puntuadas[puntuadas["fecha"].isin(fechas)]
    error = (puntuadas["prediccion"] - puntuadas["precio"]).abs()
    dentro = puntuadas["precio"].between(puntuadas["inferior"], puntuadas["superior"])
    por_dia = (
        puntuadas.assign(error=error, dentro=dentro)
        .groupby("fecha")
        .agg(
            mae=("error", "mean"),
            cobertura=("dentro", "mean"),
            precio_medio=("precio", "mean"),
            prediccion_media=("prediccion", "mean"),
        )
        .round(3)
        .reset_index()
    )
    return {
        "dias": len(fechas),
        "mae": round(float(error.mean()), 2) if len(error) else None,
        "cobertura_90": round(float(dentro.mean()), 4) if len(dentro) else None,
        "por_dia": por_dia.to_dict("records"),
    }


def resumen_dia(pred: pd.DataFrame, hoy: pd.Series | None) -> dict[str, Any]:
    """Cifras que enseña la portada: media, horas extremas y mejor bloque."""
    curva = pred.sort_values("hora")
    valores = curva["prediccion"].to_numpy(float)
    salida: dict[str, Any] = {
        "media": round(float(valores.mean()), 2),
        "hora_min": int(curva["hora"].iloc[int(valores.argmin())]),
        "hora_max": int(curva["hora"].iloc[int(valores.argmax())]),
        "horas_cero": int((valores <= 0.5).sum()),
    }
    if len(valores) == 24:
        inicio = estrategias.mejor_bloque(valores)
        salida["mejor_bloque"] = {
            "inicio": inicio,
            "fin": inicio + estrategias.HORAS_BLOQUE,
            "precio": round(float(valores[inicio : inicio + 4].mean()), 2),
        }
    if hoy is not None and hoy.notna().sum() >= 20:
        salida["media_hoy"] = round(float(hoy.mean()), 2)
        salida["cambio_vs_hoy"] = round(float(valores.mean() / hoy.mean() - 1), 4)
    return salida


def documento_prevision(
    pred: pd.DataFrame, variables: pd.DataFrame, generado: datetime
) -> dict[str, Any]:
    entradas = variables[["hora", *[v for v in m.VARIABLES if v != "hora"]]]
    hoy = variables.set_index("hora")["precio_1d"]
    horas = pred.merge(
        variables[["hora", "precio_1d"]].rename(columns={"precio_1d": "precio_hoy"}),
        on="hora",
    )
    return {
        "generado_en": generado.isoformat(timespec="minutes"),
        "fecha": str(pred["fecha"].iloc[0]),
        "horas": horas.replace({np.nan: None}).to_dict("records"),
        "resumen": resumen_dia(pred, hoy),
        # La app parte de estas variables en el simulador «¿y si…?».
        "entradas": entradas.replace({np.nan: None}).to_dict("records"),
    }


def escribir(carpeta: Path, documento: dict[str, Any], historial: pd.DataFrame) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    historial.to_csv(carpeta / "historial.csv", index=False)
    salida = documento | {"seguimiento": seguimiento(historial)}
    (carpeta / "prevision.json").write_text(
        json.dumps(salida, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    logger.info("Previsión del %s escrita en %s", documento["fecha"], carpeta)


def leer_historial(ruta: Path) -> pd.DataFrame:
    if not ruta.exists():
        return pd.DataFrame(columns=COLUMNAS_HISTORIAL)
    return pd.read_csv(ruta, dtype={"fecha": str})


def ejecutar(carpeta: Path, hoy: date | None = None) -> dict[str, Any]:
    hoy = hoy or pd.Timestamp.now(tz=config.ZONA).date()
    manana = str(hoy + timedelta(days=1))
    raw = descargar_recientes(hoy, config.DIR_RAW / "cache")
    modelo_json = json.loads((config.DIR_APP_DATOS / "modelo.json").read_text("utf-8"))
    variables = variables_manana(raw, manana)
    pred = predecir(modelo_json["modelo"], variables)
    historial = actualizar_historial(
        leer_historial(carpeta / "historial.csv"), pred, raw["precios"]
    )
    documento = documento_prevision(pred, variables, datetime.now(UTC))
    escribir(carpeta, documento, historial)
    return documento


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--carpeta", type=Path, default=config.DIR_APP_DATOS)
    parser.add_argument(
        "--hoy",
        type=date.fromisoformat,
        default=None,
        help="por defecto, hoy en Madrid",
    )
    args = parser.parse_args(argv)
    documento = ejecutar(args.carpeta, args.hoy)
    r = documento["resumen"]
    logger.info(
        "Mañana %s: media %.1f €/MWh, mínimo a las %d h, máximo a las %d h",
        documento["fecha"],
        r["media"],
        r["hora_min"],
        r["hora_max"],
    )


if __name__ == "__main__":
    main()
