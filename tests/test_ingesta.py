"""Parsers y reintentos de la ingesta, con respuestas simuladas."""

from __future__ import annotations

import io
import json
from datetime import date

import pandas as pd
import pytest
import requests
import responses

from radar.config import PUNTOS
from radar.ingesta import meteo, mibgas, omie, ree
from radar.ingesta.__main__ import main as ingesta_main
from radar.ingesta.http import ClienteHttp, ErrorFuente


@pytest.fixture(autouse=True)
def sin_esperas(monkeypatch: pytest.MonkeyPatch) -> None:
    """Los reintentos no esperan de verdad en los tests."""
    monkeypatch.setattr("radar.ingesta.http.time.sleep", lambda _s: None)


def _cliente() -> ClienteHttp:
    return ClienteHttp(pausa_s=0)


def _fichero_omie(dia: date, periodos: int, precio=lambda p: float(p)) -> str:
    lineas = ["MARGINALPDBC;"]
    for p in range(1, periodos + 1):
        lineas.append(f"{dia:%Y;%m;%d};{p};{precio(p) + 1};{precio(p)};")
    return "\n".join([*lineas, "*", ""])


# --- HTTP --------------------------------------------------------------------


@responses.activate
def test_reintenta_los_5xx_y_devuelve_la_respuesta_buena() -> None:
    responses.get("https://x.test/a", status=503)
    responses.get("https://x.test/a", body="ok")
    assert _cliente().get("https://x.test/a").text == "ok"


def test_espera_el_429_sin_gastar_intentos(monkeypatch: pytest.MonkeyPatch) -> None:
    esperas: list[float] = []
    monkeypatch.setattr("radar.ingesta.http.time.sleep", esperas.append)
    with responses.RequestsMock() as mock:
        mock.get("https://x.test/a", status=429, headers={"Retry-After": "3"})
        for _ in range(5):
            mock.get("https://x.test/a", status=429)
        mock.get("https://x.test/a", body="ok")
        assert _cliente().get("https://x.test/a").text == "ok"
    assert esperas == [3.0] + [65.0] * 5


@responses.activate
def test_un_4xx_no_se_reintenta() -> None:
    responses.get("https://x.test/a", status=404, body="no")
    with pytest.raises(ErrorFuente, match="HTTP 404"):
        _cliente().get("https://x.test/a")
    assert len(responses.calls) == 1


@responses.activate
def test_agota_los_intentos() -> None:
    responses.get("https://x.test/a", status=500)
    with pytest.raises(ErrorFuente, match="tras 4 intentos"):
        _cliente().get("https://x.test/a")


def test_los_errores_de_red_cuentan_como_intento() -> None:
    with responses.RequestsMock() as mock:
        mock.get("https://x.test/a", body=requests.ConnectionError("caído"))
        mock.get("https://x.test/a", body="ok")
        assert _cliente().get("https://x.test/a").text == "ok"


def test_respeta_la_pausa_entre_peticiones(monkeypatch: pytest.MonkeyPatch) -> None:
    esperas: list[float] = []
    monkeypatch.setattr("radar.ingesta.http.time.sleep", esperas.append)
    cliente = ClienteHttp(pausa_s=10)
    with responses.RequestsMock() as mock:
        mock.get("https://x.test/a", body="ok")
        mock.get("https://x.test/a", body="ok")
        cliente.get("https://x.test/a")
        cliente.get("https://x.test/a")
    assert len(esperas) == 1 and esperas[0] > 9


# --- OMIE --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("dia", "horas"),
    [(date(2025, 1, 15), 24), (date(2025, 3, 30), 23), (date(2025, 10, 26), 25)],
)
def test_horas_del_dia_con_cambio_de_hora(dia: date, horas: int) -> None:
    assert omie.horas_del_dia(dia) == horas


def test_parsear_periodos_horarios_en_utc() -> None:
    dia = date(2025, 1, 15)
    df = omie.parsear(_fichero_omie(dia, 24), dia)
    assert len(df) == 24 and (df["minutos"] == 60).all()
    # La medianoche de Madrid en invierno son las 23:00 UTC del día anterior.
    assert df["inicio_utc"].iloc[0] == pd.Timestamp("2025-01-14 23:00", tz="UTC")
    assert df["precio_es"].iloc[0] == 1.0 and df["precio_pt"].iloc[0] == 2.0


