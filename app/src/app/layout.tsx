import type { Metadata } from "next";
import Link from "next/link";

import Secciones, { Siguiente } from "@/components/Secciones";
import "./globals.css";

const DESCRIPCION =
  "Previsión del precio horario de la electricidad en España para mañana, con su margen de error, y cuánto ahorra usarla para mover consumo o cargar una batería.";

export const metadata: Metadata = {
  metadataBase: new URL("https://power-price-radar.vercel.app"),
  title: { default: "Power Price Radar", template: "%s · Power Price Radar" },
  description: DESCRIPCION,
  openGraph: {
    title: "Power Price Radar",
    description: DESCRIPCION,
    locale: "es_ES",
    type: "website",
  },
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es">
      <body>
        <a className="saltar" href="#contenido">
          Saltar al contenido
        </a>
        <header className="cabecera">
          <div className="contenedor">
            <Link href="/" className="marca">
              Power Price <span>Radar</span>
            </Link>
            <Secciones />
          </div>
        </header>
        <main id="contenido" className="contenedor">
          {children}
          <Siguiente />
        </main>
        <footer className="pie">
          <div className="contenedor">
            Datos públicos de OMIE (mercado diario), Red Eléctrica (REData), MIBGAS y Open-Meteo. El
            precio es el del mercado mayorista en €/MWh, sin peajes, cargos ni impuestos: no es la
            factura de un hogar.
          </div>
        </footer>
      </body>
    </html>
  );
}
