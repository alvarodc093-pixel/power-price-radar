import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import {
  aplicarEscenario,
  curva,
  ESCENARIO_BASE,
  mejorBloque,
  predecir,
} from "../src/lib/modelo.ts";
import type { DatosModelo, DatosPrevision, Fila, ModeloJson } from "../src/lib/tipos.ts";
import { validarEscenario } from "../src/lib/validacion.ts";

const leer = async <T>(ruta: string): Promise<T> => JSON.parse(await readFile(ruta, "utf-8"));

type Caso = { variables: Fila; prediccion: number } | { q90_hora: number[] };

test("TypeScript reproduce las predicciones de Python (casos dorados)", async () => {
  const { modelo } = await leer<DatosModelo>("data/modelo.json");
  const casos = await leer<Caso[]>("tests/casos_dorados.json");
  const filas = casos.filter((c): c is { variables: Fila; prediccion: number } => "variables" in c);
  assert.ok(filas.length >= 30, `pocos casos dorados: ${filas.length}`);
  // Hay casos con huecos: tienen que ir por la rama de los NaN.
  assert.ok(filas.some((c) => c.variables.precio_7d === null));

  let peor = 0;
  for (const c of filas)
    peor = Math.max(peor, Math.abs(predecir(modelo, c.variables) - c.prediccion));
  assert.ok(peor < 0.01, `diferencia máxima ${peor} €/MWh`);

  const q90 = casos.find((c): c is { q90_hora: number[] } => "q90_hora" in c)!.q90_hora;
  assert.deepEqual(modelo.q90_hora, q90);
});

test("la previsión incluida tiene 24 horas y sus variables", async () => {
  const p = await leer<DatosPrevision>("data/prevision.json");
  assert.equal(p.horas.length, p.entradas.length);
  assert.ok(p.horas.length >= 23);
  assert.ok(p.horas.every((h) => h.inferior <= h.prediccion && h.prediccion <= h.superior));
});

test("el escenario base no cambia la curva y menos viento no la abarata", async () => {
  const { modelo } = await leer<DatosModelo>("data/modelo.json");
  const { entradas } = await leer<DatosPrevision>("data/prevision.json");
  const base = curva(modelo, entradas);
  const igual = curva(modelo, aplicarEscenario(entradas, ESCENARIO_BASE));
  assert.deepEqual(igual, base);

  const media = (c: { prediccion: number }[]) => c.reduce((a, h) => a + h.prediccion, 0) / c.length;
  const sinViento = curva(modelo, aplicarEscenario(entradas, { ...ESCENARIO_BASE, viento: 0.2 }));
  const masGas = curva(modelo, aplicarEscenario(entradas, { ...ESCENARIO_BASE, gas: 2 }));
  assert.ok(media(sinViento) >= media(base), "con menos viento el precio no debería bajar");
  assert.ok(media(masGas) >= media(base), "con el gas más caro el precio no debería bajar");
});

test("aplicarEscenario propaga a las columnas derivadas y respeta los huecos", () => {
  const fila: Fila = {
    hora: 12,
    viento: 10,
    viento_dia: 20,
    radiacion: 500,
    radiacion_dia: null,
    temperatura: 20,
    temperatura_dia: 15,
    temperatura_desvio: 2,
    precio_gas_2d: 30,
  };
  const [f] = aplicarEscenario([fila], { viento: 2, sol: 0.5, temperatura: -4, gas: 1.5 });
  assert.equal(f.viento, 20);
  assert.equal(f.viento_dia, 40);
  assert.equal(f.radiacion, 250);
  assert.equal(f.radiacion_dia, null);
  assert.equal(f.temperatura, 16);
  assert.equal(f.temperatura_desvio, 2);
  assert.equal(f.precio_gas_2d, 45);
});

test("persistencia y Ridge en miniatura", () => {
  const persistencia: ModeloJson = {
    tipo: "persistencia",
    columna: "precio_1d",
    respaldo: 50,
    variables: [],
    q90_hora: Array(24).fill(10),
  };
  assert.equal(predecir(persistencia, { precio_1d: 80 }), 80);
  assert.equal(predecir(persistencia, { precio_1d: null }), 50);

  const ridge: ModeloJson = {
    tipo: "ridge",
    numericas: ["x"],
    medianas: [5],
    medias: [0],
    escalas: [2],
    horas: [0, 1],
    coef: [3, 10, 20],
    intercepto: 1,
    variables: ["x", "hora"],
    q90_hora: Array(24).fill(1),
  };
  assert.equal(predecir(ridge, { x: 4, hora: 1 }), 1 + 6 + 20);
  assert.equal(predecir(ridge, { x: null, hora: 0 }), 1 + 7.5 + 10);
  const [h] = curva(ridge, [{ x: 4, hora: 1 }]);
  assert.deepEqual([h.inferior, h.superior], [26, 28]);
});

test("mejorBloque encuentra el tramo más barato", () => {
  assert.deepEqual(mejorBloque([5, 1, 1, 9, 0, 0], 2), { inicio: 4, media: 0 });
  assert.equal(mejorBloque([3, 2, 1], 1).inicio, 2);
});

test("validarEscenario acepta los límites y rechaza lo demás", () => {
  assert.ok(validarEscenario({ viento: 1, sol: 1, temperatura: 0, gas: 1 }).ok);
  const malo = validarEscenario({ viento: 9, sol: "x", temperatura: 0 });
  assert.equal(malo.ok, false);
  if (!malo.ok) {
    assert.match(malo.error, /viento: entre/);
    assert.match(malo.error, /sol: tiene que ser un número/);
    assert.match(malo.error, /gas/);
  }
  assert.equal(validarEscenario(null).ok, false);
});
