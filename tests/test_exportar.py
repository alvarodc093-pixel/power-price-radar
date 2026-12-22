"""EDA, exportación para la app y previsión diaria, con datos sintéticos."""

from __future__ import annotations

import json
from datetime import date

import pandas as pd
import pytest

from radar import eda, exportar, prevision
from radar import preparacion as prep
from tests.conftest import raw_sintetico


@pytest.fixture(scope="module")
def tablas():
    return prep.preparar(raw_sintetico(dias=440))


@pytest.fixture(scope="module")
def proyecto(tmp_path_factory, tablas):
    """Un proyecto mínimo en disco con las tablas procesadas ya exportadas."""
    raiz = tmp_path_factory.mktemp("proyecto")
    procesado = raiz / "data" / "processed"
    procesado.mkdir(parents=True)
    for nombre, tabla in tablas.items():
        tabla.to_csv(procesado / f"{nombre}.csv", index=False)
    resultado = exportar.exportar(raiz, con_importancias=False)
    return raiz, resultado


# --- EDA -----------------------------------------------------------------------


def test_por_anio_y_mensual(tablas) -> None:
    anual = eda.por_anio(tablas["horas"], tablas["dias"])
    assert anual["anio"].tolist() == ["2025", "2026"]
    assert (anual["pct_horas_cero"] >= 0).all()
    assert len(eda.mensual(tablas["dias"])) == 15


def test_perfil_horario_tiene_las_24_horas(tablas) -> None:
    perfil = eda.perfil_horario(tablas["horas"])
    invierno = perfil[(perfil["anio"] == "2025") & (perfil["estacion"] == "Invierno")]
    assert sorted(invierno["hora"]) == list(range(24))


def test_relaciones_con_el_gas(tablas) -> None:
    # En los datos sintéticos el precio sube con el gas.
    assert eda.relaciones(tablas["dias"])["2025"]["gas"] > 0.5


def test_hallazgos_serializables(tablas) -> None:
    cifras = eda.hallazgos(tablas["horas"], tablas["dias"])
    json.dumps(exportar._limpiar(cifras))
    assert (
        cifras["dias_destacados"]["mas_caro"]["precio_medio"]
        >= cifras["dias_destacados"]["mas_barato"]["precio_medio"]
    )
    assert len(eda.precio_por_renovable(tablas["dias"])) >= 1


def test_el_rango_termina_en_el_ultimo_dia_con_precio(tablas) -> None:
    dias = tablas["dias"].copy()
    extra = dias.iloc[[-1]].assign(fecha="2099-01-01", precio_medio=float("nan"))
    cifras = eda.hallazgos(tablas["horas"], pd.concat([dias, extra], ignore_index=True))
    assert cifras["rango"]["hasta"] == dias["fecha"].max()


# --- exportación -----------------------------------------------------------------


def test_exportar_escribe_los_ficheros(proyecto) -> None:
    raiz, _ = proyecto
    for ruta in [
        "app/data/modelo.json",
        "app/data/mercado.json",
        "app/tests/casos_dorados.json",
        "data/processed/predicciones_test.csv",
        "data/processed/estrategias_test.csv",
    ]:
        assert (raiz / ruta).exists(), ruta


def test_modelo_json(proyecto) -> None:
    raiz, _ = proyecto
    doc = json.loads((raiz / "app/data/modelo.json").read_text("utf-8"))
    assert doc["elegido"] in doc["nombres"]
    assert len(doc["modelo"]["q90_hora"]) == 24
    assert len(doc["error_por_hora"]) == 24
    assert doc["metricas_test"]["mae"] < doc["candidatos_test"]["igual_que_hoy"]["mae"]


def test_casos_dorados_con_huecos(proyecto) -> None:
    raiz, _ = proyecto
    casos = json.loads((raiz / "app/tests/casos_dorados.json").read_text("utf-8"))
    assert casos[0]["variables"]["precio_7d"] is None
    assert len(casos[-1]["q90_hora"]) == 24


def test_estrategias_en_mercado(proyecto) -> None:
    _, resultado = proyecto
    cifras = resultado["estrategias"]
    assert 0 < cifras["captura_consumo"]["radar"] <= 1
    assert (
        cifras["ahorro_anual_eur_por_mw"]["perfecta"]
        >= cifras["ahorro_anual_eur_por_mw"]["radar"]
    )


def test_main_registra_la_captura(monkeypatch, caplog) -> None:
    monkeypatch.setattr(
        exportar,
        "exportar",
        lambda: {"estrategias": {"captura_consumo": {"radar": 0.5, "hoy": 0.3}}},
    )
    with caplog.at_level("INFO"):
        exportar.main()
    assert "50 %" in caplog.text


# --- previsión diaria ------------------------------------------------------------


@pytest.fixture
def raw_reciente():
    """Los últimos días de los datos sintéticos, como los bajaría la previsión."""
    raw = raw_sintetico(dias=30, inicio="2026-01-01")
    return raw, date(2026, 1, 29)


