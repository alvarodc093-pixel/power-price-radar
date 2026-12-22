"""El índice del asistente: troceado, fichas, cuantización y escritura."""

from __future__ import annotations

import base64
import json
import sys

import numpy as np
import pandas as pd
import pytest
import responses

from radar import rag


def test_secciones_y_troceado():
    texto = (
        "# Título\n\nintro\n\n## Uno\n\nA\n\n### Dos\n\nB\n\n## Vacía\n\n## Tres\n\nC"
    )
    secciones = rag._secciones_markdown(texto)
    assert [t for t, _ in secciones] == ["Uno", "Dos", "Tres"]

    largo = "\n\n".join(["palabra " * 60] * 6)  # unos 2.900 caracteres
    trozos = rag._trocear("Sección", largo)
    assert len(trozos) > 1
    assert all(t.startswith("Sección\n\n") for t in trozos)
    assert all(len(t) <= rag.MAX_CARACTERES + 500 for t in trozos)


def test_el_readme_incluye_la_introduccion(tmp_path):
    ruta = tmp_path / "README.md"
    ruta.write_text(
        "# Título\n\nResultados clave: 25 % menos error.\n\n![captura](a.png)\n\n"
        "---\n\n## 1. Datos\n\nOMIE.\n\n<!-- marca -->\n\n## Licencia\n\nMIT.\n",
        encoding="utf-8",
    )
    fragmentos = rag.fragmentos_readme(ruta)
    titulos = [f["titulo"] for f in fragmentos]
    assert titulos == ["README · Resumen y resultados clave", "README · 1. Datos"]
    assert "25 %" in fragmentos[0]["texto"] and "Título" not in fragmentos[0]["texto"]
    assert (
        "captura" not in fragmentos[0]["texto"]
        and "marca" not in fragmentos[1]["texto"]
    )


def test_las_tablas_se_compactan():
    tabla = "| a      | b      |\n| ------ | ------ |\n| 1      | 2      |"
    (trozo,) = rag._trocear("T", tabla)
    assert "  " not in trozo
    assert "------" not in trozo


def _dia(**cambios):
    base = {
        "fecha": "2025-04-28",
        "precio_medio": 18.5,
        "precio_min": -1.0,
        "precio_max": 60.0,
        "horas_cero": 6,
        "horas_negativas": 2,
        "precio_gas": 35.2,
        "demanda_gwh": 640.0,
        "eolica_gwh": 200.0,
        "solar_fv_gwh": 180.0,
        "nuclear_gwh": 100.0,
        "hidraulica_gwh": 90.0,
        "ciclo_combinado_gwh": 40.0,
        "renovable_pct": 72.4,
    }
    return pd.Series({**base, **cambios})


def _horas(fecha="2025-04-28"):
    return pd.DataFrame(
        {"fecha": fecha, "hora": range(24), "precio_es": [float(h) for h in range(24)]}
    )


def test_fecha_en_texto():
    assert rag.fecha_texto("2025-04-28") == "lunes 28 de abril de 2025"


def test_ficha_dia_completa():
    prevision = pd.DataFrame({"prediccion": [20.0, 30.0], "precio": [22.0, 26.0]})
    texto = rag.ficha_dia(_dia(), _horas(), prevision)
    assert "lunes 28 de abril de 2025 (2025-04-28)" in texto
    assert "18,5 €/MWh" in texto
    assert "las 0:00, a 0,00 €/MWh" in texto and "las 23:00" in texto
    assert "cero o negativo: 6 (negativas: 2)" in texto
    assert "renovables 72,4 %" in texto
    assert "error medio de 3,0 €/MWh" in texto
    for palabra in ("modelo", "radar"):
        assert palabra not in texto


def test_ficha_dia_sin_contexto():
    vacio = pd.DataFrame(columns=["hora", "precio_es"])
    texto = rag.ficha_dia(
        _dia(horas_cero=0, precio_gas=np.nan, demanda_gwh=np.nan, eolica_gwh=np.nan),
        vacio,
        None,
    )
    assert "Contexto" not in texto and "cero o negativo" not in texto
    assert "Generación" not in texto and "Previsión" not in texto


def test_ficha_mes():
    dias = pd.DataFrame([_dia(), _dia(fecha="2025-04-29", precio_medio=40.0)])
    texto = rag.ficha_mes("2025-04", dias)
    assert "abril de 2025" in texto
    assert "Día más caro: martes 29 de abril de 2025" in texto
    assert "Horas a precio cero o negativo en el mes: 12" in texto


