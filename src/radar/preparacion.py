"""Tabla horaria limpia y conjunto de modelado del día siguiente.

1. `horas.csv`: una fila por hora local de Madrid con el precio, la demanda y
   el tiempo previsto, agregado por tecnología (viento en las zonas eólicas,
   radiación en las solares y temperatura en las grandes ciudades).
2. `dias.csv`: el resumen de cada día (precio medio, horas a cero o menos,
   mix de generación y gas), la base del análisis exploratorio.
3. `dataset.csv`: una fila por hora del día objetivo T con las variables que
   se conocen la mañana del día anterior (D = T - 1), antes de que cierre la
   subasta a las 12:00:

   - precios: los de D, publicados por OMIE el día D - 1, y los de T - 7;
   - demanda y generación: las del día D - 1, el último completo;
   - gas: la última sesión de MIBGAS cerrada (la de D - 1);
   - tiempo: la previsión archivada para la hora de T y la de D.

   Nada del propio día T entra salvo la previsión meteorológica y el
   calendario, que se conocen por adelantado.

Los días de cambio de hora tienen 23 o 25 horas locales. Para que cada hora
del día tenga una sola fila, la hora repetida de octubre se promedia y la que
falta en marzo se queda sin fila.

Uso:
    python -m radar.preparacion
"""

from __future__ import annotations

import logging

import holidays
import pandas as pd

from radar import config

logger = logging.getLogger("radar.preparacion")

TECNOLOGIAS = ["nuclear", "hidraulica", "eolica", "solar_fv", "ciclo_combinado"]


# --- tabla horaria -----------------------------------------------------------


def meteo_por_grupo(meteo: pd.DataFrame) -> pd.DataFrame:
    """Media de cada variable en los puntos de su grupo, por hora UTC.

    Open-Meteo da la radiación como media de la hora *anterior* a la marca
    (la de las 15:00 es la de 14:00-15:00), mientras que el precio de una
    hora es el del intervalo que empieza en ella. La radiación se adelanta
    una hora para que cada fila hable del mismo intervalo; viento y
    temperatura son instantáneos y se dejan en su marca.
    """
    grupos = {
        "eolico": ("wind_speed_100m", "viento", 0),
        "solar": ("shortwave_radiation", "radiacion", 1),
        "demanda": ("temperature_2m", "temperatura", 0),
    }
    partes = []
    for grupo, (variable, nombre, adelanto_h) in grupos.items():
        serie = meteo[meteo["grupo"] == grupo].groupby("hora_utc")[variable].mean()
        serie.index = pd.to_datetime(serie.index, utc=True) - pd.Timedelta(
            hours=adelanto_h
        )
        partes.append(serie.rename(nombre))
    marcas = pd.DatetimeIndex(pd.to_datetime(meteo["hora_utc"].unique(), utc=True))
    marcas = marcas.sort_values()
    unida = pd.concat(partes, axis=1, sort=True).reindex(marcas)
    return unida.round(2).rename_axis("hora_utc").reset_index()


def a_hora_local(df: pd.DataFrame) -> pd.DataFrame:
    """Añade la fecha y la hora locales de Madrid a una tabla con `hora_utc`."""
    local = pd.to_datetime(df["hora_utc"], utc=True).dt.tz_convert(config.ZONA)
    return df.assign(fecha=local.dt.date.astype(str), hora=local.dt.hour)


def tabla_horaria(
    precios: pd.DataFrame, demanda: pd.DataFrame, meteo: pd.DataFrame
) -> pd.DataFrame:
    """Una fila por fecha y hora local con todo lo que se mide por horas."""
    tiempo = meteo_por_grupo(meteo)
    tablas = []
    for df in (precios, demanda, tiempo):
        df = df.copy()
        df["hora_utc"] = pd.to_datetime(df["hora_utc"], utc=True)
        tablas.append(df.set_index("hora_utc"))
    unida = tablas[0].join(tablas[1:], how="outer").reset_index()
    unida = a_hora_local(unida)
    columnas = [c for c in unida.columns if c not in ("hora_utc", "fecha", "hora")]
    # La hora repetida del cambio de octubre se promedia.
    horas = unida.groupby(["fecha", "hora"], as_index=False)[columnas].mean()
    return horas.round(2).sort_values(["fecha", "hora"], ignore_index=True)


