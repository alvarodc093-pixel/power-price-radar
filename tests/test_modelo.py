"""Partición, candidatos, intervalo conformal y exportación del modelo."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from radar import modelo
from radar import preparacion as prep
from tests.conftest import raw_sintetico


@pytest.fixture(scope="module")
def dataset() -> pd.DataFrame:
    # Del 1-1-2025 a marzo de 2026: hay train, calibración y test.
    return prep.preparar(raw_sintetico(dias=440))["dataset"]


@pytest.fixture(scope="module")
def resultado(dataset) -> modelo.Resultado:
    return modelo.entrenar(dataset)


def test_particion_por_fechas(dataset) -> None:
    train, calib, test = modelo.particion(dataset)
    assert train["fecha"].max() < modelo.CALIB_DESDE <= calib["fecha"].min()
    assert calib["fecha"].max() < modelo.TEST_DESDE <= test["fecha"].min()
    assert len(train) + len(calib) + len(test) == len(dataset)


def test_el_boosting_mejora_la_persistencia(resultado) -> None:
    # El precio sintético depende del viento y el sol de mañana: copiar el de
    # hoy no puede acertar y el modelo con la previsión sí.
    assert resultado.nombre in ("gradient_boosting", "ridge")
    mae = {n: m["mae"] for n, m in resultado.test_candidatos.items()}
    assert mae[resultado.nombre] < 0.6 * mae["igual_que_hoy"]
    assert resultado.test["mejora_vs_hoy"] > 0.4


def test_intervalo_por_hora_cubre_el_90(resultado) -> None:
    assert len(resultado.q90_hora) == 24
    assert len(resultado.q90_produccion) == 24
    assert 0.8 <= resultado.test["cobertura_90"] <= 1


def test_predicciones_y_tamanos(resultado) -> None:
    pred = resultado.predicciones
    assert (pred["inferior"] <= pred["prediccion"]).all()
    assert (pred["prediccion"] <= pred["superior"]).all()
    assert {"pred_igual_que_hoy", "pred_ridge"} & set(pred.columns)
    assert resultado.tamanos["test"] == len(pred)
    assert resultado.periodos["test"][0] >= modelo.TEST_DESDE


def test_importancias_destacan_el_viento(resultado) -> None:
    primeras = resultado.importancias["variable"].head(5).tolist()
    assert "viento" in primeras
    assert resultado.importancias["etiqueta"].notna().all()


def test_cuantil_conformal_corrige_la_muestra_finita() -> None:
    residuos = np.arange(1, 11, dtype=float)
    # k = ⌈11 · 0,9⌉ = 10: el mayor de los diez.
    assert modelo.cuantil_conformal(residuos) == 10
    assert modelo.cuantil_conformal(-residuos) == 10


def test_cuantiles_por_hora_sin_datos_usa_el_global() -> None:
    horas = np.array([0, 0, 1, 1])
    q = modelo.cuantiles_por_hora(horas, np.array([1.0, 2.0, 3.0, 4.0]))
    assert q[0] == 2 and q[1] == 4 and q[5] == 4


def test_persistencia_rellena_los_huecos() -> None:
    x = pd.DataFrame({"precio_1d": [10.0, np.nan]})
    p = modelo.Persistencia("precio_1d").fit(x, np.array([4.0, 6.0]))
    assert p.predict(x).tolist() == [10.0, 5.0]


@pytest.mark.parametrize("nombre", list(modelo.candidatos()))
def test_el_json_reproduce_cada_candidato(dataset, nombre) -> None:
    train, _, test = modelo.particion(dataset)
    ajustado = modelo.candidatos()[nombre]
    if nombre == "gradient_boosting":
        ajustado.set_params(estimador__max_iter=60)
    ajustado.fit(train[modelo.VARIABLES], train["precio"].to_numpy())
    exportado = modelo.a_json(ajustado, [1.0] * 24)
    muestra = test[modelo.VARIABLES].head(50).copy()
    muestra.iloc[0, 0] = np.nan  # un hueco: va por la rama de los NaN
    esperado = ajustado.predict(muestra)
    filas = muestra.astype(object).where(muestra.notna(), None).to_dict("records")
    obtenido = [modelo.predecir_json(exportado, f) for f in filas]
    assert obtenido == pytest.approx(esperado, abs=1e-3)


def test_sobre_hoy_suma_la_variacion() -> None:
    x = pd.DataFrame({"precio_1d": [10.0, 20.0, np.nan], "hora": [0, 1, 2]})
    y = np.array([15.0, 25.0, 30.0])
    m = modelo.SobreHoy(modelo.Persistencia("hora")).fit(x.head(2), y[:2])
    # La variación «aprendida» es la columna hora: se comprueba la suma.
    assert m.predict(x.head(2)).tolist() == [10.0, 21.0]
    assert m.predict(x)[2] == pytest.approx(m.respaldo_ + 2)


def test_mes_a_mes_no_mira_al_futuro(dataset) -> None:
    class Media(modelo.Persistencia):
        def fit(self, x, y):
            self.media_ = float(np.mean(y))
            return self

        def predict(self, x):
            return np.full(len(x), self.media_)

    pred = modelo.mes_a_mes(dataset, modelo.TEST_DESDE, None, Media("precio_1d"))
    test = modelo.particion(dataset)[2]
    assert len(pred) == len(test) and not np.isnan(pred).any()
    enero = test["fecha"].str[:7] == test["fecha"].min()[:7]
    previo = dataset[dataset["fecha"] < modelo.TEST_DESDE]["precio"].mean()
    assert pred[enero.to_numpy()][0] == pytest.approx(previo)


def test_a_json_rechaza_otros_modelos() -> None:
    with pytest.raises(TypeError):
        modelo.a_json(object(), [])


def test_modelo_produccion_usa_todo(dataset) -> None:
    ajustado = modelo.modelo_produccion(dataset, "igual_que_hoy")
    assert ajustado.predict(dataset[modelo.VARIABLES]).shape == (len(dataset),)
