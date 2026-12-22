"""Panel de Power BI: tablas en estrella y proyecto .pbip que las lee.

Genera dos cosas:

- `powerbi/datos/`: siete CSV en estrella. `calendario` (con la estación y
  los festivos) y `horas` (con la franja del día) como dimensiones;
  `precios_horarios` (precio, demanda y tiempo de cada hora), `dias` (resumen
  diario con el mix y el gas), `predicciones` (lo que previó el modelo para
  cada hora de 2026 frente al precio real), `metricas` (los candidatos en
  test) y `estrategias` (consumo flexible y batería, día a día) como hechos.
- `powerbi/PowerPriceRadar.*`: el proyecto de Power BI en formato de texto
  (modelo semántico en TMDL e informe en PBIR), que se abre con Power BI
  Desktop desde `PowerPriceRadar.pbip`.

Las consultas leen los CSV de la rama principal del repositorio en GitHub, así
que el informe se actualiza con un clic cuando llegan datos nuevos. El
parámetro `OrigenDatos` admite también una carpeta local.

Si el proyecto se abre y se guarda con Power BI Desktop, Desktop añade sus
propios metadatos. Por eso, sin `--proyecto`, solo se escriben los CSV:
regenerar el proyecto descartaría lo guardado en Desktop.

Uso:
    python -m radar.powerbi              # solo los datos (actualización mensual)
    python -m radar.powerbi --proyecto   # datos y proyecto desde cero
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from radar import config
from radar import modelo as m
from radar.eda import ESTACIONES
from radar.preparacion import festivos

logger = logging.getLogger("radar.powerbi")

DIR_POWERBI = config.RAIZ / "powerbi"
NOMBRE = "PowerPriceRadar"
ORIGEN_GITHUB = (
    "https://raw.githubusercontent.com/alvarodc093-pixel/power-price-radar/"
    "main/powerbi/datos/"
)
DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]


# --- tablas ------------------------------------------------------------------


def franja(hora: int) -> str:
    """Franjas del día según lo que suele marcar el precio en cada una."""
    if hora < 7:
        return "Madrugada (0-6 h)"
    if hora < 10:
        return "Mañana (7-9 h)"
    if hora < 17:
        return "Horas solares (10-16 h)"
    if hora < 23:
        return "Tarde y noche (17-22 h)"
    return "Madrugada (0-6 h)"


def tabla_calendario(dias: pd.DataFrame) -> pd.DataFrame:
    fechas = pd.to_datetime(dias["fecha"]).sort_values()
    rango = pd.date_range(fechas.min(), fechas.max(), freq="D")
    nacionales = festivos(range(rango.min().year, rango.max().year + 1))
    texto = rango.strftime("%Y-%m-%d")
    return pd.DataFrame(
        {
            "fecha": texto,
            "anio": rango.year,
            "mes": rango.strftime("%Y-%m"),
            "trimestre": [f"{f.year} T{f.quarter}" for f in rango],
            "estacion": rango.month.map(ESTACIONES),
            "dia_semana": rango.day_of_week + 1,
            "nombre_dia": [DIAS_SEMANA[d] for d in rango.day_of_week],
            "festivo": ["Sí" if f in nacionales else "No" for f in texto],
        }
    )


def tabla_horas() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "hora": range(24),
            "etiqueta": [f"{h:02d}:00" for h in range(24)],
            "franja": [franja(h) for h in range(24)],
        }
    )


def tabla_precios(horas: pd.DataFrame) -> pd.DataFrame:
    columnas = [
        "fecha",
        "hora",
        "precio_es",
        "precio_pt",
        "demanda",
        "viento",
        "radiacion",
        "temperatura",
    ]
    return horas.dropna(subset=["precio_es"])[columnas].reset_index(drop=True)


def tabla_predicciones(pred: pd.DataFrame) -> pd.DataFrame:
    t = pred[["fecha", "hora", "precio", "prediccion", "inferior", "superior"]].copy()
    t["igual_que_hoy"] = pred["pred_igual_que_hoy"]
    t["error_abs"] = (t["prediccion"] - t["precio"]).abs().round(2)
    t["error_abs_hoy"] = (t["igual_que_hoy"] - t["precio"]).abs().round(2)
    t["dentro_rango"] = t["precio"].between(t["inferior"], t["superior"]).astype(int)
    return t


def tabla_metricas(modelo_json: dict[str, Any]) -> pd.DataFrame:
    filas = []
    for nombre, valores in modelo_json["candidatos_test"].items():
        filas.append(
            {
                "modelo": m.NOMBRES.get(nombre, nombre),
                "elegido": "Sí" if nombre == modelo_json["elegido"] else "No",
                "mae": valores["mae"],
                "rmse": valores["rmse"],
                "cv_mae": modelo_json["cv_mae"].get(nombre, {}).get("mean", np.nan),
            }
        )
    return pd.DataFrame(filas)


def escribir_datos(carpeta: Path) -> dict[str, pd.DataFrame]:
    procesado = config.DIR_PROCESADO
    leer = lambda n: pd.read_csv(procesado / n, dtype={"fecha": str})  # noqa: E731
    dias = leer("dias.csv")
    modelo_json = json.loads((config.DIR_APP_DATOS / "modelo.json").read_text("utf-8"))
    tablas = {
        "calendario": tabla_calendario(dias),
        "horas": tabla_horas(),
        "precios_horarios": tabla_precios(leer("horas.csv")),
        "dias": dias,
        "predicciones": tabla_predicciones(leer("predicciones_test.csv")),
        "metricas": tabla_metricas(modelo_json),
        "estrategias": leer("estrategias_test.csv"),
    }
    carpeta.mkdir(parents=True, exist_ok=True)
    for nombre, tabla in tablas.items():
        tabla.to_csv(carpeta / f"{nombre}.csv", index=False, encoding="utf-8")
        logger.info("Escrito %s.csv (%d filas)", nombre, len(tabla))
    return tablas


# --- modelo semántico (TMDL) -----------------------------------------------


def _id(*partes: str) -> str:
    """Identificador estable: regenerar el proyecto no cambia los lineageTag."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "power-price-radar/" + "/".join(partes)))


