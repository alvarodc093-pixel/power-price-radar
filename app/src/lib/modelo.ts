/** Evaluación en TypeScript del modelo exportado desde Python.

Repite `radar.modelo.predecir_json`: los árboles del gradient boosting se
recorren con la misma regla (los NaN van al lado que decidió el
entrenamiento), Ridge imputa con la mediana, escala y codifica la hora, y la
persistencia copia una columna. Si el modelo aprende la variación sobre el
precio de hoy (`relativo_a`), se le suma ese precio. `tests/modelo.test.ts` lo contrasta con
predicciones hechas en Python (`casos_dorados.json`).
*/

import type { Fila, ModeloJson } from "./tipos.ts";

const valor = (fila: Fila, col: string): number => {
  const v = fila[col];
  return typeof v === "number" && Number.isFinite(v) ? v : NaN;
};

/** Precio previsto (€/MWh) para una hora con sus variables. */
export function predecir(m: ModeloJson, fila: Fila): number {
  if (m.relativo_a) {
    const ref = valor(fila, m.relativo_a);
    const base = predecirBase(m, fila);
    return (Number.isNaN(ref) ? (m.respaldo_ref ?? 0) : ref) + base;
  }
  return predecirBase(m, fila);
}

function predecirBase(m: ModeloJson, fila: Fila): number {
  switch (m.tipo) {
    case "persistencia": {
      const v = valor(fila, m.columna);
      return Number.isNaN(v) ? m.respaldo : v;
    }
    case "ridge": {
      let total = m.intercepto;
      m.numericas.forEach((col, i) => {
        const bruto = valor(fila, col);
        const v = Number.isNaN(bruto) ? m.medianas[i] : bruto;
        total += ((v - m.medias[i]) / m.escalas[i]) * m.coef[i];
      });
      const hora = valor(fila, "hora");
      m.horas.forEach((h, j) => {
        if (hora === h) total += m.coef[m.numericas.length + j];
      });
      return total;
    }
    case "gradient_boosting": {
      const x = m.variables.map((c) => valor(fila, c));
      let total = m.inicial;
      for (const a of m.arboles) {
        let nodo = 0;
        while (a.izq[nodo] !== -1) {
          const v = x[a.variable[nodo]];
          const izquierda = Number.isNaN(v) ? a.nan_izq[nodo] === 1 : v <= a.umbral[nodo];
          nodo = izquierda ? a.izq[nodo] : a.der[nodo];
        }
        total += a.valor[nodo];
      }
      return total;
    }
  }
}

export interface PrecioHora {
  hora: number;
  prediccion: number;
  inferior: number;
  superior: number;
}

/** Curva de un día: una predicción con su intervalo por cada fila (hora). */
export function curva(m: ModeloJson, filas: Fila[]): PrecioHora[] {
  return filas.map((fila) => {
    const hora = valor(fila, "hora");
    const p = predecir(m, fila);
    const ancho = m.q90_hora[hora] ?? Math.max(...m.q90_hora);
    return { hora, prediccion: p, inferior: p - ancho, superior: p + ancho };
  });
}

/** Hora de inicio del bloque de `k` horas seguidas más barato. */
export function mejorBloque(precios: number[], k: number): { inicio: number; media: number } {
  let mejor = { inicio: 0, media: Infinity };
  for (let i = 0; i + k <= precios.length; i++) {
    const media = precios.slice(i, i + k).reduce((a, b) => a + b, 0) / k;
    if (media < mejor.media) mejor = { inicio: i, media };
  }
  return mejor;
}

/**
 * Variables que el simulador deja mover y cómo se aplican. Cada ajuste es un
 * factor o un incremento sobre la previsión real de mañana, y se propaga a las
 * columnas derivadas (la media del día, la distancia a 18 °C) para que el
 * modelo vea un escenario coherente.
 */
export interface Escenario {
  /** Factor sobre el viento previsto (1 = sin cambios). */
  viento: number;
  /** Factor sobre la radiación solar prevista. */
  sol: number;
  /** Grados que se suman a la temperatura prevista. */
  temperatura: number;
  /** Factor sobre el precio del gas. */
  gas: number;
}

export const ESCENARIO_BASE: Escenario = { viento: 1, sol: 1, temperatura: 0, gas: 1 };

export function aplicarEscenario(filas: Fila[], e: Escenario): Fila[] {
  const multiplicar = (v: number | null, f: number) => (v === null ? null : v * f);
  const sumar = (v: number | null, d: number) => (v === null ? null : v + d);
  return filas.map((f) => {
    const temperatura = sumar(f.temperatura, e.temperatura);
    return {
      ...f,
      viento: multiplicar(f.viento, e.viento),
      viento_dia: multiplicar(f.viento_dia, e.viento),
      radiacion: multiplicar(f.radiacion, e.sol),
      radiacion_dia: multiplicar(f.radiacion_dia, e.sol),
      temperatura,
      temperatura_dia: sumar(f.temperatura_dia, e.temperatura),
      temperatura_desvio: temperatura === null ? null : Math.abs(temperatura - 18),
      precio_gas_2d: multiplicar(f.precio_gas_2d, e.gas),
    };
  });
}
