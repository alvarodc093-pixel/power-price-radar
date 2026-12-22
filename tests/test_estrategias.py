"""Consumo flexible y batería con la previsión, los precios de hoy y la real."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from radar import estrategias


def test_mejor_bloque_y_ciclo() -> None:
    senal = np.array([5, 4, 1, 1, 1, 1, 9, 9, 9, 9, 3, 3], dtype=float)
    assert estrategias.mejor_bloque(senal, 4) == 2
    carga, descarga, margen = estrategias.mejor_ciclo(senal, 4, rendimiento=1.0)
    assert (carga, descarga) == (2, 6) and margen == 32


def _prediccion_dia(fecha: str, real: np.ndarray, pred: np.ndarray, hoy: np.ndarray):
    return pd.DataFrame(
        {
            "fecha": fecha,
            "hora": range(24),
            "precio": real,
            "prediccion": pred,
            "precio_1d": hoy,
        }
    )


def test_simular_y_resumir() -> None:
    real = np.full(24, 100.0)
    real[13:17] = 10  # el sol hunde el precio a mediodía
    real[19:23] = 200  # y la punta de la tarde lo dispara
    plana = np.full(24, 100.0)
    pred = pd.concat(
        [
            _prediccion_dia("2026-01-01", real, real + 1, plana),
            _prediccion_dia("2026-01-02", real, real + 1, plana),
            # 23 horas (cambio de hora): se descarta.
            _prediccion_dia("2026-03-29", real, real, plana).iloc[:23],
        ]
    )
    dias = estrategias.simular(pred)
    assert len(dias) == 2
    fila = dias.iloc[0]
    assert fila["consumo_radar"] == fila["consumo_perfecta"] == 10
    assert fila["consumo_fijo"] == 100
    assert fila["bateria_radar"] == pytest.approx(200 * 4 * 0.88 - 10 * 4)

    cifras = estrategias.resumen(dias)
    assert cifras["captura_consumo"]["radar"] == 1
    assert cifras["captura_bateria"]["radar"] == 1
    assert cifras["acierto_hora_bloque"] == 1
    assert cifras["ahorro_anual_eur_por_mw"]["radar"] == round(90 * 4 * 365)


def test_bateria_no_opera_sin_margen_previsto() -> None:
    real = np.arange(24, dtype=float)
    plana = np.full(24, 50.0)
    dias = estrategias.simular(_prediccion_dia("2026-01-01", real, plana, plana))
    assert dias.iloc[0]["bateria_radar"] == 0