def test_parsear_cuartos_de_hora_el_dia_de_25_horas() -> None:
    dia = date(2025, 10, 26)
    df = omie.parsear(_fichero_omie(dia, 100), dia)
    assert (df["minutos"] == 15).all()
    assert df["inicio_utc"].iloc[-1] == pd.Timestamp("2025-10-26 22:45", tz="UTC")


def test_parsear_rechaza_periodos_que_no_cuadran() -> None:
    dia = date(2025, 1, 15)
    with pytest.raises(ValueError, match="no reparten"):
        omie.parsear(_fichero_omie(dia, 25), dia)
    with pytest.raises(ValueError, match="no tiene periodos"):
        omie.parsear("MARGINALPDBC;\n*\n", dia)


def test_a_horas_promedia_los_cuartos() -> None:
    dia = date(2025, 11, 3)
    df = omie.a_horas(omie.parsear(_fichero_omie(dia, 96, precio=float), dia))
    assert len(df) == 24
    assert df["precio_es"].iloc[0] == pytest.approx((1 + 2 + 3 + 4) / 4)


@responses.activate
def test_precios_usa_la_cache_y_salta_los_dias_sin_publicar(tmp_path) -> None:
    dia1, dia2 = date(2025, 1, 15), date(2025, 1, 16)
    (tmp_path / omie.nombre_fichero(dia1)).write_text(_fichero_omie(dia1, 24))
    responses.get(omie.URL, body="<!DOCTYPE html><html></html>")
    df = omie.precios(_cliente(), dia1, dia2, tmp_path)
    assert len(df) == 24
    assert not (tmp_path / omie.nombre_fichero(dia2)).exists()


@responses.activate
def test_descargar_dia_guarda_el_fichero(tmp_path) -> None:
    dia = date(2025, 1, 15)
    responses.get(omie.URL, body=_fichero_omie(dia, 24))
    assert omie.descargar_dia(_cliente(), dia, tmp_path).startswith("MARGINALPDBC")
    assert (tmp_path / omie.nombre_fichero(dia)).exists()


@responses.activate
def test_descargar_dia_prueba_la_version_corregida(tmp_path) -> None:
    dia = date(2023, 5, 28)
    responses.get(omie.URL, status=404)
    responses.get(omie.URL, body=_fichero_omie(dia, 24))
    assert omie.descargar_dia(_cliente(), dia, tmp_path).startswith("MARGINALPDBC")
    assert (tmp_path / omie.nombre_fichero(dia, 2)).exists()
    # La segunda vez sale de la caché, aunque la versión no sea la primera.
    assert omie.descargar_dia(_cliente(), dia, tmp_path) is not None
    assert len(responses.calls) == 2


@responses.activate
def test_descargar_dia_sin_ninguna_version(tmp_path) -> None:
    responses.get(omie.URL, status=404)
    with pytest.raises(ErrorFuente, match="ninguna versión"):
        omie.descargar_dia(_cliente(), date(2023, 5, 28), tmp_path)


@responses.activate
def test_descargar_dia_propaga_otros_errores(tmp_path) -> None:
    responses.get(omie.URL, status=403)
    with pytest.raises(ErrorFuente, match="HTTP 403"):
        omie.descargar_dia(_cliente(), date(2023, 5, 28), tmp_path)


@responses.activate
def test_precios_sin_ningun_dia_publicado(tmp_path) -> None:
    responses.get(omie.URL, body="<html>")
    df = omie.precios(_cliente(), date(2099, 1, 1), date(2099, 1, 1), tmp_path)
    assert df.empty and list(df.columns) == ["hora_utc", "precio_es", "precio_pt"]


# --- REE ---------------------------------------------------------------------


def _serie(titulo: str, valores: list[tuple[str, float]]) -> dict:
    return {
        "attributes": {
            "title": titulo,
            "values": [{"datetime": d, "value": v} for d, v in valores],
        }
    }


def test_parsear_demanda_media_horaria_en_utc() -> None:
    cuerpo = {
        "included": [
            _serie(
                "Real",
                [
                    ("2025-01-15T00:00:00.000+01:00", 100),
                    ("2025-01-15T00:30:00.000+01:00", 200),
                    ("2025-01-15T01:00:00.000+01:00", 300),
                ],
            ),
            _serie("Prevista", [("2025-01-15T00:00:00.000+01:00", 110)]),
        ]
    }
    df = ree.parsear_demanda(cuerpo)
    assert df["hora_utc"].iloc[0] == pd.Timestamp("2025-01-14 23:00", tz="UTC")
    assert df["demanda"].tolist() == [150, 300]
    assert df["demanda_prevista"].iloc[0] == 110