@dataclass
class Columna:
    nombre: str
    tipo: str  # int64, double, string, dateTime
    formato: str | None = None
    ordenar_por: str | None = None
    oculta: bool = False
    clave: bool = False  # la clave de la tabla de fechas


@dataclass
class Medida:
    nombre: str
    dax: str
    formato: str
    descripcion: str


M_TIPOS = {
    "int64": "Int64.Type",
    "double": "type number",
    "string": "type text",
    "dateTime": "type date",
}

_D = "double"
_EUR = "#,0.00"

COLUMNAS: dict[str, list[Columna]] = {
    "calendario": [
        Columna("fecha", "dateTime", "dd/mm/yyyy", clave=True),
        Columna("anio", "int64", "0"),
        Columna("mes", "string"),
        Columna("trimestre", "string"),
        Columna("estacion", "string"),
        Columna("dia_semana", "int64", "0", oculta=True),
        Columna("nombre_dia", "string", ordenar_por="dia_semana"),
        Columna("festivo", "string"),
    ],
    "horas": [
        Columna("hora", "int64", "0"),
        Columna("etiqueta", "string", ordenar_por="hora"),
        Columna("franja", "string"),
    ],
    "precios_horarios": [
        Columna("fecha", "dateTime", "dd/mm/yyyy", oculta=True),
        Columna("hora", "int64", "0", oculta=True),
        Columna("precio_es", _D, _EUR),
        Columna("precio_pt", _D, _EUR),
        Columna("demanda", _D, "#,0"),
        Columna("viento", _D, "0.0"),
        Columna("radiacion", _D, "#,0"),
        Columna("temperatura", _D, "0.0"),
    ],
    "dias": [
        Columna("fecha", "dateTime", "dd/mm/yyyy", oculta=True),
        Columna("precio_medio", _D, _EUR),
        Columna("precio_min", _D, _EUR),
        Columna("precio_max", _D, _EUR),
        Columna("horas_cero", "int64", "0"),
        Columna("horas_negativas", "int64", "0"),
        Columna("precio_medio_pt", _D, _EUR),
        Columna("demanda_gwh", _D, "#,0"),
        Columna("nuclear_gwh", _D, "#,0"),
        Columna("hidraulica_gwh", _D, "#,0"),
        Columna("eolica_gwh", _D, "#,0"),
        Columna("solar_fv_gwh", _D, "#,0"),
        Columna("ciclo_combinado_gwh", _D, "#,0"),
        Columna("renovable_pct", _D, "0.0"),
        Columna("precio_gas", _D, _EUR),
    ],
    "predicciones": [
        Columna("fecha", "dateTime", "dd/mm/yyyy", oculta=True),
        Columna("hora", "int64", "0", oculta=True),
        Columna("precio", _D, _EUR),
        Columna("prediccion", _D, _EUR),
        Columna("inferior", _D, _EUR),
        Columna("superior", _D, _EUR),
        Columna("igual_que_hoy", _D, _EUR),
        Columna("error_abs", _D, _EUR),
        Columna("error_abs_hoy", _D, _EUR),
        Columna("dentro_rango", "int64", "0"),
    ],
    "metricas": [
        Columna("modelo", "string"),
        Columna("elegido", "string"),
        Columna("mae", _D, _EUR),
        Columna("rmse", _D, _EUR),
        Columna("cv_mae", _D, _EUR),
    ],
    "estrategias": [
        Columna("fecha", "dateTime", "dd/mm/yyyy", oculta=True),
        Columna("consumo_fijo", _D, _EUR),
        Columna("consumo_radar", _D, _EUR),
        Columna("hora_radar", "int64", "0"),
        Columna("bateria_radar", _D, _EUR),
        Columna("consumo_hoy", _D, _EUR),
        Columna("hora_hoy", "int64", "0"),
        Columna("bateria_hoy", _D, _EUR),
        Columna("consumo_perfecta", _D, _EUR),
        Columna("hora_perfecta", "int64", "0"),
        Columna("bateria_perfecta", _D, _EUR),
    ],
}