def test_ejecutar_prevision(monkeypatch, tmp_path, proyecto, raw_reciente) -> None:
    raiz, _ = proyecto
    raw, hoy = raw_reciente
    monkeypatch.setattr("radar.config.DIR_APP_DATOS", raiz / "app" / "data")
    monkeypatch.setattr(prevision, "descargar_recientes", lambda _hoy, _cache: raw)
    doc = prevision.ejecutar(tmp_path, hoy)

    assert doc["fecha"] == "2026-01-30"
    assert [h["hora"] for h in doc["horas"]] == list(range(24))
    assert all(h["inferior"] <= h["prediccion"] <= h["superior"] for h in doc["horas"])
    assert (
        doc["resumen"]["mejor_bloque"]["fin"] - doc["resumen"]["mejor_bloque"]["inicio"]
        == 4
    )
    assert "cambio_vs_hoy" in doc["resumen"]
    assert len(doc["entradas"]) == 24

    escrito = json.loads((tmp_path / "prevision.json").read_text("utf-8"))
    assert "seguimiento" in escrito
    historial = pd.read_csv(tmp_path / "historial.csv")
    assert len(historial) == 24
    # Los datos sintéticos traen el precio real de mañana: queda puntuado.
    assert historial["precio"].notna().sum() >= 23


def test_historial_sustituye_la_prevision_repetida() -> None:
    vieja = pd.DataFrame(
        {
            "fecha": ["2026-01-30"],
            "hora": [0],
            "prediccion": [1.0],
            "inferior": [0.0],
            "superior": [2.0],
            "precio": [float("nan")],
        }
    )
    nueva = vieja.drop(columns="precio").assign(prediccion=5.0)
    precios = pd.DataFrame(
        {
            "hora_utc": [pd.Timestamp("2026-01-29 23:00", tz="UTC")],
            "precio_es": [4.0],
        }
    )
    todo = prevision.actualizar_historial(vieja, nueva, precios)
    assert todo["prediccion"].tolist() == [5.0]
    assert todo["precio"].tolist() == [4.0]


def test_seguimiento_puntua_solo_lo_publicado() -> None:
    historial = pd.DataFrame(
        {
            "fecha": ["2026-01-01", "2026-01-01", "2026-01-02"],
            "hora": [0, 1, 0],
            "prediccion": [10.0, 20.0, 30.0],
            "inferior": [5.0, 15.0, 25.0],
            "superior": [15.0, 25.0, 35.0],
            "precio": [12.0, 40.0, float("nan")],
        }
    )
    s = prevision.seguimiento(historial)
    assert s["dias"] == 1 and s["mae"] == 11 and s["cobertura_90"] == 0.5
    vacio = prevision.seguimiento(historial.iloc[2:])
    assert vacio["mae"] is None and vacio["por_dia"] == []


def test_resumen_dia_sin_curva_completa() -> None:
    pred = pd.DataFrame({"hora": range(23), "prediccion": range(23)})
    r = prevision.resumen_dia(pred, None)
    assert r["hora_min"] == 0 and "mejor_bloque" not in r and "media_hoy" not in r


def test_leer_historial_inexistente(tmp_path) -> None:
    assert prevision.leer_historial(tmp_path / "no.csv").empty


def test_main_prevision(monkeypatch, caplog, tmp_path) -> None:
    doc = {
        "fecha": "2026-01-30",
        "resumen": {"media": 50.0, "hora_min": 14, "hora_max": 20},
    }
    monkeypatch.setattr(prevision, "ejecutar", lambda carpeta, hoy: doc)
    with caplog.at_level("INFO"):
        prevision.main(["--carpeta", str(tmp_path), "--hoy", "2026-01-29"])
    assert "mínimo a las 14 h" in caplog.text


def test_descargar_recientes_pide_cada_fuente(monkeypatch, tmp_path) -> None:
    llamadas = []

    def falsa(nombre):
        def funcion(*args, **kwargs):
            llamadas.append(nombre)
            return pd.DataFrame()

        return funcion

    monkeypatch.setattr(prevision.omie, "precios", falsa("omie"))
    monkeypatch.setattr(prevision.ree, "demanda", falsa("demanda"))
    monkeypatch.setattr(prevision.ree, "generacion", falsa("generacion"))
    monkeypatch.setattr(prevision.mibgas, "gas", falsa("gas"))
    monkeypatch.setattr(prevision.meteo, "pronostico", falsa("meteo"))
    raw = prevision.descargar_recientes(date(2026, 1, 29), tmp_path)
    assert set(raw) == {"precios", "demanda", "generacion", "gas", "meteo"}
    assert sorted(llamadas) == ["demanda", "gas", "generacion", "meteo", "omie"]


# --- informe -------------------------------------------------------------------


def test_informe_resume_las_metricas(proyecto, monkeypatch, capsys) -> None:
    from radar import informe

    raiz, _ = proyecto
    monkeypatch.setattr("radar.config.DIR_APP_DATOS", raiz / "app" / "data")
    informe.main()
    texto = capsys.readouterr().out
    assert "**Modelo elegido:**" in texto
    assert "(elegido)" in texto
    assert texto.count("\n| ") >= 5
