"""Entrena, evalúa y escribe los datos que lee la aplicación (app/data).

- `modelo.json`: el modelo de producción (reentrenado con todos los días)
  serializado para TypeScript, con las métricas del test y la importancia
  de cada variable.
- `mercado.json`: las cifras del análisis exploratorio y de las estrategias.
- `data/processed/predicciones_test.csv`: la previsión de cada hora de 2026
  con el modelo evaluado (entrenado solo hasta junio de 2025).
- `app/tests/casos_dorados.json`: variables y predicciones calculadas aquí,
  para que los tests de la app comprueben que su evaluación da lo mismo.

Uso:
    python -m radar.exportar
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from radar import config, eda, estrategias
from radar import modelo as m

logger = logging.getLogger("radar.exportar")

RUTA_CASOS_DORADOS = config.RAIZ / "app" / "tests" / "casos_dorados.json"
CASOS_DORADOS = 40


def _limpiar(valor: Any) -> Any:
    """Tipos de numpy a tipos de JSON; NaN a null."""
    if isinstance(valor, float | np.floating):
        return None if np.isnan(valor) else float(valor)
    if isinstance(valor, np.integer):
        return int(valor)
    if isinstance(valor, np.bool_):
        return bool(valor)
    if isinstance(valor, dict):
        return {str(k): _limpiar(v) for k, v in valor.items()}
    if isinstance(valor, list | tuple):
        return [_limpiar(v) for v in valor]
    return valor


def escribir_json(ruta: Path, contenido: Any, compacto: bool = False) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(
        _limpiar(contenido),
        ensure_ascii=False,
        indent=None if compacto else 1,
        separators=(",", ":") if compacto else None,
    )
    ruta.write_text(texto, encoding="utf-8")
    logger.info("Escrito %s (%.0f KB)", ruta.name, ruta.stat().st_size / 1024)


def error_por_hora(pred: pd.DataFrame) -> list[dict[str, Any]]:
    tabla = pred.assign(
        error=(pred["prediccion"] - pred["precio"]).abs(),
        error_hoy=(pred["pred_igual_que_hoy"] - pred["precio"]).abs(),
    )
    return (
        tabla.groupby("hora")[["error", "error_hoy"]]
        .mean()
        .round(2)
        .reset_index()
        .to_dict("records")
    )


def error_por_mes(pred: pd.DataFrame) -> list[dict[str, Any]]:
    tabla = pred.assign(
        mes=pred["fecha"].str[:7],
        error=(pred["prediccion"] - pred["precio"]).abs(),
        error_hoy=(pred["pred_igual_que_hoy"] - pred["precio"]).abs(),
    )
    return (
        tabla.groupby("mes")
        .agg(
            error=("error", "mean"),
            error_hoy=("error_hoy", "mean"),
            precio_medio=("precio", "mean"),
        )
        .round(2)
        .reset_index()
        .to_dict("records")
    )


def documento_modelo(
    res: m.Resultado, produccion: Any, dataset: pd.DataFrame
) -> dict[str, Any]:
    cv = res.cv.groupby("modelo")["mae"].agg(["mean", "std"]).round(3)
    return {
        "generado_en": datetime.now(UTC).isoformat(timespec="seconds"),
        "elegido": res.nombre,
        "nombres": m.NOMBRES,
        "etiquetas": m.ETIQUETAS,
        "modelo": m.a_json(produccion, res.q90_produccion),
        "entrenado_hasta": dataset["fecha"].max(),
        "metricas_test": res.test,
        "candidatos_test": res.test_candidatos,
        "cv_mae": cv.to_dict("index"),
        "tamanos": res.tamanos,
        "periodos": res.periodos,
        "importancias": res.importancias.head(15).to_dict("records"),
        "error_por_hora": error_por_hora(res.predicciones),
        "error_por_mes": error_por_mes(res.predicciones),
    }


def casos_dorados(
    produccion: Any, q90: list[float], dataset: pd.DataFrame, n: int = CASOS_DORADOS
) -> list[dict[str, Any]]:
    """Filas variadas del dataset (con algún hueco) y la predicción de Python."""
    muestra = dataset.sample(n, random_state=m.SEMILLA)[m.VARIABLES].copy()
    muestra.iloc[0, muestra.columns.get_loc("precio_7d")] = np.nan
    muestra.iloc[1, muestra.columns.get_loc("viento")] = np.nan
    predicciones = produccion.predict(muestra)
    filas = muestra.astype(object).where(muestra.notna(), None).to_dict("records")
    return [
        {"variables": f, "prediccion": round(float(p), 4)}
        for f, p in zip(filas, predicciones, strict=True)
    ] + [{"q90_hora": q90}]


def documento_mercado(
    horas: pd.DataFrame, dias: pd.DataFrame, cifras_estrategias: dict[str, Any]
) -> dict[str, Any]:
    return eda.hallazgos(horas, dias) | {
        "estrategias": cifras_estrategias,
        "generado_en": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def exportar(raiz: Path = config.RAIZ, con_importancias: bool = True) -> dict[str, Any]:
    procesado = raiz / "data" / "processed"
    horas = pd.read_csv(procesado / "horas.csv", dtype={"fecha": str})
    dias = pd.read_csv(procesado / "dias.csv", dtype={"fecha": str})
    dataset = pd.read_csv(procesado / "dataset.csv", dtype={"fecha": str})

    res = m.entrenar(dataset, con_importancias=con_importancias)
    logger.info(
        "Elegido %s: MAE test %.2f €/MWh (igual que hoy: %.2f)",
        res.nombre,
        res.test["mae"],
        res.test_candidatos["igual_que_hoy"]["mae"],
    )
    produccion = m.modelo_produccion(dataset, res.nombre)

    pred = res.predicciones.merge(
        dataset[["fecha", "hora", "precio_1d"]], on=["fecha", "hora"], how="left"
    )
    pred.to_csv(procesado / "predicciones_test.csv", index=False)
    dias_estrategia = estrategias.simular(pred)
    dias_estrategia.to_csv(procesado / "estrategias_test.csv", index=False)
    cifras = estrategias.resumen(dias_estrategia)

    app = raiz / "app" / "data"
    doc_modelo = documento_modelo(res, produccion, dataset)
    escribir_json(app / "modelo.json", doc_modelo, compacto=True)
    escribir_json(app / "mercado.json", documento_mercado(horas, dias, cifras))
    escribir_json(
        raiz / "app" / "tests" / "casos_dorados.json",
        casos_dorados(produccion, res.q90_produccion, dataset),
    )
    return {"modelo": doc_modelo, "estrategias": cifras}


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    resultado = exportar()
    e = resultado["estrategias"]
    logger.info(
        "Consumo flexible: el radar captura el %.0f %% del ahorro posible "
        "(precios de hoy: %.0f %%)",
        e["captura_consumo"]["radar"] * 100,
        e["captura_consumo"]["hoy"] * 100,
    )


if __name__ == "__main__":
    main()
