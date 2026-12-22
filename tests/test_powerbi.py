"""Tablas y proyecto de Power BI, sobre un proyecto sintético exportado."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from radar import exportar, powerbi
from radar import preparacion as prep
from tests.conftest import raw_sintetico


@pytest.fixture(scope="module")
def proyecto(tmp_path_factory):
    raiz = tmp_path_factory.mktemp("pbi")
    procesado = raiz / "data" / "processed"
    procesado.mkdir(parents=True)
    for nombre, tabla in prep.preparar(raw_sintetico(dias=440)).items():
        tabla.to_csv(procesado / f"{nombre}.csv", index=False)
    exportar.exportar(raiz, con_importancias=False)
    return raiz


@pytest.fixture
def rutas(monkeypatch, proyecto, tmp_path):
    monkeypatch.setattr("radar.config.DIR_PROCESADO", proyecto / "data" / "processed")
    monkeypatch.setattr("radar.config.DIR_APP_DATOS", proyecto / "app" / "data")
    monkeypatch.setattr(powerbi, "DIR_POWERBI", tmp_path)
    return tmp_path


@pytest.mark.parametrize(
    ("hora", "esperada"),
    [
        (0, "Madrugada"),
        (8, "Mañana"),
        (13, "Horas solares"),
        (20, "Tarde"),
        (23, "Madrugada"),
    ],
)
def test_franjas(hora, esperada):
    assert powerbi.franja(hora).startswith(esperada)


def test_calendario_y_horas():
    dias = pd.DataFrame({"fecha": ["2025-12-24", "2025-12-26"]})
    cal = powerbi.tabla_calendario(dias)
    assert cal["fecha"].tolist() == ["2025-12-24", "2025-12-25", "2025-12-26"]
    assert cal["festivo"].tolist() == ["No", "Sí", "No"]
    assert (
        cal["nombre_dia"].iloc[1] == "Jueves" and cal["estacion"].iloc[0] == "Invierno"
    )
    horas = powerbi.tabla_horas()
    assert len(horas) == 24 and horas["etiqueta"].iloc[9] == "09:00"


def test_las_metricas_del_panel_coinciden_con_la_app(rutas, proyecto):
    tablas = powerbi.escribir_datos(rutas / "datos")
    modelo = json.loads((proyecto / "app/data/modelo.json").read_text("utf-8"))
    pred = tablas["predicciones"]
    assert pred["error_abs"].mean() == pytest.approx(
        modelo["metricas_test"]["mae"], abs=0.01
    )
    assert pred["dentro_rango"].mean() == pytest.approx(
        modelo["metricas_test"]["cobertura_90"], abs=0.001
    )
    elegido = tablas["metricas"].query("elegido == 'Sí'")
    assert len(elegido) == 1
    assert set(powerbi.COLUMNAS) == set(tablas)
    for nombre, columnas in powerbi.COLUMNAS.items():
        assert {c.nombre for c in columnas} <= set(tablas[nombre].columns), nombre


def test_tmdl_de_una_tabla():
    texto = powerbi.tmdl_tabla("predicciones")
    assert texto.startswith("table predicciones\n")
    assert "\t/// Error absoluto medio por hora" in texto
    assert "\tpartition predicciones = m" in texto
    assert '{"prediccion", type number}' in texto
    calendario = powerbi.tmdl_tabla("calendario")
    assert calendario.startswith("table calendario\n\tdataCategory: Time\n")
    assert "\t\tisKey" in calendario and "sortByColumn: dia_semana" in calendario


def test_proyecto_completo(tmp_path):
    ajustes = tmp_path / f"{powerbi.NOMBRE}.Report" / ".pbi" / "localSettings.json"
    ajustes.parent.mkdir(parents=True)
    ajustes.write_text("{}")
    viejo = tmp_path / f"{powerbi.NOMBRE}.Report" / "sobra.json"
    viejo.write_text("{}")

    powerbi.escribir_proyecto(tmp_path)

    assert ajustes.exists()  # la configuración local de Desktop se respeta
    assert not viejo.exists()  # lo demás se regenera
    modelo = tmp_path / f"{powerbi.NOMBRE}.SemanticModel" / "definition"
    assert {p.stem for p in (modelo / "tables").glob("*.tmdl")} == set(powerbi.COLUMNAS)
    assert powerbi.ORIGEN_GITHUB in (modelo / "expressions.tmdl").read_text("utf-8")
    relaciones = (modelo / "relationships.tmdl").read_text("utf-8")
    assert relaciones.count("relationship ") == len(powerbi.RELACIONES)

    paginas = tmp_path / f"{powerbi.NOMBRE}.Report" / "definition" / "pages"
    orden = json.loads((paginas / "pages.json").read_text("utf-8"))["pageOrder"]
    assert orden == ["mercado", "dia_tipo", "modelo", "estrategias"]
    visuales = list(paginas.glob("*/visuals/*/visual.json"))
    assert len(visuales) == sum(len(v) for _, _, v in powerbi.paginas())
    medidas = {m.nombre for lista in powerbi.MEDIDAS.values() for m in lista}
    columnas = {(t, c.nombre) for t, cs in powerbi.COLUMNAS.items() for c in cs}
    for ruta in visuales:
        visual = json.loads(ruta.read_text("utf-8"))
        assert visual["name"] == ruta.parent.name
        for rol in visual["visual"]["query"]["queryState"].values():
            for p in rol["projections"]:
                if "Measure" in p["field"]:
                    assert p["field"]["Measure"]["Property"] in medidas
                else:
                    campo = p["field"]["Column"]
                    entidad = campo["Expression"]["SourceRef"]["Entity"]
                    assert (entidad, campo["Property"]) in columnas


def test_main_solo_regenera_el_proyecto_si_se_pide(rutas):
    guardado = rutas / f"{powerbi.NOMBRE}.Report" / "guardado_en_desktop.json"
    guardado.parent.mkdir(parents=True)
    guardado.write_text("{}")

    # Por defecto (la actualización mensual) solo se renuevan los CSV.
    powerbi.main([])
    assert {p.stem for p in (rutas / "datos").glob("*.csv")} == set(powerbi.COLUMNAS)
    assert guardado.exists()
    assert not (rutas / f"{powerbi.NOMBRE}.pbip").exists()

    powerbi.main(["--proyecto"])
    assert (rutas / f"{powerbi.NOMBRE}.pbip").exists()
    assert not guardado.exists()
