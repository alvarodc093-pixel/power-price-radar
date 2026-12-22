"""Índice del asistente (RAG): fragmentos de texto y sus embeddings.

El asistente de la app responde con lo que recupera de dos fuentes:

- la documentación del proyecto: el README y las celdas de texto de los
  notebooks, cortadas por secciones;
- una ficha por mes y otra por día del mercado, escritas a partir de las
  tablas procesadas (precios, horas a cero, gas, mix y la previsión del día
  si está en el conjunto de test).

Cada fragmento se convierte en un vector con un modelo de embeddings de
Ollama. Los vectores se normalizan y se guardan cuantizados a int8 en base64:
así el índice de unos 1.600 fragmentos pesa unos pocos MB y la app calcula el
coseno como un producto escalar, sin dependencias.

Sin Ollama (o con `--sin-embeddings`) se escribe el índice solo con texto y
la app recupera únicamente por palabras (BM25).

Uso:
    python -m radar.rag
    python -m radar.rag --sin-embeddings
"""

from __future__ import annotations

import argparse
import base64
import json
import logging
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests

from radar import config

logger = logging.getLogger("radar.rag")

RUTA_INDICE = config.DIR_APP_DATOS / "rag.json"
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
MODELO_EMBEDDINGS = os.getenv("OLLAMA_EMBEDDINGS", "embeddinggemma")
# Prefijos con los que se entrenó embeddinggemma para búsqueda: la consulta y
# el documento no se codifican igual. La app usa los mismos (van en el JSON).
PREFIJO_CONSULTA = "task: search result | query: "
PREFIJO_DOCUMENTO = "title: {titulo} | text: "
LOTE = 64
MAX_CARACTERES = 1400  # unas 350 palabras: cabe de sobra en el contexto del modelo

# Secciones del README que no aportan nada a una pregunta sobre el proyecto.
SECCIONES_EXCLUIDAS = {"Convención de commits", "Licencia"}

# --- documentación -----------------------------------------------------------


def _trocear(titulo: str, texto: str) -> list[str]:
    """Corta una sección larga por párrafos sin pasar de MAX_CARACTERES."""
    # Las tablas alineadas por Prettier llevan columnas de espacios y guiones
    # que solo gastan contexto.
    texto = re.sub(r"-{4,}", "---", re.sub(r" {2,}", " ", texto))
    trozos, actual = [], ""
    for parrafo in re.split(r"\n\s*\n", texto.strip()):
        if actual and len(actual) + len(parrafo) > MAX_CARACTERES:
            trozos.append(actual)
            actual = ""
        actual = f"{actual}\n\n{parrafo}" if actual else parrafo
    if actual:
        trozos.append(actual)
    return [f"{titulo}\n\n{t}" for t in trozos]


def _secciones_markdown(texto: str, nivel_max: int = 3) -> list[tuple[str, str]]:
    """Divide un Markdown en (título, cuerpo) por encabezados de nivel 2 y 3."""
    patron = re.compile(rf"^(#{{2,{nivel_max}}})\s+(.+)$", re.MULTILINE)
    marcas = list(patron.finditer(texto))
    secciones = []
    for i, marca in enumerate(marcas):
        fin = marcas[i + 1].start() if i + 1 < len(marcas) else len(texto)
        cuerpo = texto[marca.end() : fin].strip()
        if cuerpo:
            secciones.append((marca.group(2).strip(), cuerpo))
    return secciones


def _limpiar(texto: str) -> str:
    """Quita imágenes, comentarios HTML y separadores, que no responden nada."""
    texto = re.sub(r"<!--.*?-->", "", texto, flags=re.DOTALL)
    texto = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", texto)
    return re.sub(r"^---\s*$", "", texto, flags=re.MULTILINE).strip()


def fragmentos_readme(ruta: Path) -> list[dict[str, Any]]:
    texto = ruta.read_text(encoding="utf-8")
    # La introducción (antes del primer «##») lleva los resultados clave.
    inicio = re.search(r"^##\s", texto, flags=re.MULTILINE)
    intro = re.sub(
        r"^#\s.*$",
        "",
        texto[: inicio.start() if inicio else 0],
        count=1,
        flags=re.MULTILINE,
    )
    secciones = [("Resumen y resultados clave", intro)] + _secciones_markdown(texto)
    fragmentos = []
    for titulo, cuerpo in secciones:
        cuerpo = _limpiar(cuerpo)
        if not cuerpo:
            continue
        nombre = re.sub(r"^\d+\.\s*", "", titulo)
        if nombre in SECCIONES_EXCLUIDAS:
            continue
        for i, texto in enumerate(_trocear(f"README · {titulo}", cuerpo)):
            fragmentos.append(
                {
                    "id": f"readme-{len(fragmentos)}",
                    "tipo": "documentacion",
                    "titulo": f"README · {titulo}" + (f" ({i + 1})" if i else ""),
                    "texto": texto,
                }
            )
    return fragmentos