def test_parsear_demanda_sin_series() -> None:
    assert ree.parsear_demanda({"included": [_serie("Otra", [])]}).empty


def test_parsear_generacion_agrupa_tecnologias() -> None:
    cuerpo = {
        "included": [
            _serie("Eólica", [("2025-01-15T00:00:00.000+01:00", 10.0)]),
            _serie("Solar fotovoltaica", [("2025-01-15T00:00:00.000+01:00", 5.0)]),
            _serie("Turbina de gas", [("2025-01-15T00:00:00.000+01:00", 1.0)]),
            _serie("Biocombustibles", [("2025-01-15T00:00:00.000+01:00", 2.0)]),
        ]
    }
    fila = ree.parsear_generacion(cuerpo).iloc[0]
    assert fila["fecha"] == "2025-01-15"
    assert fila["eolica"] == 10 and fila["solar_fv"] == 5 and fila["otras"] == 3


def test_ree_sin_datos_lanza_el_motivo() -> None:
    cuerpo = {"errors": [{"description": "El geo_limit no admite hour"}]}
    with pytest.raises(ErrorFuente, match="no admite hour"):
        ree.parsear_generacion(cuerpo)


def test_meses_cubre_el_tramo() -> None:
    assert ree.meses(date(2025, 1, 20), date(2025, 3, 5)) == [
        (date(2025, 1, 20), date(2025, 1, 31)),
        (date(2025, 2, 1), date(2025, 2, 28)),
        (date(2025, 3, 1), date(2025, 3, 5)),
    ]


@responses.activate
def test_demanda_y_generacion_piden_por_tramos() -> None:
    demanda = {"included": [_serie("Real", [("2025-01-15T00:00:00.000+01:00", 1)])]}
    generacion = {
        "included": [_serie("Nuclear", [("2025-01-15T00:00:00.000+01:00", 1.0)])]
    }
    responses.get(ree.URL_DEMANDA, json=demanda)
    responses.get(ree.URL_GENERACION, json=generacion)
    assert len(ree.demanda(_cliente(), date(2025, 1, 1), date(2025, 2, 10))) == 1
    assert len(ree.generacion(_cliente(), date(2024, 12, 1), date(2025, 1, 31))) == 1
    assert len(responses.calls) == 4


# --- MIBGAS ------------------------------------------------------------------


def _excel_mibgas(filas: list[dict]) -> bytes:
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as escritor:
        pd.DataFrame({"x": [1]}).to_excel(escritor, sheet_name="Disclaimer")
        pd.DataFrame(filas).to_excel(escritor, sheet_name=mibgas.HOJA, index=False)
    return buffer.getvalue()


def _fila_gas(dia: str, producto: str, ref: float | None, subasta: float) -> dict:
    return {
        "Trading day": pd.Timestamp(dia),
        "Product": producto,
        "Area": "ES",
        "Reference Price\n[EUR/MWh]": ref,
        "Auction Price\n[EUR/MWh]": subasta,
    }


def test_parsear_gas_filtra_el_producto_diario() -> None:
    contenido = _excel_mibgas(
        [
            _fila_gas("2025-01-02", "GDAES_D+1", None, 41.0),
            _fila_gas("2025-01-01", "GDAES_D+1", 40.0, 39.0),
            _fila_gas("2025-01-01", "GWDES", 50.0, 50.0),
        ]
    )
    df = mibgas.parsear(contenido)
    assert df.to_dict("records") == [
        {"fecha": "2025-01-01", "precio_gas": 40.0},
        {"fecha": "2025-01-02", "precio_gas": 41.0},
    ]