_ABS = "AVERAGEX(predicciones, ABS(predicciones[prediccion] - predicciones[precio]))"

MEDIDAS: dict[str, list[Medida]] = {
    "precios_horarios": [
        Medida(
            "Precio medio",
            "AVERAGE(precios_horarios[precio_es])",
            "#,0.00 €",
            "Precio medio del mercado diario en España (€/MWh).",
        ),
        Medida(
            "Horas a cero o menos",
            "CALCULATE(COUNTROWS(precios_horarios), precios_horarios[precio_es] <= 0)",
            "#,0",
            "Horas en las que el precio casó a 0 €/MWh o por debajo.",
        ),
        Medida(
            "% horas a cero",
            "DIVIDE([Horas a cero o menos], COUNTROWS(precios_horarios))",
            "0.0 %",
            "Parte de las horas con precio cero o negativo.",
        ),
        Medida(
            "Diferencia con Portugal",
            "AVERAGE(precios_horarios[precio_es]) - AVERAGE(precios_horarios[precio_pt])",
            "#,0.00 €",
            "Precio medio de España menos el de Portugal: casi siempre cero.",
        ),
    ],
    "dias": [
        Medida(
            "Gas medio",
            "AVERAGE(dias[precio_gas])",
            "#,0.00 €",
            "Precio de referencia medio del gas en MIBGAS (€/MWh).",
        ),
        Medida(
            "% renovable",
            "AVERAGE(dias[renovable_pct]) / 100",
            "0.0 %",
            "Hidráulica, eólica y solar sobre la generación total.",
        ),
        Medida(
            "Diferencial diario medio",
            "AVERAGEX(dias, dias[precio_max] - dias[precio_min])",
            "#,0.00 €",
            "Diferencia media entre la hora más cara y la más barata del día.",
        ),
    ],
    "predicciones": [
        Medida(
            "MAE del modelo",
            _ABS,
            "#,0.00 €",
            "Error absoluto medio por hora de la previsión del día anterior.",
        ),
        Medida(
            "MAE igual que hoy",
            "AVERAGE(predicciones[error_abs_hoy])",
            "#,0.00 €",
            "Error si se supone que mañana el precio será el de hoy.",
        ),
        Medida(
            "Reducción del error",
            "1 - DIVIDE([MAE del modelo], [MAE igual que hoy])",
            "0.0 %",
            "Cuánto error quita el modelo frente a copiar el precio de hoy.",
        ),
        Medida(
            "Cobertura del 90 %",
            "AVERAGE(predicciones[dentro_rango])",
            "0.0 %",
            "Horas cuyo precio real cayó dentro del margen del 90 %.",
        ),
        Medida(
            "Precio previsto",
            "AVERAGE(predicciones[prediccion])",
            "#,0.00 €",
            "Media de la previsión.",
        ),
        Medida(
            "Precio real",
            "AVERAGE(predicciones[precio])",
            "#,0.00 €",
            "Media del precio que casó OMIE.",
        ),
    ],
    "metricas": [
        Medida(
            "MAE en test",
            "AVERAGE(metricas[mae])",
            "#,0.00 €",
            "Error absoluto medio de cada candidato en 2026.",
        ),
    ],
    "estrategias": [
        Medida(
            "Ahorro por MWh con el modelo",
            "AVERAGE(estrategias[consumo_fijo]) - AVERAGE(estrategias[consumo_radar])",
            "#,0.00 €",
            "Lo que se ahorra por MWh al mover un consumo de 4 h con la previsión.",
        ),
        Medida(
            "Ahorro capturado",
            "DIVIDE(AVERAGE(estrategias[consumo_fijo]) - AVERAGE(estrategias[consumo_radar]),"
            " AVERAGE(estrategias[consumo_fijo]) - AVERAGE(estrategias[consumo_perfecta]))",
            "0 %",
            "Parte del ahorro máximo (con previsión perfecta) que consigue el modelo.",
        ),
        Medida(
            "Margen de la batería",
            "SUM(estrategias[bateria_radar])",
            "#,0 €",
            "Margen de una batería de 1 MW y 4 MWh que opera con la previsión.",
        ),
        Medida(
            "Margen capturado",
            "DIVIDE(SUM(estrategias[bateria_radar]), SUM(estrategias[bateria_perfecta]))",
            "0 %",
            "Parte del margen máximo de la batería que consigue el modelo.",
        ),
    ],
}