def fragmentos_notebook(ruta: Path) -> list[dict[str, Any]]:
    """Agrupa las celdas de texto de cada sección del notebook (las conclusiones)."""
    celdas = json.loads(ruta.read_text(encoding="utf-8"))["cells"]
    texto = "\n\n".join(
        "".join(c["source"]) for c in celdas if c["cell_type"] == "markdown"
    )
    nombre = ruta.stem
    fragmentos = []
    for titulo, cuerpo in _secciones_markdown(texto, nivel_max=2):
        for i, trozo in enumerate(_trocear(f"Notebook {nombre} · {titulo}", cuerpo)):
            fragmentos.append(
                {
                    "id": f"{nombre}-{len(fragmentos)}",
                    "tipo": "documentacion",
                    "titulo": f"Notebook {nombre} · {titulo}"
                    + (f" ({i + 1})" if i else ""),
                    "texto": trozo,
                }
            )
    return fragmentos


# --- fichas del mercado ------------------------------------------------------

MESES = [
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
]
DIAS_SEMANA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def fecha_texto(iso: str) -> str:
    """«lunes 28 de abril de 2025»."""
    dia = pd.Timestamp(iso)
    return f"{DIAS_SEMANA[dia.day_of_week]} {dia.day} de {MESES[dia.month - 1]} de {dia.year}"


def _num(valor: float, cifras: int = 1) -> str:
    return f"{valor:.{cifras}f}".replace(".", ",")


def ficha_dia(
    dia: pd.Series, horas_dia: pd.DataFrame, prevision: pd.DataFrame | None
) -> str:
    """Texto de un día con las cifras que alguien preguntaría sobre él.

    Evita las palabras de la documentación («modelo», «radar»): las fichas son
    cortas y, si las repitieran, BM25 las pondría por delante de la
    documentación en las preguntas generales.
    """
    lineas = [
        f"Mercado eléctrico el {fecha_texto(dia['fecha'])} ({dia['fecha']}): "
        f"precio medio en España de {_num(dia['precio_medio'])} €/MWh."
    ]
    if len(horas_dia):
        barata = horas_dia.loc[horas_dia["precio_es"].idxmin()]
        cara = horas_dia.loc[horas_dia["precio_es"].idxmax()]
        lineas.append(
            f"Hora más barata: las {int(barata['hora'])}:00, a "
            f"{_num(barata['precio_es'], 2)} €/MWh. Hora más cara: las "
            f"{int(cara['hora'])}:00, a {_num(cara['precio_es'], 2)} €/MWh."
        )
    if dia["horas_cero"]:
        lineas.append(
            f"Horas a precio cero o negativo: {int(dia['horas_cero'])} "
            f"(negativas: {int(dia['horas_negativas'])})."
        )
    contexto = []
    if pd.notna(dia.get("precio_gas")):
        contexto.append(f"gas MIBGAS a {_num(dia['precio_gas'], 2)} €/MWh")
    if pd.notna(dia.get("demanda_gwh")):
        contexto.append(f"demanda peninsular de {_num(dia['demanda_gwh'], 0)} GWh")
    if contexto:
        lineas.append("Contexto: " + ", ".join(contexto) + ".")
    if pd.notna(dia.get("eolica_gwh")):
        lineas.append(
            f"Generación: eólica {_num(dia['eolica_gwh'], 0)} GWh, solar fotovoltaica "
            f"{_num(dia['solar_fv_gwh'], 0)} GWh, nuclear {_num(dia['nuclear_gwh'], 0)} "
            f"GWh, hidráulica {_num(dia['hidraulica_gwh'], 0)} GWh y ciclos combinados "
            f"{_num(dia['ciclo_combinado_gwh'], 0)} GWh; renovables "
            f"{_num(dia['renovable_pct'])} % del total."
        )
    if prevision is not None and len(prevision):
        error = (prevision["prediccion"] - prevision["precio"]).abs().mean()
        lineas.append(
            "Previsión hecha la mañana anterior (conjunto de test): media de "
            f"{_num(prevision['prediccion'].mean())} €/MWh, con un error medio de "
            f"{_num(error)} €/MWh por hora."
        )
    return "\n".join(lineas)


def ficha_mes(mes: str, dias_mes: pd.DataFrame) -> str:
    anio, numero = mes.split("-")
    caro = dias_mes.loc[dias_mes["precio_medio"].idxmax()]
    barato = dias_mes.loc[dias_mes["precio_medio"].idxmin()]
    lineas = [
        f"Resumen de {MESES[int(numero) - 1]} de {anio} en el mercado eléctrico español: "
        f"precio medio de {_num(dias_mes['precio_medio'].mean())} €/MWh.",
        f"Día más caro: {fecha_texto(caro['fecha'])}, {_num(caro['precio_medio'])} €/MWh. "
        f"Día más barato: {fecha_texto(barato['fecha'])}, "
        f"{_num(barato['precio_medio'])} €/MWh.",
        f"Horas a precio cero o negativo en el mes: {int(dias_mes['horas_cero'].sum())}.",
    ]
    if dias_mes["precio_gas"].notna().any():
        lineas.append(
            f"Gas MIBGAS medio: {_num(dias_mes['precio_gas'].mean(), 2)} €/MWh."
        )
    if dias_mes["renovable_pct"].notna().any():
        lineas.append(
            f"Renovables: {_num(dias_mes['renovable_pct'].mean())} % de la generación."
        )
    return "\n".join(lineas)


