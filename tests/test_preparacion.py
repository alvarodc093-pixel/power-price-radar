"""Tabla horaria, resumen diario y variables del día siguiente sin fugas."""

from __future__ import annotations

import pandas as pd
import pytest

from radar import preparacion as prep


@pytest.fixture
def tablas(raw):
    return prep.preparar(raw)


def test_tabla_horaria_en_hora_local(raw) -> None:
    horas = prep.tabla_horaria(raw["precios"], raw["demanda"], raw["meteo"])
    # La primera hora UTC de 2025 es la 01:00 en Madrid.
    primera = horas.iloc[0]
    assert (primera["fecha"], primera["hora"]) == ("2025-01-01", 1)
    assert {"precio_es", "demanda", "viento", "radiacion", "temperatura"} <= set(
        horas.columns
    )


def test_la_hora_repetida_de_octubre_se_promedia() -> None:
    # 00:00 y 01:00 UTC del 26-10-2025 son las 02:00 de Madrid dos veces
    # (primero en horario de verano, después en el de invierno).
    horas_utc = pd.date_range("2025-10-25 22:00", periods=4, freq="h", tz="UTC")
    precios = pd.DataFrame(
        {"hora_utc": horas_utc, "precio_es": [10.0, 20.0, 40.0, 50.0], "precio_pt": 0.0}
    )
    demanda = pd.DataFrame({"hora_utc": horas_utc, "demanda": 1.0})
    meteo = pd.DataFrame(
        {
            "hora_utc": horas_utc,
            "punto": "x",
            "grupo": "eolico",
            "temperature_2m": 0.0,
            "wind_speed_100m": 0.0,
            "shortwave_radiation": 0.0,
        }
    )
    horas = prep.tabla_horaria(precios, demanda, meteo)
    dia = horas[horas["fecha"] == "2025-10-26"].set_index("hora")["precio_es"]
    assert dia[2] == 45.0 and dia.index.is_unique


def test_meteo_por_grupo_promedia_sus_puntos(raw) -> None:
    tiempo = prep.meteo_por_grupo(raw["meteo"])
    assert list(tiempo.columns) == ["hora_utc", "viento", "radiacion", "temperatura"]
    assert tiempo["temperatura"].eq(15).all()


def test_la_radiacion_se_asigna_a_la_hora_que_empieza() -> None:
    meteo = pd.DataFrame(
        {
            "hora_utc": ["2025-06-01 12:00:00+00:00", "2025-06-01 13:00:00+00:00"],
            "punto": "Sevilla",
            "grupo": "solar",
            "temperature_2m": 0.0,
            "wind_speed_100m": 0.0,
            "shortwave_radiation": [700.0, 800.0],
        }
    )
    tiempo = prep.meteo_por_grupo(meteo).set_index("hora_utc")["radiacion"]
    # La media de 12:00-13:00 llega marcada a las 13:00.
    assert tiempo[pd.Timestamp("2025-06-01 12:00", tz="UTC")] == 800.0


def test_tabla_diaria(tablas, raw) -> None:
    dias = tablas["dias"]
    fila = dias.iloc[1]
    assert fila["precio_min"] <= fila["precio_medio"] <= fila["precio_max"]
    assert fila["nuclear_gwh"] == 150
    gen = raw["generacion"].set_index("fecha").loc[fila["fecha"]]
    renovable = gen[["hidraulica", "eolica", "solar_fv", "solar_termica"]].sum()
    assert fila["renovable_pct"] == pytest.approx(
        renovable / gen["total"] * 100, abs=0.01
    )
    assert 0 <= fila["horas_negativas"] <= fila["horas_cero"] <= 24


def test_el_dataset_solo_usa_el_pasado(tablas) -> None:
    horas, ds = tablas["horas"], tablas["dataset"]
    precio = horas.set_index(["fecha", "hora"])["precio_es"]
    fila = ds[(ds["fecha"] == "2025-02-10") & (ds["hora"] == 13)].iloc[0]
    assert fila["precio"] == precio[("2025-02-10", 13)]
    assert fila["precio_1d"] == precio[("2025-02-09", 13)]
    assert fila["precio_7d"] == precio[("2025-02-03", 13)]
    demanda = horas.set_index(["fecha", "hora"])["demanda"]
    assert fila["demanda_2d"] == demanda[("2025-02-08", 13)]
    dias = tablas["dias"].set_index("fecha")
    assert fila["precio_gas_2d"] == dias.loc["2025-02-08", "precio_gas"]
    assert fila["precio_medio_1d"] == dias.loc["2025-02-09", "precio_medio"]


def test_el_dataset_descarta_filas_sin_historial(tablas) -> None:
    ds = tablas["dataset"]
    assert ds["fecha"].min() == "2025-01-08"
    assert ds[["precio", "precio_1d", "precio_7d"]].notna().all().all()


def test_calendario_marca_festivos_y_domingos() -> None:
    fechas = pd.Series(["2025-12-25", "2025-12-27", "2025-12-28", "2025-12-29"])
    cal = prep.calendario(fechas, prep.festivos(range(2025, 2026)))
    assert cal["festivo"].tolist() == [1, 0, 1, 0]
    assert cal["sabado"].tolist() == [0, 1, 0, 0]


def test_dataset_para_dias_sin_precio(tablas) -> None:
    horas, dias = tablas["horas"], tablas["dias"]
    completos = horas.groupby("fecha").size().loc[lambda n: n == 24].index
    horas = horas[horas["fecha"] <= completos.max()]
    manana = (pd.Timestamp(completos.max()) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    ds = prep.construir_dataset(horas, dias, fechas_objetivo=[manana])
    assert len(ds) == 24 and ds["precio"].isna().all()
    assert ds["precio_1d"].notna().sum() >= 23


def test_main_escribe_las_tablas(monkeypatch, tmp_path, raw) -> None:
    for nombre, tabla in raw.items():
        tabla.to_csv(tmp_path / f"{nombre}.csv", index=False)
    monkeypatch.setattr("radar.config.DIR_RAW", tmp_path)
    monkeypatch.setattr("radar.config.DIR_PROCESADO", tmp_path / "proc")
    prep.main()
    assert sorted(p.name for p in (tmp_path / "proc").glob("*.csv")) == [
        "dataset.csv",
        "dias.csv",
        "horas.csv",
    ]