def test_cuantizar_conserva_el_coseno():
    rng = np.random.default_rng(0)
    vectores = rng.normal(size=(5, 32)).astype(np.float32)
    enteros = np.frombuffer(base64.b64decode(rag.cuantizar(vectores)), dtype=np.int8)
    enteros = enteros.reshape(5, 32).astype(float) / 127
    unitarios = vectores / np.linalg.norm(vectores, axis=1, keepdims=True)
    assert np.allclose(enteros @ enteros.T, unitarios @ unitarios.T, atol=0.03)


def test_corpus_de_un_repositorio(tmp_path):
    raiz = tmp_path
    procesado = raiz / "data" / "processed"
    procesado.mkdir(parents=True)
    (raiz / "notebooks").mkdir()
    (raiz / "README.md").write_text(
        "# Radar\n\n## 1. Datos\n\nTexto\n\n## Licencia\n\nMIT", encoding="utf-8"
    )
    cuaderno = {"cells": [{"cell_type": "markdown", "source": ["## EDA\n\nHallazgo"]}]}
    (raiz / "notebooks" / "02_eda.ipynb").write_text(json.dumps(cuaderno))
    pd.DataFrame([_dia(), _dia(fecha="2025-05-01")]).to_csv(
        procesado / "dias.csv", index=False
    )
    _horas().to_csv(procesado / "horas.csv", index=False)
    pd.DataFrame(
        {"fecha": ["2025-05-01"], "hora": [0], "prediccion": [1.0], "precio": [2.0]}
    ).to_csv(procesado / "predicciones_test.csv", index=False)
    corpus = rag.construir_corpus(raiz)
    tipos = {f["tipo"] for f in corpus}
    assert tipos == {"documentacion", "dia", "mes"}
    assert sum("conjunto de test" in f["texto"] for f in corpus) == 1
    assert len({f["id"] for f in corpus}) == len(corpus)
    titulos = " ".join(f["titulo"] for f in corpus)
    assert "Licencia" not in titulos
    assert "Notebook 02_eda" in titulos
    assert {"Mes 2025-04", "Mes 2025-05"} <= {f["titulo"] for f in corpus}


@responses.activate
def test_indice_con_embeddings(monkeypatch):
    corpus = [
        {"id": "a", "tipo": "documentacion", "titulo": "A", "texto": "uno"},
        {
            "id": "b",
            "tipo": "dia",
            "titulo": "B",
            "texto": "dos",
            "fecha": "2025-01-01",
        },
    ]
    monkeypatch.setattr(rag, "construir_corpus", lambda: corpus)
    responses.post(
        f"{rag.OLLAMA_HOST}/api/embed",
        json={"embeddings": [[1.0, 0.0, 0.0], [0.0, 2.0, 0.0]]},
    )
    indice = rag.construir_indice()
    enviado = json.loads(responses.calls[0].request.body)
    assert enviado["input"] == ["title: none | text: uno", "title: B | text: dos"]
    assert indice["embeddings"]["dimension"] == 3
    assert indice["embeddings"]["prefijo_consulta"] == rag.PREFIJO_CONSULTA


def test_main_sin_embeddings(monkeypatch, tmp_path):
    ruta = tmp_path / "rag.json"
    monkeypatch.setattr(rag, "RUTA_INDICE", ruta)
    monkeypatch.setattr(
        rag,
        "construir_corpus",
        lambda: [{"id": "a", "tipo": "documentacion", "titulo": "A", "texto": "x"}],
    )
    monkeypatch.setattr(sys, "argv", ["rag", "--sin-embeddings"])
    rag.main()
    indice = json.loads(ruta.read_text(encoding="utf-8"))
    assert indice["embeddings"] is None
    assert len(indice["fragmentos"]) == 1


@responses.activate
def test_error_de_ollama_se_propaga(monkeypatch):
    monkeypatch.setattr(
        rag,
        "construir_corpus",
        lambda: [{"id": "a", "tipo": "documentacion", "titulo": "A", "texto": "x"}],
    )
    responses.post(f"{rag.OLLAMA_HOST}/api/embed", status=404)
    with pytest.raises(Exception, match="404"):
        rag.construir_indice()
