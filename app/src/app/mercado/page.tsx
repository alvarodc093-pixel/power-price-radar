import type { Metadata } from "next";

import Grafico from "@/components/Grafico";
import SinDatos from "@/components/SinDatos";
import { datosMercado } from "@/lib/datos";
import { decimal, entero, fecha, mesCorto, porcentaje } from "@/lib/formato";

export const metadata: Metadata = { title: "Mercado" };

const COLORES_ANIO = ["#8a94a6", "#b3402a", "#8a6d00", "#1e7a52", "#1d5fc4"];
const hora = (h: number) => `${String(h).padStart(2, "0")}:00`;

export default async function Mercado() {
  let d;
  try {
    d = await datosMercado();
  } catch {
    return <SinDatos titulo="El mercado eléctrico desde 2023" />;
  }
  const anios = d.por_anio;
  const primero = anios[0];
  const ultimo = anios[anios.length - 1];
  const relacionesAnios = Object.keys(d.relaciones).sort();
  const gasPrimero = d.relaciones[relacionesAnios[0]];
  const gasUltimo = d.relaciones[relacionesAnios[relacionesAnios.length - 1]];
  const primavera = (anio: string) =>
    d.perfil_horario
      .filter((p) => p.anio === anio && p.estacion === "Primavera")
      .sort((a, b) => a.hora - b.hora);
  const renovable = d.precio_por_renovable;
  const e = d.estrategias;

  return (
    <>
      <h1>El mercado eléctrico desde 2023</h1>
      <p className="entradilla">
        Lo que hay que entender antes de prever un precio: de {fecha(d.rango.desde)} a{" "}
        {fecha(d.rango.hasta)}, {entero(anios.reduce((a, x) => a + x.horas, 0))} horas del mercado
        diario español.
      </p>

      <div className="hallazgos">
        <section className="panel">
          <h2>1. Cada vez más horas a cero</h2>
          <p>
            En {primero.anio} el precio casó a cero o por debajo en {entero(primero.horas_cero)}{" "}
            horas ({porcentaje(primero.pct_horas_cero / 100, 1)}); en {ultimo.anio}, en{" "}
            <strong>{entero(ultimo.horas_cero)}</strong> (
            {porcentaje(ultimo.pct_horas_cero / 100, 1)}). Las negativas, que no existían en{" "}
            {primero.anio}, fueron {entero(ultimo.horas_negativas)}. Son horas de sol y viento en
            las que sobra energía renovable que no se puede almacenar.
          </p>
          <Grafico
            tipo="bar"
            etiquetas={d.mensual.map((m) => mesCorto(m.mes))}
            ejeY="horas"
            series={[
              {
                etiqueta: "Horas a cero o menos",
                valores: d.mensual.map((m) => m.horas_cero),
                color: "#1e7a52",
              },
            ]}
            resumen={`Horas a precio cero o negativo por mes, de ${primero.anio} a ${ultimo.anio}: se concentran en primavera y crecen cada año.`}
          />
        </section>

        <section className="panel">
          <h2>2. La «curva de pato»: el mediodía ya es lo más barato</h2>
          <p>
            En primavera de {ultimo.anio} la hora más barata del día fue, de media, la de las{" "}
            <strong>{hora(d.hora_mas_barata_primavera ?? 14)}</strong>: la solar hunde el precio a
            mediodía y la punta se va a la tarde, cuando el sol se pone y entran el gas y la
            hidráulica. Para quien puede mover su consumo, la vieja regla de «la noche es barata» ya
            no sirve.
          </p>
          <Grafico
            tipo="line"
            etiquetas={Array.from({ length: 24 }, (_, h) => hora(h))}
            ejeY="€/MWh"
            series={anios.map((a, i) => ({
              etiqueta: `Primavera ${a.anio}`,
              valores: primavera(a.anio).map((p) => p.precio_medio),
              color: COLORES_ANIO[(i + COLORES_ANIO.length - anios.length) % COLORES_ANIO.length],
            }))}
            resumen="Precio medio por hora en primavera, un año por línea: el valle del mediodía se hace más profundo cada año."
          />
        </section>

        <section className="panel">
          <h2>3. El gas marca el nivel; el viento y el sol, el día</h2>
          <p>
            La correlación entre el precio diario de la electricidad y el del gas fue de{" "}
            {decimal(gasPrimero.gas, 2)} en {relacionesAnios[0]} y de{" "}
            <strong>{decimal(gasUltimo.gas, 2)}</strong> en{" "}
            {relacionesAnios[relacionesAnios.length - 1]} (Spearman): pesa mucho cuando el gas se
            mueve y poco cuando está estable. La de la cuota renovable es fuerte todos los años (
            {decimal(gasUltimo.renovable, 2)} en el último): los días con mucha renovable son
            baratos tenga el gas el precio que tenga. Por eso el modelo necesita la previsión del
            tiempo, no solo el gas.
          </p>
          <Grafico
            tipo="bar"
            etiquetas={renovable.map((r) => `${decimal(r.renovable_pct, 0)} %`)}
            ejeX="Generación renovable del día"
            ejeY="€/MWh"
            series={[
              {
                etiqueta: "Precio medio del día",
                valores: renovable.map((r) => r.precio_medio),
                color: "#1d5fc4",
              },
            ]}
            resumen="Precio medio diario según la cuota renovable del día, en tramos con el mismo número de días: cuanta más renovable, más barato."
          />
        </section>

        <section className="panel">
          <h2>4. Un día cada vez más desigual</h2>
          <p>
            La diferencia media entre la hora más cara y la más barata del día pasó de{" "}
            {decimal(primero.spread_medio)} €/MWh en {primero.anio} a{" "}
            <strong>{decimal(ultimo.spread_medio)} €/MWh</strong> en {ultimo.anio}. Ese diferencial
            es el negocio de una batería: en 2026, con la previsión del día anterior, una de 1 MW y
            4 MWh habría ganado {entero(e.bateria_margen_eur.radar)} € ({" "}
            {porcentaje(e.captura_bateria.radar ?? 0)} de lo máximo posible).
          </p>
          <table>
            <caption>Resumen por año</caption>
            <thead>
              <tr>
                <th>Año</th>
                <th className="num">Precio medio</th>
                <th className="num">Gas</th>
                <th className="num">Renovable</th>
                <th className="num">Horas a cero</th>
                <th className="num">Diferencial diario</th>
              </tr>
            </thead>
            <tbody>
              {anios.map((a) => (
                <tr key={a.anio}>
                  <td>{a.anio}</td>
                  <td className="num">{decimal(a.precio_medio)} €</td>
                  <td className="num">{decimal(a.gas_medio)} €</td>
                  <td className="num">{decimal(a.renovable_pct)} %</td>
                  <td className="num">{entero(a.horas_cero)}</td>
                  <td className="num">{decimal(a.spread_medio)} €</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="nota">
            Día más caro: {fecha(d.dias_destacados.mas_caro.fecha)} (
            {decimal(d.dias_destacados.mas_caro.precio_medio)} €/MWh de media). Día más barato:{" "}
            {fecha(d.dias_destacados.mas_barato.fecha)} (
            {decimal(d.dias_destacados.mas_barato.precio_medio)} €/MWh). Más horas a cero en un día:{" "}
            {d.dias_destacados.mas_horas_cero.horas_cero}, el{" "}
            {fecha(d.dias_destacados.mas_horas_cero.fecha)}.
          </p>
        </section>
      </div>
    </>
  );
}