TABLA_FECHAS = "calendario"

RELACIONES = [
    ("precios_horarios", "fecha", "calendario", "fecha"),
    ("precios_horarios", "hora", "horas", "hora"),
    ("dias", "fecha", "calendario", "fecha"),
    ("predicciones", "fecha", "calendario", "fecha"),
    ("predicciones", "hora", "horas", "hora"),
    ("estrategias", "fecha", "calendario", "fecha"),
]


def _sangrar(texto: str, tabs: int) -> str:
    return "\n".join("\t" * tabs + linea for linea in texto.splitlines())


def consulta_m(tabla: str, columnas: list[Columna]) -> str:
    tipos = ", ".join(f'{{"{c.nombre}", {M_TIPOS[c.tipo]}}}' for c in columnas)
    return "\n".join(
        [
            "let",
            f'    Ruta = OrigenDatos & "{tabla}.csv",',
            '    Contenido = if Text.StartsWith(Ruta, "http") then Web.Contents(Ruta)'
            " else File.Contents(Ruta),",
            '    Origen = Csv.Document(Contenido, [Delimiter = ",", Encoding = 65001,'
            " QuoteStyle = QuoteStyle.Csv]),",
            "    Encabezados = Table.PromoteHeaders(Origen, [PromoteAllScalars = true]),",
            # Cultura fija: los decimales del CSV llevan punto en cualquier equipo.
            f'    Tipos = Table.TransformColumnTypes(Encabezados, {{{tipos}}}, "en-US")',
            "in",
            "    Tipos",
        ]
    )


