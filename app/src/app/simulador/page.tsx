import type { Metadata } from "next";

import Simulador from "@/components/Simulador";
import SinDatos from "@/components/SinDatos";
import { datosPrevision } from "@/lib/datos";
import { fechaLarga } from "@/lib/formato";

export const metadata: Metadata = { title: "¿Y si…?" };
export const revalidate = 1800;

export default async function PaginaSimulador() {
  let prevision;
  try {
    ({ prevision } = await datosPrevision());
  } catch {
    return <SinDatos titulo="¿Y si…?" />;
  }
  return (
    <>
      <h1>¿Y si sopla menos viento?</h1>
      <p className="entradilla">
        Parte de la previsión real de mañana y cambia el tiempo o el gas: el mismo modelo vuelve a
        calcular la curva. Sirve para ver de qué depende el precio, no para predecir un tiempo que
        nadie ha pronosticado.
      </p>
      <Simulador fecha={fechaLarga(prevision.fecha)} />
      <p className="nota">
        El modelo aprendió de 2023 a 2026: fuera de lo que vio (el gas al triple, un sol del 150 %)
        sus árboles se quedan en el valor más extremo que conocen y la curva deja de moverse.
        Tampoco sabe que con menos viento entrarían más ciclos de gas: solo repite las relaciones
        que encontró en los datos.
      </p>
    </>
  );
}
