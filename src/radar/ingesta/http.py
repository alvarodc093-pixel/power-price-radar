"""Cliente HTTP con pausa entre peticiones y reintentos.

Las cuatro fuentes son públicas y sin clave, pero tienen límites razonables:
OMIE y MIBGAS sirven ficheros desde su web, REE pide no saturar su API y
Open-Meteo pondera cada llamada por días y puntos pedidos y limita las
llamadas por minuto. Un 429 se espera lo que diga `Retry-After` (o un minuto)
sin gastar intentos; los 5xx y los errores de red se reintentan con espera
creciente antes de dar el dato por perdido.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

import requests

from radar.config import USER_AGENT

logger = logging.getLogger(__name__)

INTENTOS = 4
ESPERA_BASE_S = 2.0
ESPERA_MAX_S = 600.0
ESPERAS_429 = 8  # esperas por límite de peticiones, aparte de los intentos
ESPERA_429_S = 65.0  # Open-Meteo cuenta por minuto: esperar uno entero basta


class ErrorFuente(RuntimeError):
    """La fuente no devolvió un dato utilizable tras agotar los reintentos."""

    def __init__(self, mensaje: str, estado: int | None = None) -> None:
        super().__init__(mensaje)
        self.estado = estado


class ClienteHttp:
    def __init__(self, pausa_s: float = 0.0, timeout_s: int = 120) -> None:
        self._pausa_s = pausa_s
        self._timeout_s = timeout_s
        self._ultima = 0.0
        self._cerrojo = threading.Lock()  # la pausa vale también entre hilos
        self._sesion = requests.Session()
        self._sesion.headers["User-Agent"] = USER_AGENT

    def get(self, url: str, params: dict[str, Any] | None = None) -> requests.Response:
        """GET con reintentos; devuelve la respuesta si el código es < 400."""
        motivo = "sin detalle"
        intento = 0
        esperas = 0
        while intento < INTENTOS:
            self._esperar_turno()
            try:
                resp = self._sesion.get(url, params=params, timeout=self._timeout_s)
            except requests.RequestException as exc:
                motivo = f"red: {exc}"
            else:
                if resp.status_code < 400:
                    return resp
                if resp.status_code == 429 and esperas < ESPERAS_429:
                    espera = _espera_429(resp)
                    logger.warning(
                        "Límite de peticiones en %s, espero %.0f s", url, espera
                    )
                    time.sleep(espera)
                    esperas += 1
                    continue
                if resp.status_code < 500:
                    # Otro 4xx: la petición está mal y reintentar no lo arregla.
                    raise ErrorFuente(
                        f"HTTP {resp.status_code} en {url}: {resp.text[:300]}",
                        estado=resp.status_code,
                    )
                motivo = f"HTTP {resp.status_code}"
            logger.warning(
                "Intento %d/%d fallido en %s (%s)", intento + 1, INTENTOS, url, motivo
            )
            time.sleep(ESPERA_BASE_S * 2**intento)
            intento += 1
        raise ErrorFuente(f"{url}: {motivo} tras {INTENTOS} intentos")

    def _esperar_turno(self) -> None:
        with self._cerrojo:
            restante = self._pausa_s - (time.monotonic() - self._ultima)
            if restante > 0:
                time.sleep(restante)
            self._ultima = time.monotonic()


def _espera_429(resp: requests.Response) -> float:
    valor = resp.headers.get("Retry-After", "").strip()
    if valor.isdigit():
        return min(float(valor), ESPERA_MAX_S)
    return ESPERA_429_S