def tmdl_tabla(tabla: str) -> str:
    lineas = [f"table {tabla}"]
    if tabla == TABLA_FECHAS:
        # Marcada como tabla de fechas: Power BI no crea las suyas automáticas.
        lineas.append("\tdataCategory: Time")
    lineas += [f"\tlineageTag: {_id(tabla)}", ""]
    for medida in MEDIDAS.get(tabla, []):
        dax = medida.dax
        # En TMDL la descripción va como comentario /// encima del objeto.
        lineas.append(f"\t/// {medida.descripcion}")
        if "\n" in dax:
            lineas.append(f"\tmeasure '{medida.nombre}' = ```")
            lineas.append(_sangrar(dax, 3))
            lineas.append("\t\t\t```")
        else:
            lineas.append(f"\tmeasure '{medida.nombre}' = {dax}")
        lineas += [
            f"\t\tformatString: {medida.formato}",
            f"\t\tlineageTag: {_id(tabla, 'medida', medida.nombre)}",
            "",
        ]
    for c in COLUMNAS[tabla]:
        lineas += [f"\tcolumn {c.nombre}", f"\t\tdataType: {c.tipo}"]
        if c.clave:
            lineas.append("\t\tisKey")
        if c.formato:
            lineas.append(f"\t\tformatString: {c.formato}")
        if c.oculta:
            lineas.append("\t\tisHidden")
        lineas += [
            f"\t\tlineageTag: {_id(tabla, c.nombre)}",
            "\t\tsummarizeBy: none",
            f"\t\tsourceColumn: {c.nombre}",
        ]
        if c.ordenar_por:
            lineas.append(f"\t\tsortByColumn: {c.ordenar_por}")
        lineas.append("")
    lineas += [
        f"\tpartition {tabla} = m",
        "\t\tmode: import",
        "\t\tsource =",
        _sangrar(consulta_m(tabla, COLUMNAS[tabla]), 4),
        "",
        "\tannotation PBI_ResultType = Table",
        "",
    ]
    return "\n".join(lineas)


def escribir_modelo(carpeta: Path) -> None:
    definicion = carpeta / "definition"
    (definicion / "tables").mkdir(parents=True, exist_ok=True)
    _json(
        carpeta / "definition.pbism",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/"
            "semanticModel/definitionProperties/1.0.0/schema.json",
            "version": "4.2",
            "settings": {},
        },
    )
    _texto(definicion / "database.tmdl", "database\n\tcompatibilityLevel: 1600\n")
    _texto(
        definicion / "model.tmdl",
        "\n".join(
            [
                "model Model",
                "\tculture: es-ES",
                "\tdefaultPowerBIDataSourceVersion: powerBI_V3",
                "\tsourceQueryCulture: es-ES",
                "\tdataAccessOptions",
                "\t\tlegacyRedirects",
                "\t\treturnErrorValuesAsNull",
                "",
                # Sin tablas de fecha automáticas: ya existe la de calendario.
                "annotation __PBI_TimeIntelligenceEnabled = 0",
                "",
                *(f"ref table {t}" for t in COLUMNAS),
                "",
            ]
        ),
    )
    _texto(
        definicion / "expressions.tmdl",
        f'expression OrigenDatos = "{ORIGEN_GITHUB}" meta [IsParameterQuery = true, '
        'Type = "Text", IsParameterQueryRequired = true]\n'
        f"\tlineageTag: {_id('OrigenDatos')}\n\n"
        "\tannotation PBI_ResultType = Text\n",
    )
    _texto(
        definicion / "relationships.tmdl",
        "\n".join(
            f"relationship {_id('relacion', desde, cd)}\n"
            f"\tfromColumn: {desde}.{cd}\n\ttoColumn: {hasta}.{ch}\n"
            for desde, cd, hasta, ch in RELACIONES
        ),
    )
    for tabla in COLUMNAS:
        _texto(definicion / "tables" / f"{tabla}.tmdl", tmdl_tabla(tabla))


# --- informe (PBIR) ----------------------------------------------------------

ESQUEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition"


def _columna(tabla: str, nombre: str) -> dict[str, Any]:
    return {
        "Column": {"Expression": {"SourceRef": {"Entity": tabla}}, "Property": nombre}
    }


def _medida(tabla: str, nombre: str) -> dict[str, Any]:
    return {
        "Measure": {"Expression": {"SourceRef": {"Entity": tabla}}, "Property": nombre}
    }


