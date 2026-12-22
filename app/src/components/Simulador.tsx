"use client";

import { useEffect, useState } from "react";

import Grafico from "@/components/Grafico";
import { decimal, porcentaje } from "@/lib/formato";
import { ESCENARIO_BASE, type Escenario, type PrecioHora } from "@/lib/modelo";
import { LIMITES } from "@/lib/validacion";

interface Respuesta {
  base: PrecioHora[];
  escenario: PrecioHora[];
}

const hora = (h: number) => `${String(h).padStart(2, "0")}:00`;

const CONTROLES: {
  clave: keyof Escenario;
  etiqueta: string;
  paso: number;
  texto: (v: number) => string;
}[] = [
  {
    clave: "viento",
    etiqueta: "Viento en las zonas eólicas",
    paso: 0.05,
    texto: (v) => `${porcentaje(v)} del previsto`,
  },
  {
    clave: "sol",
    etiqueta: "Sol en las zonas solares",
    paso: 0.05,
    texto: (v) => `${porcentaje(v)} del previsto`,
  },
  {
    clave: "temperatura",
    etiqueta: "Temperatura",
    paso: 0.5,
    texto: (v) => `${v > 0 ? "+" : ""}${decimal(v)} °C sobre la prevista`,
  },
  {
    clave: "gas",
    etiqueta: "Precio del gas",
    paso: 0.05,
    texto: (v) => `${porcentaje(v)} del actual`,
  },
];

const PRESETS: { nombre: string; escenario: Escenario }[] = [
  { nombre: "Previsión real", escenario: ESCENARIO_BASE },
  {
    nombre: "Ola de frío sin viento",
    escenario: { viento: 0.3, sol: 0.8, temperatura: -6, gas: 1 },
  },
  { nombre: "Temporal de viento", escenario: { viento: 2, sol: 1, temperatura: 0, gas: 1 } },
  { nombre: "Día nublado", escenario: { viento: 1, sol: 0.3, temperatura: 0, gas: 1 } },
  { nombre: "Crisis del gas (×2)", escenario: { viento: 1, sol: 1, temperatura: 0, gas: 2 } },
];

const media = (c: PrecioHora[]) => c.reduce((a, h) => a + h.prediccion, 0) / c.length;

export default function Simulador({ fecha }: { fecha: string }) {
  const [escenario, setEscenario] = useState<Escenario>(ESCENARIO_BASE);
  const [respuesta, setRespuesta] = useState<Respuesta | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    // Espera a que el usuario suelte el control antes de pedir la curva.
    const control = new AbortController();
    const espera = setTimeout(async () => {
      try {
        const r = await fetch("/api/simular", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(escenario),
          signal: control.signal,
        });
        const cuerpo = await r.json();
        if (!r.ok) throw new Error(cuerpo.error ?? `Error ${r.status}`);
        setRespuesta(cuerpo);
        setError(null);
      } catch (e) {
        if (!control.signal.aborted) setError((e as Error).message);
      }
    }, 250);
    return () => {
      clearTimeout(espera);
      control.abort();
    };
  }, [escenario]);

  const cambio = respuesta ? media(respuesta.escenario) / media(respuesta.base) - 1 : 0;

  return (
    <div className="dos-columnas">
      <section className="panel" aria-labelledby="controles">
        <h2 id="controles">Escenario para el {fecha}</h2>
        <div className="casos">
          {PRESETS.map((p) => (
            <button key={p.nombre} className="caso" onClick={() => setEscenario(p.escenario)}>
              <span className="caso-nombre">{p.nombre}</span>
            </button>
          ))}
        </div>
        {CONTROLES.map((c) => (
          <div className="campo" key={c.clave}>
            <label htmlFor={c.clave}>{c.etiqueta}</label>
            <input
              id={c.clave}
              type="range"
              min={LIMITES[c.clave].min}
              max={LIMITES[c.clave].max}
              step={c.paso}
              value={escenario[c.clave]}
              onChange={(e) => setEscenario({ ...escenario, [c.clave]: Number(e.target.value) })}
            />
            <span className="nota">{c.texto(escenario[c.clave])}</span>
          </div>
        ))}
      </section>

      <section className="panel" aria-labelledby="resultado" aria-live="polite">
        <h2 id="resultado">Precio previsto</h2>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        {respuesta && (
          <>
            <p
              className={`veredicto ${cambio > 0.02 ? "caro" : cambio < -0.02 ? "barato" : "en_linea"}`}
            >
              <strong>{decimal(media(respuesta.escenario))} €/MWh de media</strong> frente a{" "}
              {decimal(media(respuesta.base))} con la previsión real ({cambio >= 0 ? "+" : "−"}
              {porcentaje(Math.abs(cambio))}).
            </p>
            <Grafico
              tipo="line"
              etiquetas={respuesta.base.map((h) => hora(h.hora))}
              ejeY="€/MWh"
              series={[
                {
                  etiqueta: "Previsión real",
                  valores: respuesta.base.map((h) => h.prediccion),
                  color: "#8a94a6",
                  discontinua: true,
                },
                {
                  etiqueta: "Escenario",
                  valores: respuesta.escenario.map((h) => h.prediccion),
                  color: "#1d5fc4",
                },
              ]}
              resumen="Curva de precio prevista con la previsión real y con el escenario elegido."
            />
          </>
        )}
      </section>
    </div>
  );
}
