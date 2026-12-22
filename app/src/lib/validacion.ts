/** Validación de las entradas de la API, con mensajes que entiende el usuario. */

import type { Escenario } from "./modelo.ts";

export type Resultado<T> = { ok: true; valor: T } | { ok: false; error: string };

/** Límites del simulador: lo bastante amplios para un día extremo, no absurdos. */
export const LIMITES: Record<keyof Escenario, { min: number; max: number }> = {
  viento: { min: 0, max: 2.5 },
  sol: { min: 0, max: 1.5 },
  temperatura: { min: -10, max: 10 },
  gas: { min: 0.3, max: 3 },
};

export function validarEscenario(cuerpo: unknown): Resultado<Escenario> {
  const datos = (cuerpo ?? {}) as Record<string, unknown>;
  const errores: string[] = [];
  const valor = {} as Escenario;
  for (const [nombre, { min, max }] of Object.entries(LIMITES) as [
    keyof Escenario,
    { min: number; max: number },
  ][]) {
    const v = datos[nombre];
    if (typeof v !== "number" || !Number.isFinite(v)) {
      errores.push(`${nombre}: tiene que ser un número`);
    } else if (v < min || v > max) {
      errores.push(`${nombre}: entre ${min} y ${max}`);
    } else {
      valor[nombre] = v;
    }
  }
  return errores.length ? { ok: false, error: errores.join("; ") } : { ok: true, valor };
}
