"use client";

import { useMemo, useState } from "react";

import { decimal, entero, porcentaje } from "@/lib/formato";
import { mejorBloque } from "@/lib/modelo";

interface Props {
  precios: number[];
  /** Hora a la que se consumiría sin mirar los precios (turno de mañana). */
  inicioHabitual?: number;
}

const hora = (h: number) => `${String(h).padStart(2, "0")}:00`;

/**
 * Dónde colocar un consumo flexible mañana: el bloque de horas seguidas más
 * barato según la previsión, y lo que cuesta frente a hacerlo en el horario
 * habitual. Cuenta en €/MWh del mercado mayorista (sin peajes ni impuestos).
 */
export default function Planificador({ precios, inicioHabitual = 9 }: Props) {
  const [horas, setHoras] = useState(4);
  const [mwh, setMwh] = useState(2);

  const calculo = useMemo(() => {
    const mejor = mejorBloque(precios, horas);
    const habitual =
      precios.slice(inicioHabitual, inicioHabitual + horas).reduce((a, b) => a + b, 0) / horas;
    const peor = -mejorBloque(
      precios.map((p) => -p),
      horas,
    ).media;
    return { mejor, habitual, peor };
  }, [precios, horas, inicioHabitual]);

  const ahorro = (calculo.habitual - calculo.mejor.media) * mwh;
  const fin = calculo.mejor.inicio + horas;

  return (
    <section className="panel" aria-labelledby="planificador">
      <h2 id="planificador">¿Cuándo consumir mañana?</h2>
      <p className="nota">
        Para un consumo que se puede mover: una máquina, una depuradora, la carga de una flota
        eléctrica. Elige cuánto dura y cuánta energía gasta.
      </p>
      <div className="rejilla-estrecha">
        <div className="campo">
          <label htmlFor="horas">Horas seguidas</label>
          <input
            id="horas"
            type="range"
            min={1}
            max={8}
            value={horas}
            onChange={(e) => setHoras(Number(e.target.value))}
          />
          <span className="nota">{horas} h</span>
        </div>
        <div className="campo">
          <label htmlFor="mwh">Energía (MWh)</label>
          <input
            id="mwh"
            type="number"
            min={0.1}
            max={1000}
            step={0.1}
            value={mwh}
            onChange={(e) => setMwh(Math.max(0, Number(e.target.value) || 0))}
          />
        </div>
      </div>
      <p className="veredicto barato" aria-live="polite">
        <strong>
          De {hora(calculo.mejor.inicio)} a {hora(fin % 24 === 0 ? 24 : fin)}
        </strong>
        : {decimal(calculo.mejor.media)} €/MWh previstos.{" "}
        {ahorro > 0.5 ? (
          <>
            Frente al horario de {hora(inicioHabitual)} a {hora(inicioHabitual + horas)} (
            {decimal(calculo.habitual)} €/MWh) ahorra unos <strong>{entero(ahorro)} €</strong> (
            {porcentaje(1 - calculo.mejor.media / calculo.habitual)}).
          </>
        ) : (
          <>El horario habitual ya cae en las horas baratas.</>
        )}
      </p>
      <p className="nota">
        En el peor bloque se pagarían {decimal(calculo.peor)} €/MWh. Es una previsión: el precio
        real puede moverse dentro del margen del gráfico.
      </p>
    </section>
  );
}
