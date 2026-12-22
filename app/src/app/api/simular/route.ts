/** POST /api/simular — curva de mañana con el tiempo o el gas cambiados.

Recibe factores sobre la previsión real ({ viento, sol, temperatura, gas }),
los aplica a las variables de mañana y evalúa el modelo en el servidor:
el modelo pesa varios MB y no tiene sentido mandarlo al navegador.
*/

import { NextResponse } from "next/server";

import { datosModelo, datosPrevision } from "@/lib/datos";
import { aplicarEscenario, curva, ESCENARIO_BASE } from "@/lib/modelo";
import { validarEscenario } from "@/lib/validacion";

export async function POST(request: Request) {
  let cuerpo: unknown;
  try {
    cuerpo = await request.json();
  } catch {
    return NextResponse.json({ error: "El cuerpo tiene que ser JSON válido." }, { status: 400 });
  }
  const escenario = validarEscenario(cuerpo);
  if (!escenario.ok) return NextResponse.json({ error: escenario.error }, { status: 400 });

  let datos;
  try {
    datos = await Promise.all([datosPrevision(), datosModelo()]);
  } catch {
    return NextResponse.json(
      { error: "Faltan los datos del modelo. Ejecuta `python -m radar.exportar`." },
      { status: 503 },
    );
  }
  const [{ prevision }, { modelo }] = datos;
  return NextResponse.json({
    fecha: prevision.fecha,
    base: curva(modelo, aplicarEscenario(prevision.entradas, ESCENARIO_BASE)),
    escenario: curva(modelo, aplicarEscenario(prevision.entradas, escenario.valor)),
  });
}