# --- resumen diario ----------------------------------------------------------


def tabla_diaria(
    horas: pd.DataFrame, generacion: pd.DataFrame, gas: pd.DataFrame
) -> pd.DataFrame:
    con_precio = horas.dropna(subset=["precio_es"])
    precio = con_precio.groupby("fecha")["precio_es"]
    dias = pd.DataFrame(
        {
            "precio_medio": precio.mean(),
            "precio_min": precio.min(),
            "precio_max": precio.max(),
            "horas_cero": precio.apply(lambda p: int((p <= 0).sum())),
            "horas_negativas": precio.apply(lambda p: int((p < 0).sum())),
            "precio_medio_pt": con_precio.groupby("fecha")["precio_pt"].mean(),
            "demanda_gwh": horas.groupby("fecha")["demanda"].sum(min_count=20) / 1000,
        }
    )
    gen = generacion.set_index("fecha")
    for tecnologia in TECNOLOGIAS:
        dias[f"{tecnologia}_gwh"] = gen[tecnologia] / 1000
    dias["renovable_pct"] = (
        gen[["hidraulica", "eolica", "solar_fv", "solar_termica"]].sum(axis=1)
        / gen["total"]
        * 100
    )
    dias = dias.join(gas.set_index("fecha")["precio_gas"])
    dias.index.name = "fecha"
    return dias.round(2).reset_index().sort_values("fecha", ignore_index=True)


# --- conjunto de modelado ----------------------------------------------------


def festivos(anios: range) -> set[str]:
    """Festivos nacionales: los autonómicos mueven poco la demanda peninsular."""
    return {str(d) for d in holidays.Spain(years=list(anios))}


def calendario(fechas: pd.Series, festivos_nac: set[str]) -> pd.DataFrame:
    """Variables de calendario; `festivo` incluye los domingos (demanda parecida)."""
    dt = pd.to_datetime(fechas)
    return pd.DataFrame(
        {
            "dia_semana": dt.dt.day_of_week,
            "mes": dt.dt.month,
            "festivo": (fechas.isin(festivos_nac) | (dt.dt.day_of_week == 6)).astype(
                int
            ),
            "sabado": (dt.dt.day_of_week == 5).astype(int),
        },
        index=fechas.index,
    )


def _desplazar(tabla: pd.DataFrame, dias: int, sufijo: str) -> pd.DataFrame:
    """La tabla con la fecha movida `dias` hacia delante y las columnas renombradas.

    Así la fila de la fecha T recibe los valores de T - dias.
    """
    movida = tabla.copy()
    movida["fecha"] = (
        pd.to_datetime(movida["fecha"]) + pd.Timedelta(days=dias)
    ).dt.strftime("%Y-%m-%d")
    claves = [c for c in ("fecha", "hora") if c in movida.columns]
    return movida.rename(
        columns={c: f"{c}_{sufijo}" for c in movida.columns if c not in claves}
    )