def _proyeccion(campo: dict[str, Any]) -> dict[str, Any]:
    clave = next(iter(campo))
    tabla = campo[clave]["Expression"]["SourceRef"]["Entity"]
    nombre = campo[clave]["Property"]
    return {"field": campo, "queryRef": f"{tabla}.{nombre}", "nativeQueryRef": nombre}


def _literal(valor: str) -> dict[str, Any]:
    return {"expr": {"Literal": {"Value": valor}}}


@dataclass
class Visual:
    nombre: str
    tipo: str
    x: int
    y: int
    ancho: int
    alto: int
    roles: dict[str, list[dict[str, Any]]]
    titulo: str
    orden: dict[str, Any] | None = None
    objetos: dict[str, Any] | None = None

    def json(self, z: int) -> dict[str, Any]:
        consulta: dict[str, Any] = {
            "queryState": {
                rol: {"projections": [_proyeccion(c) for c in campos]}
                for rol, campos in self.roles.items()
            }
        }
        if self.orden:
            consulta["sortDefinition"] = {"sort": [self.orden], "isDefaultSort": False}
        visual: dict[str, Any] = {
            "visualType": self.tipo,
            "query": consulta,
            "visualContainerObjects": {
                "title": [
                    {
                        "properties": {
                            "show": _literal("true"),
                            "text": _literal(f"'{self.titulo}'"),
                        }
                    }
                ]
            },
            "drillFilterOtherVisuals": True,
        }
        if self.objetos:
            visual["objects"] = self.objetos
        return {
            "$schema": f"{ESQUEMA}/visualContainer/1.4.0/schema.json",
            "name": self.nombre,
            "position": {
                "x": self.x,
                "y": self.y,
                "z": z,
                "width": self.ancho,
                "height": self.alto,
                "tabOrder": z,
            },
            "visual": visual,
        }


def _segmentador(nombre: str, x: int, campo: dict[str, Any], titulo: str) -> Visual:
    desplegable = {"data": [{"properties": {"mode": _literal("'Dropdown'")}}]}
    return Visual(
        nombre,
        "slicer",
        x,
        16,
        300,
        64,
        {"Values": [campo]},
        titulo,
        objetos=desplegable,
    )


def _tarjeta(nombre: str, x: int, y: int, campo: dict[str, Any], titulo: str) -> Visual:
    return Visual(nombre, "card", x, y, 290, 120, {"Values": [campo]}, titulo)


def _descendente(campo: dict[str, Any]) -> dict[str, Any]:
    return {"field": campo, "direction": "Descending"}


def _ascendente(campo: dict[str, Any]) -> dict[str, Any]:
    return {"field": campo, "direction": "Ascending"}


