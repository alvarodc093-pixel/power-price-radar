// Prueba de humo: arranca la app compilada (npm run build antes) y recorre
// páginas y API como lo haría un usuario. Sale con código 1 si algo falla.
import { spawn, spawnSync } from "node:child_process";

const PUERTO = 3999;
const BASE = `http://127.0.0.1:${PUERTO}`;
const servidor = spawn(`npx next start -p ${PUERTO}`, { shell: true, stdio: "ignore" });

async function esperarServidor() {
  for (let i = 0; i < 60; i++) {
    try {
      await fetch(BASE);
      return;
    } catch {
      await new Promise((ok) => setTimeout(ok, 500));
    }
  }
  throw new Error("La app no arrancó en 30 s");
}

const fallos = [];
async function comprobar(nombre, peticion, esperado, validar = () => true) {
  const respuesta = await fetch(`${BASE}${peticion.ruta}`, peticion.opciones);
  const texto = await respuesta.text();
  const ok = respuesta.status === esperado && validar(texto);
  console.log(`${ok ? "ok  " : "FALLO"} ${respuesta.status} ${nombre}`);
  if (!ok) fallos.push(nombre);
}

const post = (ruta, cuerpo) => ({
  ruta,
  opciones: {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: typeof cuerpo === "string" ? cuerpo : JSON.stringify(cuerpo),
  },
});

try {
  await esperarServidor();
  const html = (t) => t.includes("Power Price") && !t.includes("No se encuentran los datos");
  await comprobar("mañana", { ruta: "/" }, 200, html);
  await comprobar("simulador", { ruta: "/simulador" }, 200, html);
  await comprobar("mercado", { ruta: "/mercado" }, 200, html);
  await comprobar("metodología", { ruta: "/metodologia" }, 200, html);
  await comprobar("asistente", { ruta: "/asistente" }, 200, html);
  await comprobar("página inexistente", { ruta: "/no-existe" }, 404);

  const base = { viento: 1, sol: 1, temperatura: 0, gas: 1 };
  await comprobar("API simular válida", post("/api/simular", base), 200, (t) => {
    const r = JSON.parse(t);
    return r.base.length >= 23 && r.escenario.length === r.base.length;
  });
  await comprobar(
    "API simular sin viento sube el precio",
    post("/api/simular", { ...base, viento: 0.2 }),
    200,
    (t) => {
      const r = JSON.parse(t);
      const media = (c) => c.reduce((a, h) => a + h.prediccion, 0) / c.length;
      return media(r.escenario) >= media(r.base);
    },
  );
  await comprobar("API simular fuera de rango", post("/api/simular", { ...base, gas: 50 }), 400);
  await comprobar("API simular sin JSON", post("/api/simular", "esto no es json"), 400);
  // Sin Ollama (como en CI) la respuesta trae igualmente las fuentes recuperadas.
  await comprobar(
    "API asistente válida",
    post("/api/asistente", {
      mensajes: [{ rol: "usuario", texto: "¿Qué modelo usa la previsión?" }],
    }),
    200,
    (t) => JSON.parse(t.split("\n")[0]).fuentes.length > 0,
  );
  await comprobar("API asistente sin pregunta", post("/api/asistente", { mensajes: [] }), 400);
} finally {
  // En Windows npx deja procesos hijos: hay que cerrar el árbol entero.
  if (process.platform === "win32") {
    spawnSync("taskkill", ["/pid", String(servidor.pid), "/t", "/f"], { stdio: "ignore" });
  } else {
    servidor.kill();
  }
}

if (fallos.length) {
  console.error(`${fallos.length} comprobaciones fallidas`);
  process.exit(1);
}
console.log("Prueba de humo superada");