def fragmentos_mercado(
    dias: pd.DataFrame, horas: pd.DataFrame, predicciones: pd.DataFrame
) -> list[dict[str, Any]]:
    dias = dias.dropna(subset=["precio_medio"])
    horas_por_dia = dict(tuple(horas.dropna(subset=["precio_es"]).groupby("fecha")))
    prev_por_dia = dict(tuple(predicciones.groupby("fecha")))
    vacio = pd.DataFrame(columns=["hora", "precio_es"])
    fragmentos = []
    for mes, dias_mes in dias.groupby(dias["fecha"].str[:7]):
        fragmentos.append(
            {
                "id": f"mes-{mes}",
                "tipo": "mes",
                "titulo": f"Mes {mes}",
                "texto": ficha_mes(mes, dias_mes),
                "fecha": mes,
            }
        )
    for _, dia in dias.iterrows():
        fragmentos.append(
            {
                "id": f"dia-{dia['fecha']}",
                "tipo": "dia",
                "titulo": f"Día {dia['fecha']}",
                "texto": ficha_dia(
                    dia,
                    horas_por_dia.get(dia["fecha"], vacio),
                    prev_por_dia.get(dia["fecha"]),
                ),
                "fecha": dia["fecha"],
            }
        )
    return fragmentos


def construir_corpus(raiz: Path = config.RAIZ) -> list[dict[str, Any]]:
    procesado = raiz / "data" / "processed"
    leer = lambda nombre: pd.read_csv(procesado / nombre, dtype={"fecha": str})  # noqa: E731
    corpus = fragmentos_readme(raiz / "README.md")
    for notebook in sorted((raiz / "notebooks").glob("*.ipynb")):
        corpus += fragmentos_notebook(notebook)
    corpus += fragmentos_mercado(
        leer("dias.csv"), leer("horas.csv"), leer("predicciones_test.csv")
    )
    return corpus


# --- embeddings --------------------------------------------------------------


def embeddings(textos: list[str], sesion: requests.Session) -> np.ndarray:
    vectores = []
    for inicio in range(0, len(textos), LOTE):
        lote = textos[inicio : inicio + LOTE]
        r = sesion.post(
            f"{OLLAMA_HOST}/api/embed",
            json={"model": MODELO_EMBEDDINGS, "input": lote},
            timeout=300,
        )
        r.raise_for_status()
        vectores += r.json()["embeddings"]
        logger.info("Embeddings: %d / %d", len(vectores), len(textos))
    return np.asarray(vectores, dtype=np.float32)


def cuantizar(vectores: np.ndarray) -> str:
    """Normaliza a norma 1 y guarda cada componente como int8 (× 127)."""
    normas = np.linalg.norm(vectores, axis=1, keepdims=True)
    unitarios = vectores / np.where(normas == 0, 1, normas)
    enteros = np.clip(np.round(unitarios * 127), -127, 127).astype(np.int8)
    return base64.b64encode(enteros.tobytes()).decode("ascii")


def texto_documento(fragmento: dict[str, Any]) -> str:
    titulo = fragmento["titulo"] if fragmento["tipo"] != "documentacion" else "none"
    return PREFIJO_DOCUMENTO.format(titulo=titulo) + fragmento["texto"]


def construir_indice(con_embeddings: bool = True) -> dict[str, Any]:
    corpus = construir_corpus()
    indice: dict[str, Any] = {
        "generado_en": datetime.now(UTC).isoformat(timespec="seconds"),
        "fragmentos": corpus,
        "embeddings": None,
    }
    if con_embeddings:
        with requests.Session() as sesion:
            vectores = embeddings([texto_documento(f) for f in corpus], sesion)
        indice["embeddings"] = {
            "modelo": MODELO_EMBEDDINGS,
            "dimension": int(vectores.shape[1]),
            "prefijo_consulta": PREFIJO_CONSULTA,
            "datos": cuantizar(vectores),
        }
    return indice


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--sin-embeddings",
        action="store_true",
        help="escribe solo el texto (la app recuperará por palabras)",
    )
    args = parser.parse_args()
    indice = construir_indice(con_embeddings=not args.sin_embeddings)
    RUTA_INDICE.write_text(
        json.dumps(indice, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    logger.info(
        "Escrito %s: %d fragmentos (%.1f MB)",
        RUTA_INDICE.name,
        len(indice["fragmentos"]),
        RUTA_INDICE.stat().st_size / 1e6,
    )


if __name__ == "__main__":
    main()