def paginas() -> list[tuple[str, str, list[Visual]]]:
    anio = _columna("calendario", "anio")
    estacion = _columna("calendario", "estacion")
    mes = _columna("calendario", "mes")
    hora = _columna("horas", "etiqueta")
    precio = _medida("precios_horarios", "Precio medio")
    return [
        (
            "mercado",
            "Mercado",
            [
                _segmentador("mercado_anio", 16, anio, "Año"),
                _segmentador("mercado_estacion", 332, estacion, "Estación"),
                _tarjeta("mercado_precio", 16, 96, precio, "Precio medio (€/MWh)"),
                _tarjeta(
                    "mercado_ceros",
                    322,
                    96,
                    _medida("precios_horarios", "% horas a cero"),
                    "Horas a cero o menos",
                ),
                _tarjeta(
                    "mercado_gas",
                    628,
                    96,
                    _medida("dias", "Gas medio"),
                    "Gas MIBGAS (€/MWh)",
                ),
                _tarjeta(
                    "mercado_renovable",
                    934,
                    96,
                    _medida("dias", "% renovable"),
                    "Generación renovable",
                ),
                Visual(
                    "mercado_mensual",
                    "lineChart",
                    16,
                    232,
                    1248,
                    236,
                    {"Category": [mes], "Y": [precio, _medida("dias", "Gas medio")]},
                    "Precio de la electricidad y del gas por mes (€/MWh)",
                    orden=_ascendente(mes),
                ),
                Visual(
                    "mercado_ceros_mes",
                    "clusteredColumnChart",
                    16,
                    484,
                    1248,
                    220,
                    {
                        "Category": [mes],
                        "Y": [_medida("precios_horarios", "Horas a cero o menos")],
                    },
                    "Horas a precio cero o negativo por mes",
                    orden=_ascendente(mes),
                ),
            ],
        ),
        (
            "dia_tipo",
            "Día tipo",
            [
                _segmentador("dia_anio", 16, anio, "Año"),
                _segmentador("dia_estacion", 332, estacion, "Estación"),
                _tarjeta(
                    "dia_diferencial",
                    648,
                    16,
                    _medida("dias", "Diferencial diario medio"),
                    "Hora más cara menos la más barata (€/MWh)",
                ),
                Visual(
                    "dia_perfil",
                    "lineChart",
                    16,
                    152,
                    1248,
                    320,
                    {"Category": [hora], "Y": [precio]},
                    "Precio medio por hora del día: la «curva de pato» de la solar",
                    orden=_ascendente(hora),
                ),
                Visual(
                    "dia_semana",
                    "clusteredColumnChart",
                    16,
                    488,
                    616,
                    216,
                    {"Category": [_columna("calendario", "nombre_dia")], "Y": [precio]},
                    "Precio medio por día de la semana",
                    orden=_ascendente(_columna("calendario", "nombre_dia")),
                ),
                Visual(
                    "dia_franja",
                    "clusteredBarChart",
                    648,
                    488,
                    616,
                    216,
                    {"Category": [_columna("horas", "franja")], "Y": [precio]},
                    "Precio medio por franja",
                    orden=_descendente(precio),
                ),
            ],
        ),
        (
            "modelo",
            "Calidad de la previsión",
            [
                _segmentador("modelo_mes", 16, mes, "Mes de 2026"),
                _tarjeta(
                    "modelo_mae",
                    16,
                    96,
                    _medida("predicciones", "MAE del modelo"),
                    "Error medio por hora (€/MWh)",
                ),
                _tarjeta(
                    "modelo_mae_hoy",
                    322,
                    96,
                    _medida("predicciones", "MAE igual que hoy"),
                    "Error de «igual que hoy»",
                ),
                _tarjeta(
                    "modelo_mejora",
                    628,
                    96,
                    _medida("predicciones", "Reducción del error"),
                    "Error que quita el modelo",
                ),
                _tarjeta(
                    "modelo_cobertura",
                    934,
                    96,
                    _medida("predicciones", "Cobertura del 90 %"),
                    "Horas dentro del margen del 90 %",
                ),
                Visual(
                    "modelo_diario",
                    "lineChart",
                    16,
                    232,
                    1248,
                    236,
                    {
                        "Category": [_columna("calendario", "fecha")],
                        "Y": [
                            _medida("predicciones", "Precio real"),
                            _medida("predicciones", "Precio previsto"),
                        ],
                    },
                    "Precio medio diario: previsto la mañana anterior frente al real",
                    orden=_ascendente(_columna("calendario", "fecha")),
                ),
                Visual(
                    "modelo_por_hora",
                    "clusteredColumnChart",
                    16,
                    484,
                    760,
                    220,
                    {
                        "Category": [hora],
                        "Y": [
                            _medida("predicciones", "MAE del modelo"),
                            _medida("predicciones", "MAE igual que hoy"),
                        ],
                    },
                    "Error medio por hora del día",
                    orden=_ascendente(hora),
                ),
                Visual(
                    "modelo_candidatos",
                    "clusteredBarChart",
                    792,
                    484,
                    472,
                    220,
                    {
                        "Category": [_columna("metricas", "modelo")],
                        "Y": [_medida("metricas", "MAE en test")],
                    },
                    "Error de cada candidato en 2026 (menos es mejor)",
                    orden=_ascendente(_medida("metricas", "MAE en test")),
                ),
            ],
        ),
        (
            "estrategias",
            "Valor de la previsión",
            [
                _segmentador("estrategias_mes", 16, mes, "Mes de 2026"),
                _tarjeta(
                    "estrategias_ahorro",
                    16,
                    96,
                    _medida("estrategias", "Ahorro por MWh con el modelo"),
                    "Ahorro por MWh movido (€)",
                ),
                _tarjeta(
                    "estrategias_captura",
                    322,
                    96,
                    _medida("estrategias", "Ahorro capturado"),
                    "Del ahorro máximo posible",
                ),
                _tarjeta(
                    "estrategias_bateria",
                    628,
                    96,
                    _medida("estrategias", "Margen de la batería"),
                    "Margen de una batería de 1 MW (€)",
                ),
                _tarjeta(
                    "estrategias_bateria_captura",
                    934,
                    96,
                    _medida("estrategias", "Margen capturado"),
                    "Del margen máximo posible",
                ),
                Visual(
                    "estrategias_mensual",
                    "clusteredColumnChart",
                    16,
                    232,
                    1248,
                    472,
                    {
                        "Category": [mes],
                        "Y": [
                            _medida("estrategias", "Ahorro por MWh con el modelo"),
                        ],
                    },
                    "Ahorro por MWh de un consumo de 4 h colocado con la previsión, por mes",
                    orden=_ascendente(mes),
                ),
            ],
        ),
    ]


