import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import {
  consultaDeBusqueda,
  construirPrompt,
  esRepregunta,
  Limitador,
  validarConversacion,
} from "../src/lib/asistente.ts";
import { Buscador, esFuenteEsperada, fusionar, tokenizar, type IndiceRag } from "../src/lib/rag.ts";

const leer = async <T>(ruta: string): Promise<T> => JSON.parse(await readFile(ruta, "utf-8"));

test("tokenizar quita tildes, mayúsculas y palabras vacías", () => {
  assert.deepEqual(tokenizar("¿Cuántas horas tuvo el precio a CERO?"), [
    "cuantas",
    "horas",
    "tuvo",
    "precio",
    "cero",
  ]);
  // Las fechas ISO se parten en números, que se buscan enteros.
  assert.deepEqual(tokenizar("Día 2025-04-28"), ["dia", "2025", "04", "28"]);
});

test("la fusión premia lo que aparece arriba en los dos rankings", () => {
  const total = fusionar([
    [1, 2, 3],
    [3, 1, 4],
  ]);
  const orden = [...total.entries()].sort((a, b) => b[1] - a[1]).map(([i]) => i);
  assert.equal(orden[0], 1);
  assert.equal(orden.at(-1), 4);
});

test("validación de la conversación", () => {
  assert.equal(validarConversacion({}).ok, false);
  assert.equal(validarConversacion({ mensajes: [{ rol: "asistente", texto: "hola" }] }).ok, false);
  assert.equal(
    validarConversacion({ mensajes: [{ rol: "usuario", texto: "x".repeat(1001) }] }).ok,
    false,
  );
  assert.equal(validarConversacion({ mensajes: [{ rol: "sistema", texto: "hola" }] }).ok, false);
  const ok = validarConversacion({
    mensajes: [{ rol: "usuario", texto: "  ¿Qué es la previsión?  " }],
  });
  assert.ok(ok.ok && ok.valor[0].texto === "¿Qué es la previsión?");
});

test("una repregunta corta se busca junto con la pregunta anterior", () => {
  const mensajes = [
    { rol: "usuario" as const, texto: "¿Cuál fue el precio medio el 28 de abril de 2025?" },
    { rol: "asistente" as const, texto: "18,5 €/MWh [1]" },
    { rol: "usuario" as const, texto: "¿Y el gas?" },
  ];
  assert.match(consultaDeBusqueda(mensajes), /28 de abril de 2025.*el gas/);
  // Una pregunta completa sobre otro día se busca sola.
  const otra = [
    { rol: "usuario" as const, texto: "¿Cuántas horas a cero hubo en abril de 2024?" },
    { rol: "asistente" as const, texto: "Unas 300 [1]." },
    { rol: "usuario" as const, texto: "¿Cuál fue el día más caro de enero de 2023?" },
  ];
  assert.equal(consultaDeBusqueda(otra), "¿Cuál fue el día más caro de enero de 2023?");
  assert.equal(esRepregunta("¿Y las horas solares?"), true);
  assert.equal(esRepregunta("y si sopla más viento, ¿cambiaría la previsión?"), true);
  const prompt = construirPrompt(mensajes, []);
  assert.equal(prompt[0].role, "system");
  assert.equal(prompt.at(-1)!.role, "user");
  assert.match(prompt.at(-1)!.content, /¿Y el gas\?/);
});

test("sin Ollama, la búsqueda por palabras encuentra la fuente esperada", async () => {
  const indice = await leer<IndiceRag>("data/rag.json");
  const preguntas = await leer<{ pregunta: string; fuentes?: string[] }[]>(
    "tests/preguntas_asistente.json",
  );
  const buscador = new Buscador(indice);
  const conFuente = preguntas.filter((p) => p.fuentes);
  const aciertos = conFuente.filter((p) =>
    buscador
      .buscar(p.pregunta, null)
      .resultados.some((r) => esFuenteEsperada(r.fragmento, p.fuentes!)),
  ).length;
  // Umbral por debajo del valor medido (ver docs/evaluacion_asistente.md) para
  // que avise si un cambio en el índice o en la tokenización lo empeora.
  assert.ok(aciertos / conFuente.length >= 0.75, `acierto@6 = ${aciertos}/${conFuente.length}`);
});

test("el limitador corta a partir del máximo y se recupera al pasar la ventana", () => {
  const limitador = new Limitador(2, 1000);
  assert.ok(limitador.permitir("ip", 0));
  assert.ok(limitador.permitir("ip", 10));
  assert.equal(limitador.permitir("ip", 20), false);
  assert.ok(limitador.permitir("otra", 20), "cada IP lleva su propia cuenta");
  assert.ok(limitador.permitir("ip", 1005), "la primera petición ya salió de la ventana");
});
