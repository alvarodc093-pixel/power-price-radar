"""Modelo del precio horario del día siguiente.

Método:
    1. Partición por fechas: train hasta el 30-6-2025, calibración el segundo
       semestre de 2025 y test todo 2026. El test es un año que el modelo no
       ha visto, con su invierno eólico y su primavera solar.
    2. El candidato se elige con validación cruzada temporal dentro del
       train; el test solo se usa una vez, para el informe final.
    3. Calibración y test se recorren mes a mes («walk-forward»): cada mes se
       predice con un modelo entrenado con todo lo anterior a ese mes. Es
       exactamente lo que ocurre en producción, donde el workflow mensual
       reentrena con los datos nuevos. Un modelo congelado en junio de 2025
       no podría seguir la subida del gas del segundo semestre de 2026.
    4. El intervalo del 90 % es conformal y distinto para cada hora: el
       cuantil de los errores absolutos de esa hora en la calibración. A
       mediodía, cuando el sol puede hundir el precio a cero, el error es
       mucho mayor que de madrugada. Para la previsión diaria el mismo
       cálculo se repite con los errores de los últimos seis meses.

Los modelos aprenden la variación respecto al precio de hoy a esa hora, no
el precio absoluto: así no necesitan extrapolar cuando el nivel de precios
sale del rango del entrenamiento (los árboles no saben hacerlo), y se
concentran en lo que cambia de un día a otro (viento, sol, calendario).
El error se mide en €/MWh (MAE), la unidad en la que se compra la energía.

Candidatos:
    - «Igual que hoy»: el precio de mañana a cada hora es el de hoy a esa hora.
      Es lo que hace cualquiera que mira la web de OMIE.
    - «Igual que hace una semana»: recoge el ciclo laborable / fin de semana.
    - Ridge: lineal con la hora como categoría.
    - Gradient boosting (HistGradientBoosting): árboles que combinan precio
      de hoy, gas, viento, sol, demanda y calendario.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, RegressorMixin, clone
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

CALIB_DESDE = "2025-07-01"
TEST_DESDE = "2026-01-01"
CONFIANZA = 0.9
PLIEGUES_CV = 4
# El intervalo de la previsión diaria se recalibra con los errores fuera de
# muestra de los últimos meses: la volatilidad cambia más deprisa que el año.
VENTANA_INTERVALO_DIAS = 183
SEMILLA = 42

VARIABLES = [
    # precios conocidos
    "precio_1d",
    "precio_7d",
    "precio_medio_1d",
    "precio_min_1d",
    "precio_max_1d",
    # sistema el día anterior a hoy
    "demanda_2d",
    "demanda_gwh_2d",
    "precio_gas_2d",
    "nuclear_gwh_2d",
    "hidraulica_gwh_2d",
    "eolica_gwh_2d",
    "solar_fv_gwh_2d",
    "ciclo_combinado_gwh_2d",
    # tiempo previsto para mañana y para hoy
    "viento",
    "radiacion",
    "temperatura",
    "temperatura_desvio",
    "viento_1d",
    "radiacion_1d",
    "viento_dia",
    "radiacion_dia",
    "temperatura_dia",
    # calendario
    "hora",
    "dia_semana",
    "mes",
    "festivo",
    "sabado",
    "festivo_1d",
]

# Nombres para la app, el README y el panel.
ETIQUETAS = {
    "precio_1d": "Precio de hoy a esa hora",
    "precio_7d": "Precio de hace una semana a esa hora",
    "precio_medio_1d": "Precio medio de hoy",
    "precio_min_1d": "Precio mínimo de hoy",
    "precio_max_1d": "Precio máximo de hoy",
    "demanda_2d": "Demanda de ayer a esa hora",
    "demanda_gwh_2d": "Demanda total de ayer",
    "precio_gas_2d": "Precio del gas (MIBGAS)",
    "nuclear_gwh_2d": "Nuclear de ayer",
    "hidraulica_gwh_2d": "Hidráulica de ayer",
    "eolica_gwh_2d": "Eólica de ayer",
    "solar_fv_gwh_2d": "Solar fotovoltaica de ayer",
    "ciclo_combinado_gwh_2d": "Ciclos combinados de ayer",
    "viento": "Viento previsto a esa hora",
    "radiacion": "Radiación solar prevista a esa hora",
    "temperatura": "Temperatura prevista a esa hora",
    "temperatura_desvio": "Distancia de la temperatura a 18 °C",
    "viento_1d": "Viento de hoy a esa hora",
    "radiacion_1d": "Radiación de hoy a esa hora",
    "viento_dia": "Viento medio previsto mañana",
    "radiacion_dia": "Radiación media prevista mañana",
    "temperatura_dia": "Temperatura media prevista mañana",
    "hora": "Hora del día",
    "dia_semana": "Día de la semana",
    "mes": "Mes",
    "festivo": "Festivo o domingo",
    "sabado": "Sábado",
    "festivo_1d": "Hoy es festivo o domingo",
}


def particion(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    ordenado = df.sort_values(["fecha", "hora"]).reset_index(drop=True)
    train = ordenado[ordenado["fecha"] < CALIB_DESDE]
    calib = ordenado[
        (ordenado["fecha"] >= CALIB_DESDE) & (ordenado["fecha"] < TEST_DESDE)
    ]
    test = ordenado[ordenado["fecha"] >= TEST_DESDE]
    return (
        train.reset_index(drop=True),
        calib.reset_index(drop=True),
        test.reset_index(drop=True),
    )


# --- candidatos -------------------------------------------------------------


class Persistencia(BaseEstimator, RegressorMixin):
    """Baseline: el precio de mañana es el de una columna conocida (hoy o hace 7 días)."""

    def __init__(self, columna: str) -> None:
        self.columna = columna

    def fit(self, x: pd.DataFrame, y: np.ndarray) -> Persistencia:
        self.respaldo_ = float(np.median(y))
        return self

    def predict(self, x: pd.DataFrame) -> np.ndarray:
        return x[self.columna].fillna(self.respaldo_).to_numpy(dtype=float)


class SobreHoy(BaseEstimator, RegressorMixin):
    """Aprende `precio − precio de hoy` y lo devuelve sumado al precio de hoy.

    Si falta el precio de hoy (no ocurre en producción: la subasta de hoy ya
    está publicada) se usa la mediana del entrenamiento como referencia.
    """

    referencia = "precio_1d"

    def __init__(self, estimador: BaseEstimator) -> None:
        self.estimador = estimador

    def _ref(self, x: pd.DataFrame) -> np.ndarray:
        return x[self.referencia].fillna(self.respaldo_).to_numpy(dtype=float)

    def fit(self, x: pd.DataFrame, y: np.ndarray) -> SobreHoy:
        self.respaldo_ = float(np.median(y))
        self.estimador_ = clone(self.estimador).fit(x, np.asarray(y) - self._ref(x))
        return self

    def predict(self, x: pd.DataFrame) -> np.ndarray:
        return self._ref(x) + self.estimador_.predict(x)


def _ridge() -> Pipeline:
    numericas = [v for v in VARIABLES if v != "hora"]
    pre = ColumnTransformer(
        [
            (
                "num",
                Pipeline(
                    [
                        ("imputar", SimpleImputer(strategy="median")),
                        ("escalar", StandardScaler()),
                    ]
                ),
                numericas,
            ),
            (
                "hora",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                ["hora"],
            ),
        ]
    )
    return Pipeline([("pre", pre), ("modelo", Ridge(alpha=1.0))])


def _boosting() -> HistGradientBoostingRegressor:
    # Trabaja con los NaN directamente (cada nodo decide a qué lado van), así
    # que no necesita imputación y la app puede repetir la predicción tal cual.
    return HistGradientBoostingRegressor(
        loss="absolute_error",
        max_iter=600,
        learning_rate=0.05,
        max_leaf_nodes=31,
        min_samples_leaf=40,
        l2_regularization=1.0,
        early_stopping=False,
        random_state=SEMILLA,
    )


def candidatos() -> dict[str, BaseEstimator]:
    return {
        "igual_que_hoy": Persistencia("precio_1d"),
        "igual_que_hace_7_dias": Persistencia("precio_7d"),
        "ridge": SobreHoy(_ridge()),
        "gradient_boosting": SobreHoy(_boosting()),
    }


NOMBRES = {
    "igual_que_hoy": "Igual que hoy",
    "igual_que_hace_7_dias": "Igual que hace una semana",
    "ridge": "Ridge",
    "gradient_boosting": "Gradient boosting",
}


# --- evaluación -------------------------------------------------------------


def metricas(y_real: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    y_real, y_pred = np.asarray(y_real, float), np.asarray(y_pred, float)
    error = y_pred - y_real
    return {
        "mae": round(float(np.abs(error).mean()), 2),
        "rmse": round(float(np.sqrt((error**2).mean())), 2),
        "sesgo": round(float(error.mean()), 2),
        "mediana_error_abs": round(float(np.median(np.abs(error))), 2),
        "correlacion": round(float(np.corrcoef(y_real, y_pred)[0, 1]), 4),
    }


def validacion_cruzada(
    modelos: dict[str, BaseEstimator], x: pd.DataFrame, y: np.ndarray
) -> pd.DataFrame:
    """MAE por pliegue temporal (cada pliegue predice días posteriores al train)."""
    filas = []
    for pliegue, (i_tr, i_va) in enumerate(TimeSeriesSplit(PLIEGUES_CV).split(x)):
        for nombre, modelo in modelos.items():
            ajustado = clone(modelo).fit(x.iloc[i_tr], y[i_tr])
            mae = mean_absolute_error(y[i_va], ajustado.predict(x.iloc[i_va]))
            filas.append({"pliegue": pliegue, "modelo": nombre, "mae": round(mae, 3)})
    return pd.DataFrame(filas)


def mes_a_mes(
    df: pd.DataFrame, desde: str, hasta: str | None, modelo: BaseEstimator
) -> np.ndarray:
    """Predicciones «walk-forward»: cada mes con lo aprendido hasta el mes anterior."""
    ordenado = df.sort_values(["fecha", "hora"]).reset_index(drop=True)
    tramo = (ordenado["fecha"] >= desde) & (
        True if hasta is None else ordenado["fecha"] < hasta
    )
    pred = np.full(int(tramo.sum()), np.nan)
    meses = ordenado.loc[tramo, "fecha"].str[:7].to_numpy()
    for mes in np.unique(meses):
        historia = ordenado[ordenado["fecha"] < f"{mes}-01"]
        ajustado = clone(modelo).fit(
            historia[VARIABLES], historia["precio"].to_numpy(float)
        )
        bloque = ordenado.loc[tramo][meses == mes]
        pred[meses == mes] = ajustado.predict(bloque[VARIABLES])
    return pred


def cuantil_conformal(residuos: np.ndarray, confianza: float = CONFIANZA) -> float:
    """k-ésimo error absoluto más pequeño, con k = ⌈(n + 1)·confianza⌉.

    Es la corrección de muestra finita del conformal partido: garantiza la
    cobertura pedida aunque el bloque de calibración sea pequeño.
    """
    ordenados = np.sort(np.abs(residuos))
    k = min(len(ordenados), int(np.ceil((len(ordenados) + 1) * confianza)))
    return float(ordenados[k - 1])


def cuantiles_por_hora(horas: np.ndarray, residuos: np.ndarray) -> list[float]:
    """Un cuantil conformal por hora local (0-23)."""
    return [
        round(cuantil_conformal(residuos[horas == h]), 2)
        if (horas == h).any()
        else round(cuantil_conformal(residuos), 2)
        for h in range(24)
    ]


def importancias(
    modelo: BaseEstimator, x: pd.DataFrame, y: np.ndarray, muestra: int = 4000
) -> pd.DataFrame:
    """Cuánto sube el MAE al desordenar cada variable (permutación, en test)."""
    if len(x) > muestra:
        indices = np.random.default_rng(SEMILLA).choice(len(x), muestra, replace=False)
        x, y = x.iloc[indices], y[indices]
    resultado = permutation_importance(
        modelo,
        x,
        y,
        scoring="neg_mean_absolute_error",
        n_repeats=3,
        random_state=SEMILLA,
    )
    return (
        pd.DataFrame(
            {
                "variable": x.columns,
                "etiqueta": [ETIQUETAS.get(c, c) for c in x.columns],
                "aumento_mae": resultado.importances_mean.round(3),
            }
        )
        .sort_values("aumento_mae", ascending=False)
        .reset_index(drop=True)
    )


@dataclass
class Resultado:
    nombre: str
    modelo: BaseEstimator
    cv: pd.DataFrame
    q90_hora: list[float]
    q90_produccion: list[float]
    test: dict[str, Any]
    test_candidatos: dict[str, dict[str, float]]
    predicciones: pd.DataFrame
    importancias: pd.DataFrame
    tamanos: dict[str, int]
    periodos: dict[str, list[str]]


def entrenar(df: pd.DataFrame, con_importancias: bool = True) -> Resultado:
    """Elige por CV temporal, calibra el intervalo por hora y evalúa en test."""
    train, calib, test = particion(df)
    x_tr, x_ca, x_te = (p[VARIABLES] for p in (train, calib, test))
    y_tr, y_ca, y_te = (p["precio"].to_numpy(float) for p in (train, calib, test))

    modelos = candidatos()
    cv = validacion_cruzada(modelos, x_tr, y_tr)
    nombre = cv.groupby("modelo")["mae"].mean().idxmin()

    # Cada candidato se evalúa como funcionaría en producción: reentrenado
    # cada mes con todo lo anterior.
    pred_ca = mes_a_mes(df, CALIB_DESDE, TEST_DESDE, modelos[nombre])
    q90 = cuantiles_por_hora(calib["hora"].to_numpy(), y_ca - pred_ca)
    pred_todos = {n: mes_a_mes(df, TEST_DESDE, None, m) for n, m in modelos.items()}

    pred_te = pred_todos[nombre]
    ancho = np.asarray(q90)[test["hora"].to_numpy()]
    test_m: dict[str, Any] = metricas(y_te, pred_te)
    inferior, superior = (pred_te - ancho).round(2), (pred_te + ancho).round(2)
    test_m["cobertura_90"] = round(
        float(((y_te >= inferior) & (y_te <= superior)).mean()), 4
    )
    test_m["mejora_vs_hoy"] = round(
        1 - test_m["mae"] / mean_absolute_error(y_te, x_te["precio_1d"].fillna(0)), 4
    )

    predicciones = test[["fecha", "hora", "precio"]].copy()
    predicciones["prediccion"] = pred_te.round(2)
    predicciones["inferior"] = inferior
    predicciones["superior"] = superior
    for n, p in pred_todos.items():
        if n != nombre:
            predicciones[f"pred_{n}"] = p.round(2)

    ultimo = pd.Timestamp(test["fecha"].max())
    desde = (ultimo - pd.Timedelta(days=VENTANA_INTERVALO_DIAS)).strftime("%Y-%m-%d")
    recientes = (test["fecha"] > desde).to_numpy()

    # Modelo con el que empezó el test, para medir importancias fuera de muestra.
    elegido = clone(modelos[nombre]).fit(
        pd.concat([x_tr, x_ca]), np.concatenate([y_tr, y_ca])
    )

    return Resultado(
        nombre=nombre,
        modelo=elegido,
        cv=cv,
        q90_hora=q90,
        q90_produccion=cuantiles_por_hora(
            test["hora"].to_numpy()[recientes], (y_te - pred_te)[recientes]
        ),
        test=test_m,
        test_candidatos={n: metricas(y_te, p) for n, p in pred_todos.items()},
        predicciones=predicciones,
        importancias=importancias(elegido, x_te, y_te)
        if con_importancias
        else pd.DataFrame(),
        tamanos={"train": len(train), "calibracion": len(calib), "test": len(test)},
        periodos={
            p: [d["fecha"].min(), d["fecha"].max()]
            for p, d in (("train", train), ("calibracion", calib), ("test", test))
        },
    )


def modelo_produccion(df: pd.DataFrame, nombre: str) -> BaseEstimator:
    """El candidato elegido, reentrenado con todos los días disponibles.

    Para la previsión diaria interesa aprender también del último año; el
    ancho del intervalo se mantiene el medido fuera de muestra.
    """
    return clone(candidatos()[nombre]).fit(df[VARIABLES], df["precio"].to_numpy(float))


# --- exportación para la app ---------------------------------------------------


def a_json(modelo: BaseEstimator, q90_hora: list[float]) -> dict[str, Any]:
    """Modelo serializado para evaluarlo en TypeScript sin dependencias.

    Si el modelo aprende la variación sobre hoy, `relativo_a` dice qué
    columna hay que sumar a la salida. Del gradient boosting se guardan los árboles como listas paralelas
    (variable, umbral, hijos, valor y a qué lado van los NaN); de Ridge, los
    coeficientes con la imputación, el escalado y el one-hot de la hora; de
    las persistencias, la columna que copian.
    """
    base: dict[str, Any] = {"variables": VARIABLES, "q90_hora": q90_hora}
    if isinstance(modelo, SobreHoy):
        return a_json(modelo.estimador_, q90_hora) | {
            "relativo_a": modelo.referencia,
            "respaldo_ref": modelo.respaldo_,
        }
    if isinstance(modelo, Persistencia):
        return base | {
            "tipo": "persistencia",
            "columna": modelo.columna,
            "respaldo": modelo.respaldo_,
        }
    if isinstance(modelo, HistGradientBoostingRegressor):
        arboles = []
        for iteracion in modelo._predictors:
            nodos = iteracion[0].nodes
            hoja = nodos["is_leaf"].astype(bool)
            arboles.append(
                {
                    "variable": nodos["feature_idx"].astype(int).tolist(),
                    "umbral": nodos["num_threshold"].round(6).tolist(),
                    "nan_izq": nodos["missing_go_to_left"].astype(int).tolist(),
                    "izq": np.where(hoja, -1, nodos["left"].astype(int)).tolist(),
                    "der": np.where(hoja, -1, nodos["right"].astype(int)).tolist(),
                    "valor": nodos["value"].round(6).tolist(),
                }
            )
        inicial = float(np.ravel(modelo._baseline_prediction)[0])
        return base | {
            "tipo": "gradient_boosting",
            "inicial": inicial,
            "arboles": arboles,
        }
    if isinstance(modelo, Pipeline):
        pre = modelo.named_steps["pre"]
        num = pre.named_transformers_["num"]
        columnas_num = [v for v in VARIABLES if v != "hora"]
        horas = pre.named_transformers_["hora"].categories_[0].astype(int).tolist()
        ridge = modelo.named_steps["modelo"]
        return base | {
            "tipo": "ridge",
            "numericas": columnas_num,
            "medianas": num.named_steps["imputar"].statistics_.round(6).tolist(),
            "medias": num.named_steps["escalar"].mean_.round(6).tolist(),
            "escalas": num.named_steps["escalar"].scale_.round(6).tolist(),
            "horas": horas,
            "coef": ridge.coef_.round(8).tolist(),
            "intercepto": float(ridge.intercept_),
        }
    raise TypeError(f"Modelo sin exportación: {type(modelo).__name__}")


def predecir_json(m: dict[str, Any], fila: dict[str, float | None]) -> float:
    """Evalúa el JSON de `a_json` igual que lo hará la app (para los tests)."""

    def valor(col: str) -> float:
        v = fila.get(col)
        return float("nan") if v is None else float(v)

    if "relativo_a" in m:
        ref = valor(m["relativo_a"])
        base = {k: v for k, v in m.items() if k != "relativo_a"}
        return (m["respaldo_ref"] if np.isnan(ref) else ref) + predecir_json(base, fila)
    if m["tipo"] == "persistencia":
        v = valor(m["columna"])
        return m["respaldo"] if np.isnan(v) else v
    if m["tipo"] == "ridge":
        x = []
        for i, col in enumerate(m["numericas"]):
            v = valor(col)
            v = m["medianas"][i] if np.isnan(v) else v
            x.append((v - m["medias"][i]) / m["escalas"][i])
        x += [1.0 if valor("hora") == h else 0.0 for h in m["horas"]]
        return float(np.dot(x, m["coef"]) + m["intercepto"])
    x = [valor(c) for c in m["variables"]]
    total = m["inicial"]
    for a in m["arboles"]:
        nodo = 0
        while a["izq"][nodo] != -1:
            v = x[a["variable"][nodo]]
            if np.isnan(v):
                izquierda = bool(a["nan_izq"][nodo])
            else:
                izquierda = v <= a["umbral"][nodo]
            nodo = a["izq"][nodo] if izquierda else a["der"][nodo]
        total += a["valor"][nodo]
    return float(total)