def escribir_informe(carpeta: Path) -> None:
    definicion = carpeta / "definition"
    _json(
        carpeta / "definition.pbir",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/"
            "definitionProperties/2.0.0/schema.json",
            "version": "4.0",
            "datasetReference": {"byPath": {"path": f"../{NOMBRE}.SemanticModel"}},
        },
    )
    _json(
        definicion / "version.json",
        {"$schema": f"{ESQUEMA}/versionMetadata/1.0.0/schema.json", "version": "2.0.0"},
    )
    _json(
        definicion / "report.json",
        {
            "$schema": f"{ESQUEMA}/report/1.2.0/schema.json",
            "themeCollection": {},
            "layoutOptimization": "None",
        },
    )
    lista = paginas()
    _json(
        definicion / "pages" / "pages.json",
        {
            "$schema": f"{ESQUEMA}/pagesMetadata/1.0.0/schema.json",
            "pageOrder": [nombre for nombre, _, _ in lista],
            "activePageName": lista[0][0],
        },
    )
    for nombre, titulo, visuales in lista:
        carpeta_pagina = definicion / "pages" / nombre
        _json(
            carpeta_pagina / "page.json",
            {
                "$schema": f"{ESQUEMA}/page/1.3.0/schema.json",
                "name": nombre,
                "displayName": titulo,
                "displayOption": "FitToPage",
                "height": 720,
                "width": 1280,
            },
        )
        for z, visual in enumerate(visuales):
            _json(
                carpeta_pagina / "visuals" / visual.nombre / "visual.json",
                visual.json(z),
            )


# --- proyecto ----------------------------------------------------------------


def _json(ruta: Path, contenido: Any) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(
        json.dumps(contenido, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _texto(ruta: Path, contenido: str) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(contenido, encoding="utf-8", newline="\n")


def escribir_proyecto(carpeta: Path) -> None:
    for parte in ("Report", "SemanticModel"):
        destino = carpeta / f"{NOMBRE}.{parte}"
        # Se regenera entero, salvo la configuración local de Power BI Desktop.
        if destino.exists():
            for hijo in destino.iterdir():
                if hijo.name != ".pbi":
                    shutil.rmtree(hijo) if hijo.is_dir() else hijo.unlink()
    _json(
        carpeta / f"{NOMBRE}.pbip",
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/"
            "pbipProperties/1.0.0/schema.json",
            "version": "1.0",
            "artifacts": [{"report": {"path": f"{NOMBRE}.Report"}}],
            "settings": {"enableAutoRecovery": True},
        },
    )
    escribir_modelo(carpeta / f"{NOMBRE}.SemanticModel")
    escribir_informe(carpeta / f"{NOMBRE}.Report")


def main(argumentos: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--proyecto",
        action="store_true",
        help="regenera también el proyecto .pbip (descarta lo guardado en Desktop)",
    )
    args = parser.parse_args(argumentos)
    escribir_datos(DIR_POWERBI / "datos")
    if args.proyecto:
        escribir_proyecto(DIR_POWERBI)
        logger.info("Proyecto escrito en %s", DIR_POWERBI / f"{NOMBRE}.pbip")


if __name__ == "__main__":
    main()
