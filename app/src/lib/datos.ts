/** Lectura de los datos (solo en el servidor).

Los JSON del modelo y del mercado van con la app. La previsión de mañana
cambia cada día: la escribe el workflow `prevision-diaria` en la rama
`prevision` del repositorio y la app la pide a GitHub, como mucho una vez
cada media hora. Si GitHub no responde, o lo que llega no tiene la forma
esperada, se usa la copia de `data/prevision.json` incluida en el despliegue.
*/

import "server-only";

import { readFile } from "node:fs/promises";
import path from "node:path";

import { Buscador, type IndiceRag } from "./rag";
import type { DatosMercado, DatosModelo, DatosPrevision } from "./tipos";

const DIR = path.join(process.cwd(), "data");
const cache = new Map<string, Promise<unknown>>();

export const URL_PREVISION =
  process.env.PREVISION_URL ??
  "https://raw.githubusercontent.com/alvarodc093-pixel/power-price-radar/prevision/prevision.json";

function leer<T>(nombre: string): Promise<T> {
  if (!cache.has(nombre)) {
    const promesa = readFile(path.join(DIR, nombre), "utf-8").then((t) => JSON.parse(t));
    // Si falla (fichero ausente), no se queda cacheado el error.
    promesa.catch(() => cache.delete(nombre));
    cache.set(nombre, promesa);
  }
  return cache.get(nombre) as Promise<T>;
}

export const datosModelo = () => leer<DatosModelo>("modelo.json");
export const datosMercado = () => leer<DatosMercado>("mercado.json");

/** Comprobación mínima de que un JSON remoto es una previsión utilizable. */
export function esPrevision(dato: unknown): dato is DatosPrevision {
  const d = dato as Partial<DatosPrevision> | null;
  return (
    typeof d?.fecha === "string" &&
    /^\d{4}-\d{2}-\d{2}$/.test(d.fecha) &&
    Array.isArray(d.horas) &&
    d.horas.length >= 23 &&
    Array.isArray(d.entradas) &&
    typeof d.resumen?.media === "number"
  );
}

async function previsionRemota(): Promise<DatosPrevision | null> {
  try {
    const r = await fetch(URL_PREVISION, {
      next: { revalidate: 1800 },
      signal: AbortSignal.timeout(5000),
    });
    if (!r.ok) return null;
    const dato: unknown = await r.json();
    return esPrevision(dato) ? dato : null;
  } catch {
    return null;
  }
}

/** La previsión más reciente entre la de GitHub y la incluida en la app. */
export async function datosPrevision(): Promise<{ prevision: DatosPrevision; enVivo: boolean }> {
  const [remota, local] = await Promise.all([
    previsionRemota(),
    leer<DatosPrevision>("prevision.json"),
  ]);
  if (remota && remota.fecha >= local.fecha) return { prevision: remota, enVivo: true };
  return { prevision: local, enVivo: false };
}

// El índice BM25 se construye una vez por instancia del servidor, no por pregunta.
let buscador: Promise<Buscador> | null = null;
export function buscadorRag(): Promise<Buscador> {
  buscador ??= leer<IndiceRag>("rag.json").then((indice) => new Buscador(indice));
  buscador.catch(() => (buscador = null));
  return buscador;
}