def construir_dataset(
    horas: pd.DataFrame, dias: pd.DataFrame, fechas_objetivo: list[str] | None = None
) -> pd.DataFrame:
    """Una fila por hora del día objetivo con las variables conocidas en D.

    `fechas_objetivo` permite construir filas de días sin precio todavía (la
    previsión de mañana); por defecto, todos los días con precio.
    """
    if fechas_objetivo is None:
        base = horas.dropna(subset=["precio_es"])[["fecha", "hora", "precio_es"]]
        base = base.rename(columns={"precio_es": "precio"})
    else:
        base = pd.DataFrame(
            [(f, h) for f in fechas_objetivo for h in range(24)],
            columns=["fecha", "hora"],
        )
        base = base.merge(
            horas[["fecha", "hora", "precio_es"]].rename(
                columns={"precio_es": "precio"}
            ),
            on=["fecha", "hora"],
            how="left",
        )

    # Precios de D (= T - 1) y de T - 7, hora a hora.
    precio_h = horas[["fecha", "hora", "precio_es"]].rename(
        columns={"precio_es": "precio"}
    )
    ds = base.merge(_desplazar(precio_h, 1, "1d"), on=["fecha", "hora"], how="left")
    ds = ds.merge(_desplazar(precio_h, 7, "7d"), on=["fecha", "hora"], how="left")

    # Resumen del día D: precio medio, mínimo y máximo.
    resumen_d = dias[["fecha", "precio_medio", "precio_min", "precio_max"]]
    ds = ds.merge(_desplazar(resumen_d, 1, "1d"), on="fecha", how="left")

    # Demanda de D - 1 a la misma hora y su media diaria.
    demanda_h = horas[["fecha", "hora", "demanda"]]
    ds = ds.merge(_desplazar(demanda_h, 2, "2d"), on=["fecha", "hora"], how="left")
    contexto = dias[
        ["fecha", "demanda_gwh", "precio_gas", *[f"{t}_gwh" for t in TECNOLOGIAS]]
    ]
    ds = ds.merge(_desplazar(contexto, 2, "2d"), on="fecha", how="left")

    # Tiempo previsto para la hora de T y para la misma hora de D.
    tiempo = horas[["fecha", "hora", "viento", "radiacion", "temperatura"]]
    ds = ds.merge(tiempo, on=["fecha", "hora"], how="left")
    ds = ds.merge(_desplazar(tiempo, 1, "1d"), on=["fecha", "hora"], how="left")
    medias_dia = (
        tiempo.groupby("fecha")[["viento", "radiacion", "temperatura"]].mean().round(2)
    )
    medias_dia.columns = [f"{c}_dia" for c in medias_dia.columns]
    ds = ds.merge(medias_dia.reset_index(), on="fecha", how="left")

    anios = range(int(ds["fecha"].min()[:4]) - 1, int(ds["fecha"].max()[:4]) + 2)
    festivos_nac = festivos(anios)
    ds = ds.join(calendario(ds["fecha"], festivos_nac))
    ayer = (pd.to_datetime(ds["fecha"]) - pd.Timedelta(days=1)).dt.strftime("%Y-%m-%d")
    ds["festivo_1d"] = (
        ayer.isin(festivos_nac) | (pd.to_datetime(ayer).dt.day_of_week == 6)
    ).astype(int)

    ds["temperatura_desvio"] = (ds["temperatura"] - 18).abs()
    return ds.sort_values(["fecha", "hora"], ignore_index=True)


def con_historial(ds: pd.DataFrame) -> pd.DataFrame:
    """Filas con objetivo y con los precios previos imprescindibles."""
    completas = ds.dropna(subset=["precio", "precio_1d", "precio_7d"])
    return completas.reset_index(drop=True)


# --- orquestación ------------------------------------------------------------


def leer_raw() -> dict[str, pd.DataFrame]:
    return {
        nombre: pd.read_csv(config.DIR_RAW / f"{nombre}.csv")
        for nombre in ("precios", "demanda", "generacion", "gas", "meteo")
    }


def preparar(raw: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    horas = tabla_horaria(raw["precios"], raw["demanda"], raw["meteo"])
    dias = tabla_diaria(horas, raw["generacion"], raw["gas"])
    dataset = con_historial(construir_dataset(horas, dias))
    return {"horas": horas, "dias": dias, "dataset": dataset}


def resumen(tablas: dict[str, pd.DataFrame]) -> str:
    ds = tablas["dataset"]
    return (
        f"{len(tablas['horas'])} horas, {len(tablas['dias'])} días; "
        f"dataset de {len(ds)} filas del {ds['fecha'].min()} al {ds['fecha'].max()}, "
        f"{int(ds.isna().any(axis=1).sum())} con algún dato imputable"
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    tablas = preparar(leer_raw())
    config.DIR_PROCESADO.mkdir(parents=True, exist_ok=True)
    for nombre, tabla in tablas.items():
        tabla.to_csv(config.DIR_PROCESADO / f"{nombre}.csv", index=False)
    logger.info(resumen(tablas))


if __name__ == "__main__":
    main()
