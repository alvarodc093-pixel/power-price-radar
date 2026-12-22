import Link from "next/link";

import Grafico from "@/components/Grafico";
import Planificador from "@/components/Planificador";
import SinDatos from "@/components/SinDatos";
import { datosModelo, datosPrevision } from "@/lib/datos";
import { decimal, fechaLarga, porcentaje } from "@/lib/formato";

// La previsión cambia cada día: la página se regenera como mucho cada media hora.
export const revalidate = 1800;

const hora = (h: number) => `${String(h).padStart(2, "0")}:00`;

export default async function Manana() {
  let datos;
  try {
    datos = await Promise.all([datosPrevision(), datosModelo()]);
  } catch {
    return <SinDatos titulo="Precio de la luz mañana" />;
  }
  const [{ prevision, enVivo }, modelo] = datos;
  const { resumen, horas, seguimiento } = prevision;
  const etiquetas = horas.map((h) => hora(h.hora));
  const cambio = resumen.cambio_vs_hoy;
  const metricas = modelo.metricas_test;
  const hoy = modelo.candidatos_test.igual_que_hoy;

  return (
    <>
      <section className="portada">
        <p className="nota">
          {enVivo ? "Previsión del día" : "Última previsión incluida en la app"} · generada el{" "}
          {new Date(prevision.generado_en).toLocaleString("es-ES", {
            dateStyle: "medium",
            timeStyle: "short",
            timeZone: "Europe/Madrid",
          })}
        </p>
        <h1>Precio de la electricidad el {fechaLarga(prevision.fecha)}</h1>
        <p className="entradilla">
          Previsión hora a hora del mercado diario de OMIE hecha por la mañana, antes de que se
          cierre la subasta, con los precios de hoy, la previsión del tiempo y el gas. La banda
          marca el margen en el que cae el precio real 9 de cada 10 veces.
        </p>
      </section>

      <div className="rejilla">
        <div className="panel">
          <div className="etiqueta">Precio medio previsto</div>
          <div className="cifra">{decimal(resumen.media)} €/MWh</div>
          {cambio !== undefined && (
            <div className="nota">
              {cambio >= 0 ? "▲" : "▼"} {porcentaje(Math.abs(cambio))}{" "}
              {cambio >= 0 ? "más caro" : "más barato"} que hoy ({decimal(resumen.media_hoy!)})
            </div>
          )}
        </div>
        <div className="panel">
          <div className="etiqueta">Hora más barata</div>
          <div className="cifra">{hora(resumen.hora_min)}</div>
          <div className="nota">
            {decimal(horas.find((h) => h.hora === resumen.hora_min)?.prediccion ?? 0)} €/MWh
            {resumen.horas_cero > 0 && ` · ${resumen.horas_cero} h a cero o menos`}
          </div>
        </div>
        <div className="panel">
          <div className="etiqueta">Hora más cara</div>
          <div className="cifra">{hora(resumen.hora_max)}</div>
          <div className="nota">
            {decimal(horas.find((h) => h.hora === resumen.hora_max)?.prediccion ?? 0)} €/MWh
          </div>
        </div>
        {resumen.mejor_bloque && (
          <div className="panel">
            <div className="etiqueta">Mejor bloque de 4 horas</div>
            <div className="cifra">
              {hora(resumen.mejor_bloque.inicio)}–{hora(resumen.mejor_bloque.fin)}
            </div>
            <div className="nota">{decimal(resumen.mejor_bloque.precio)} €/MWh de media</div>
          </div>
        )}
      </div>

      <section className="panel">
        <h2>Curva prevista</h2>
        <Grafico
          tipo="line"
          etiquetas={etiquetas}
          ejeY="€/MWh"
          series={[
            {
              etiqueta: "Margen del 90 %",
              valores: horas.map((h) => h.superior),
              color: "#1d5fc4",
              rellenarHasta: 1,
            },
            {
              etiqueta: "Inferior",
              valores: horas.map((h) => h.inferior),
              color: "#1d5fc4",
              rellenarHasta: 0,
              enLeyenda: false,
            },
            {
              etiqueta: "Previsión de mañana",
              valores: horas.map((h) => h.prediccion),
              color: "#1d5fc4",
            },
            {
              etiqueta: "Precio de hoy",
              valores: horas.map((h) => h.precio_hoy),
              color: "#8a94a6",
              discontinua: true,
            },
          ]}
          resumen={`Precio previsto para mañana por horas: mínimo a las ${hora(resumen.hora_min)} y máximo a las ${hora(resumen.hora_max)}, con una media de ${decimal(resumen.media)} €/MWh.`}
        />
      </section>

      <Planificador precios={horas.map((h) => h.prediccion)} />

      <section className="panel">
        <h2>¿Acierta?</h2>
        <p>
          En 2026, prediciendo cada mes con un modelo entrenado solo con los meses anteriores, se
          equivocó de media <strong>{decimal(metricas.mae)} €/MWh</strong> por hora; suponer que
          mañana será igual que hoy se equivoca {decimal(hoy.mae)} €/MWh: el modelo reduce el error
          un {porcentaje(metricas.mejora_vs_hoy)}. El margen del 90 % calibrado con 2025 contuvo el
          precio real en el {porcentaje(metricas.cobertura_90, 1)} de las horas; el de hoy se
          recalibra con el último semestre. <Link href="/metodologia">Cómo se comprobó</Link>.
        </p>
        {seguimiento.dias > 0 && (
          <>
            <p className="nota">
              Previsiones de los últimos {seguimiento.dias} días frente al precio que publicó OMIE
              (media diaria): error medio de {decimal(seguimiento.mae ?? 0)} €/MWh por hora.
            </p>
            <Grafico
              tipo="line"
              etiquetas={seguimiento.por_dia.map((d) => d.fecha.slice(5))}
              ejeY="€/MWh"
              series={[
                {
                  etiqueta: "Precio real",
                  valores: seguimiento.por_dia.map((d) => d.precio_medio),
                  color: "#18201a",
                },
                {
                  etiqueta: "Previsión",
                  valores: seguimiento.por_dia.map((d) => d.prediccion_media),
                  color: "#1d5fc4",
                  discontinua: true,
                },
              ]}
              resumen={`Precio medio diario previsto y real de los últimos ${seguimiento.dias} días.`}
            />
          </>
        )}
      </section>
    </>
  );
}
