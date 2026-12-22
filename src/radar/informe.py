"""Resumen en Markdown de los datos y las métricas exportados en app/data.

Lo usa el workflow de actualización mensual como cuerpo del Pull Request,
para revisar las cifras antes de aceptar el modelo reentrenado.

Uso:
    python -m radar.informe > resumen.md
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from radar import config


def _leer(carpeta: Path, nombre: str) -> dict[str, Any]:
    return json.loads((carpeta / nombre).read_text(encoding="utf-8"))


def _num(valor: float, cifras: int = 2) -> str:
    return f"{valor:,.{cifras}f}".replace(",", " ").replace(".", ",")


def _pct(valor: float) -> str:
    return f"{_num(valor * 100, 1)} %"


def resumen(carpeta: Path) -> str:
    modelo = _leer(carpeta, "modelo.json")
    mercado = _leer(carpeta, "mercado.json")
    test = modelo["metricas_test"]
    e = mercado["estrategias"]
    ultimo = mercado["por_anio"][-1]
    lineas = [
        f"Datos generados el {modelo['generado_en']} · del {mercado['rango']['desde']} "
        f"al {mercado['rango']['hasta']}.",
        "",
        f"- **{ultimo['anio']}:** precio medio de {_num(ultimo['precio_medio'])} €/MWh, "
        f"{ultimo['horas_cero']} horas a cero o menos "
        f"({_pct(ultimo['pct_horas_cero'] / 100)}), gas a "
        f"{_num(ultimo['gas_medio'])} €/MWh.",
        f"- **Modelo elegido:** {modelo['nombres'][modelo['elegido']]}, entrenado hasta "
        f"{modelo['entrenado_hasta']}.",
        f"- **Test ({modelo['periodos']['test'][0]} a {modelo['periodos']['test'][1]}):** "
        f"MAE {_num(test['mae'])} €/MWh, reduce el error un "
        f"{_pct(test['mejora_vs_hoy'])} frente a «igual que hoy»; cobertura del margen "
        f"del 90 %: {_pct(test['cobertura_90'])}.",
        f"- **Consumo flexible de {e['horas_bloque']} h:** captura el "
        f"{_pct(e['captura_consumo']['radar'])} del ahorro posible "
        f"(precios de hoy: {_pct(e['captura_consumo']['hoy'])}).",
        f"- **Batería de 1 MW:** {_num(e['bateria_margen_eur']['radar'], 0)} € de margen, "
        f"el {_pct(e['captura_bateria']['radar'])} del máximo.",
        "",
        "| Candidato | MAE test (€/MWh) | RMSE | MAE en CV |",
        "| --- | ---: | ---: | ---: |",
    ]
    for nombre, valores in sorted(
        modelo["candidatos_test"].items(), key=lambda kv: kv[1]["mae"]
    ):
        cv = modelo["cv_mae"].get(nombre, {}).get("mean")
        marca = " (elegido)" if nombre == modelo["elegido"] else ""
        lineas.append(
            f"| {modelo['nombres'][nombre]}{marca} | {_num(valores['mae'])} | "
            f"{_num(valores['rmse'])} | {_num(cv) if cv is not None else '—'} |"
        )
    return "\n".join(lineas) + "\n"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    print(resumen(config.DIR_APP_DATOS), end="")


if __name__ == "__main__":
    main()