@responses.activate
def test_gas_reutiliza_los_anios_cerrados(tmp_path) -> None:
    contenido = _excel_mibgas([_fila_gas("2024-12-31", "GDAES_D+1", 30.0, 30.0)])
    (tmp_path / "MIBGAS_Data_2024.xlsx").write_bytes(contenido)
    responses.get(
        mibgas.URL.format(anio=2025),
        body=_excel_mibgas([_fila_gas("2025-01-01", "GDAES_D+1", 31.0, 31.0)]),
    )
    df = mibgas.gas(_cliente(), date(2024, 12, 1), date(2025, 1, 10), tmp_path)
    assert df["precio_gas"].tolist() == [30.0, 31.0]
    assert len(responses.calls) == 1


# --- Open-Meteo --------------------------------------------------------------


def _cuerpo_meteo(inicio: str, horas: int) -> dict:
    tiempos = pd.date_range(inicio, periods=horas, freq="h").strftime("%Y-%m-%dT%H:%M")
    return {
        "hourly": {
            "time": list(tiempos),
            "temperature_2m": [10.0] * horas,
            "wind_speed_100m": [20.0] * horas,
            "shortwave_radiation": [0.0] * horas,
        }
    }


def test_parsear_meteo_en_utc() -> None:
    df = meteo.parsear(_cuerpo_meteo("2025-01-15", 3), PUNTOS[0])
    assert df["hora_utc"].iloc[0] == pd.Timestamp("2025-01-15", tz="UTC")
    assert set(df["punto"]) == {PUNTOS[0].nombre}


def _por_fechas(peticion):
    """Respuesta del archivo con las horas del tramo pedido."""
    from urllib.parse import parse_qs, urlparse

    consulta = parse_qs(urlparse(peticion.url).query)
    inicio = pd.Timestamp(consulta["start_date"][0])
    fin = pd.Timestamp(consulta["end_date"][0])
    horas = int((fin - inicio).days + 1) * 24
    return 200, {}, json.dumps(_cuerpo_meteo(str(inicio.date()), horas))


def test_trimestres_cubren_el_tramo() -> None:
    assert meteo.trimestres(date(2025, 2, 10), date(2025, 7, 3)) == [
        (date(2025, 2, 10), date(2025, 3, 31)),
        (date(2025, 4, 1), date(2025, 6, 30)),
        (date(2025, 7, 1), date(2025, 7, 3)),
    ]


@responses.activate
def test_historico_usa_la_cache_de_anios_cerrados(tmp_path) -> None:
    responses.add_callback(responses.GET, meteo.URL_HISTORICO, callback=_por_fechas)
    df = meteo.historico(_cliente(), date(2024, 12, 31), date(2025, 1, 1), tmp_path)
    assert len(df) == 2 * 24 * len(PUNTOS)
    assert not df.duplicated(["hora_utc", "punto"]).any()
    llamadas = len(responses.calls)
    meteo.historico(_cliente(), date(2024, 12, 31), date(2025, 1, 1), tmp_path)
    # El año cerrado sale de la caché; solo se vuelve a pedir el último.
    assert len(responses.calls) - llamadas == len(PUNTOS)


@responses.activate
def test_historico_pide_un_anio_por_trimestres(tmp_path) -> None:
    responses.add_callback(responses.GET, meteo.URL_HISTORICO, callback=_por_fechas)
    df = meteo.historico_punto(
        _cliente(), PUNTOS[0], 2024, date(2024, 1, 1), date(2025, 1, 1), tmp_path
    )
    assert len(responses.calls) == 4
    assert len(df) == 366 * 24


@responses.activate
def test_pronostico_pide_cada_punto() -> None:
    responses.get(meteo.URL_PRONOSTICO, json=_cuerpo_meteo("2025-01-15", 24))
    df = meteo.pronostico(_cliente())
    assert df["punto"].nunique() == len(PUNTOS)


# --- orquestación ------------------------------------------------------------


def test_main_escribe_una_tabla_por_fuente(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr("radar.config.DIR_RAW", tmp_path)
    tabla = pd.DataFrame({"a": [1]})
    for modulo, funcion in [
        (omie, "precios"),
        (ree, "demanda"),
        (ree, "generacion"),
        (mibgas, "gas"),
        (meteo, "historico"),
    ]:
        monkeypatch.setattr(modulo, funcion, lambda *a, **k: tabla)
    ingesta_main(["--desde", "2025-01-01", "--hasta", "2025-01-02"])
    assert sorted(p.name for p in tmp_path.glob("*.csv")) == [
        "demanda.csv",
        "gas.csv",
        "generacion.csv",
        "meteo.csv",
        "precios.csv",
    ]
