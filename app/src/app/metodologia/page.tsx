import type { Metadata } from "next";

import Grafico from "@/components/Grafico";
import SinDatos from "@/components/SinDatos";
import { datosMercado, datosModelo } from "@/lib/datos";
import { decimal, entero, fecha, mesCorto, porcentaje } from "@/lib/formato";

export const metadata: Metadata = { title: "Metodología" };

const hora = (h: number) => `${String(h).padStart(2, "0")}:00`;

export default async function Metodologia() {
  let datos;
  try {
    datos = await Promise.all([datosModelo(), datosMercado()]);
  } catch {
    return <SinDatos titulo="Cómo se hizo y cómo se comprobó" />;
  }
  const [m, mercado] = datos;
  const t = m.metricas_test;
  const e = mercado.estrategias;
  const orden = Object.entries(m.candidatos_test).sort((a, b) => a[1].mae - b[1].mae);
  const maxImportancia = Math.max(...m.importancias.map((i) => i.aumento_mae));
  const horaPeor = m.error_por_hora.reduce((a, b) => (b.error > a.error ? b : a));
  const horaMejor = m.error_por_hora.reduce((a, b) => (b.error < a.error ? b : a));

  return (
    <>
      <h1>Cómo se hizo y cómo se comprobó</h1>
      <p className="entradilla">
        Una previsión solo vale si se compara con algo más simple y se mide en datos que el modelo
        no ha visto. Aquí, el año {m.periodos.test[0].slice(0, 4)} entero.
      </p>

      <section className="panel">
        <h2>1. Qué se sabe por la mañana</h2>
        <p>
          OMIE casa el mercado de mañana a las 12:00 y publica los precios hacia las 13:00. La
          previsión se hace antes, así que cada variable del modelo usa solo lo que existe a esa
          hora:
        </p>
        <ul className="guia">
          <li>
            <strong>Precios</strong>: los de hoy (publicados ayer) y los de hace una semana, a la
            misma hora.
          </li>
          <li>
            <strong>Sistema</strong>: demanda y mix de generación de ayer (REE) y la última sesión
            de gas cerrada (MIBGAS).
          </li>
          <li>
            <strong>Tiempo</strong>: viento, radiación solar y temperatura <em>previstos</em> para
            mañana en 15 puntos (Open-Meteo). Para entrenar se usa el archivo de previsiones, no el
            tiempo que hizo: con el tiempo real el modelo aprendería de algo que nadie sabía la
            víspera y parecería mejor de lo que es.
          </li>
          <li>
            <strong>Calendario</strong>: hora, día de la semana, festivos nacionales y mes.
          </li>
        </ul>
      </section>

      <section className="panel">
        <h2>2. Partición por fechas y candidatos</h2>
        <p>
          Entrenamiento del {fecha(m.periodos.train[0])} al {fecha(m.periodos.train[1])} (
          {entero(m.tamanos.train)} horas), calibración del intervalo en el segundo semestre de 2025
          ({entero(m.tamanos.calibracion)}) y test del {fecha(m.periodos.test[0])} al{" "}
          {fecha(m.periodos.test[1])} ({entero(m.tamanos.test)}). El candidato se eligió con
          validación cruzada temporal dentro del entrenamiento; el test se usó una sola vez.
        </p>
        <p>
          Calibración y test se recorren <strong>mes a mes</strong>: cada mes se predice con un
          modelo entrenado solo con los meses anteriores, igual que en producción, donde se
          reentrena cada mes. Y los modelos aprenden la <strong>variación</strong> respecto al
          precio de hoy, no el precio absoluto: en 2026 el gas casi se duplicó y el precio medio
          pasó de 16 €/MWh en febrero a más de 180 en diciembre, un nivel que ningún árbol de
          decisión entrenado en 2025 habría sabido extrapolar.
        </p>
        <table>
          <caption>Error en el test (€/MWh por hora)</caption>
          <thead>
            <tr>
              <th>Candidato</th>
              <th className="num">MAE</th>
              <th className="num">RMSE</th>
              <th className="num">MAE en validación cruzada</th>
            </tr>
          </thead>
          <tbody>
            {orden.map(([nombre, v]) => (
              <tr key={nombre}>
                <td>
                  {m.nombres[nombre]}
                  {nombre === m.elegido && <span className="chip elegido">elegido</span>}
                </td>
                <td className="num">{decimal(v.mae, 2)}</td>
                <td className="num">{decimal(v.rmse, 2)}</td>
                <td className="num">
                  {m.cv_mae[nombre] ? decimal(m.cv_mae[nombre].mean, 2) : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p>
          El {m.nombres[m.elegido].toLowerCase()} se equivoca{" "}
          <strong>{decimal(t.mae, 2)} €/MWh</strong> por hora de media: un{" "}
          {porcentaje(t.mejora_vs_hoy)} menos que suponer que mañana será igual que hoy, la
          referencia que usa cualquiera que mira la web de OMIE.
        </p>
      </section>

      <section className="panel">
        <h2>3. Dónde se equivoca</h2>
        <p>
          El error depende de la hora: es menor a las {hora(horaMejor.hora)} (
          {decimal(horaMejor.error)} €/MWh) y mayor a las {hora(horaPeor.hora)} (
          {decimal(horaPeor.error)}). Por eso el margen del 90 % no es fijo: se calibra hora a hora
          con los errores de la calibración (conformal). En el test contuvo el precio real en el{" "}
          <strong>{porcentaje(t.cobertura_90, 1)}</strong> de las horas, menos del 90 % porque la
          volatilidad de 2026 superó a la de 2025; por eso la previsión diaria usa un margen
          recalibrado con los errores de los últimos seis meses.
        </p>
        <Grafico
          tipo="bar"
          etiquetas={m.error_por_hora.map((h) => hora(h.hora))}
          ejeY="€/MWh"
          series={[
            {
              etiqueta: m.nombres[m.elegido],
              valores: m.error_por_hora.map((h) => h.error),
              color: "#1d5fc4",
            },
            {
              etiqueta: "Igual que hoy",
              valores: m.error_por_hora.map((h) => h.error_hoy),
              color: "#8a94a6",
            },
          ]}
          resumen="Error medio por hora del día del modelo y de copiar el precio de hoy."
        />
        <Grafico
          tipo="line"
          etiquetas={m.error_por_mes.map((x) => mesCorto(x.mes))}
          ejeY="€/MWh"
          series={[
            {
              etiqueta: `Error de ${m.nombres[m.elegido].toLowerCase()}`,
              valores: m.error_por_mes.map((x) => x.error),
              color: "#1d5fc4",
            },
            {
              etiqueta: "Error de «igual que hoy»",
              valores: m.error_por_mes.map((x) => x.error_hoy),
              color: "#8a94a6",
            },
            {
              etiqueta: "Precio medio",
              valores: m.error_por_mes.map((x) => x.precio_medio),
              color: "#8a6d00",
              discontinua: true,
            },
          ]}
          resumen="Error medio por mes en el test, junto al precio medio de cada mes."
        />
      </section>

      <section className="panel">
        <h2>4. Qué mira el modelo</h2>
        <p>
          Cuánto empeora el error del test si se desordena cada variable (importancia por
          permutación): las que más pesan son las que el modelo no puede sustituir por otras.
        </p>
        <ul className="barras">
          {m.importancias.slice(0, 10).map((i) => (
            <li key={i.variable}>
              <span>{i.etiqueta}</span>
              <span className="barra-pista">
                <span
                  className="barra"
                  style={{ width: `${Math.max(2, (i.aumento_mae / maxImportancia) * 100)}%` }}
                />
              </span>
              <span className="barra-valor">+{decimal(i.aumento_mae, 1)} €</span>
            </li>
          ))}
        </ul>
      </section>

      <section className="panel">
        <h2>5. Cuánto vale</h2>
        <p>
          Simulación sobre los {e.dias} días completos del test. Un consumo flexible de{" "}
          {e.horas_bloque} horas que se coloca cada día en el bloque más barato según la previsión
          paga {decimal(e.consumo_eur_mwh.radar)} €/MWh, frente a {decimal(e.consumo_eur_mwh.fijo)}{" "}
          en un turno fijo de 9:00 a 13:00 y {decimal(e.consumo_eur_mwh.perfecta)} si se supiera el
          precio de antemano: captura el <strong>{porcentaje(e.captura_consumo.radar ?? 0)}</strong>{" "}
          del ahorro posible ({porcentaje(e.captura_consumo.hoy ?? 0)} decidiendo con los precios de
          hoy). Por cada MW son unos {entero(e.ahorro_anual_eur_por_mw.radar)} € al año.
        </p>
        <p>
          Una batería de 1 MW y {e.horas_bloque} MWh que carga y descarga una vez al día con la
          previsión gana {entero(e.bateria_margen_eur.radar)} € en el año (
          {porcentaje(e.captura_bateria.radar ?? 0)} del máximo; con los precios de hoy,{" "}
          {porcentaje(e.captura_bateria.hoy ?? 0)}).
        </p>
      </section>

      <section className="panel">
        <h2>6. Límites</h2>
        <ul className="guia">
          <li>
            Es el precio mayorista: la factura de un hogar con PVPC suma peajes, cargos e impuestos,
            y una tarifa fija no cambia con la hora.
          </li>
          <li>
            Desde octubre de 2025 el mercado casa cuartos de hora; la previsión da la media de cada
            hora.
          </li>
          <li>
            El pronóstico meteorológico de producción y el archivo de previsiones pueden venir de
            modelos distintos; el error real puede ser algo mayor que el del test. El seguimiento
            diario de la portada lo mide.
          </li>
          <li>
            El margen del 90 % se recalibra con los errores de los últimos seis meses: si la
            volatilidad cambia de golpe, tarda unas semanas en reflejarlo.
          </li>
          <li>
            No sabe de lo que no está en los datos: averías de centrales, interconexiones o un
            apagón como el del 28 de abril de 2025.
          </li>
        </ul>
      </section>
    </>
  );
}
