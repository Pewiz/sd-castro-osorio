"""Worker que incrementa el recurso compartido VECES veces.

Cada incremento es leer, esperar un poco (PAUSA, para que la carrera se note)
y escribir valor + 1. Antes de hacerlo pide permiso al coordinador, salvo que
SIN_LOCK=1.

Variables útiles (archivo .env o environment del compose)
- NOMBRE        nombre del worker, por ejemplo worker_1
- VECES         cuántos incrementos hace (20 por defecto)
- PAUSA         segundos entre leer y escribir (0.05)
- SIN_LOCK=1    trabaja sin pedir permiso, para ver la carrera
- CONGELAR_EN   en qué vuelta se congela con el permiso en la mano (0 = nunca)
- CONGELAR_SEG  cuánto dura el congelamiento (8 s), simula una pausa larga del proceso
"""
import os
import time

import Pyro5.errors

from comun import bandera, esperar_ns, esperar_objeto, log, proxy

NOMBRE = os.environ.get("NOMBRE", "worker")
VECES = int(os.environ.get("VECES", "20"))
PAUSA = float(os.environ.get("PAUSA", "0.05"))
SIN_LOCK = bandera("SIN_LOCK")
CONGELAR_EN = int(os.environ.get("CONGELAR_EN", "0"))
CONGELAR_SEG = float(os.environ.get("CONGELAR_SEG", "8"))


def pedir_permiso(coord):
    """Pide el permiso hasta obtenerlo. Si el coordinador no responde, reintenta cada segundo."""
    while True:
        try:
            token = coord.pedir(NOMBRE)
            if token:
                return token
            log(NOMBRE, "esperé demasiado en la fila, vuelvo a pedir")
        except Pyro5.errors.CommunicationError:
            log(NOMBRE, "el coordinador NO RESPONDE, nadie puede entrar. Reintento en 1 s")
            time.sleep(1)
            coord._pyroRelease()


def main():
    esperar_ns(NOMBRE)
    esperar_objeto(NOMBRE, "recurso")
    if not SIN_LOCK:
        esperar_objeto(NOMBRE, "coordinador")
    recurso = proxy("recurso")
    # El coordinador puede hacernos esperar en la fila, así que su timeout es más largo.
    coord = proxy("coordinador", timeout=20)

    log(NOMBRE, f"parto, {VECES} incrementos, {'SIN exclusión mutua' if SIN_LOCK else 'con coordinador'}")
    hechos = 0
    vuelta = 0
    while hechos < VECES:
        vuelta += 1
        token = 0
        if not SIN_LOCK:
            token = pedir_permiso(coord)

        valor = recurso.leer()
        time.sleep(PAUSA)
        if CONGELAR_EN and vuelta == CONGELAR_EN:
            log(NOMBRE, f"me CONGELO {CONGELAR_SEG:g} s con el permiso en la mano (token {token}), después de leer {valor}")
            time.sleep(CONGELAR_SEG)
            log(NOMBRE, f"despierto y escribo {valor + 1}, sin saber que mi arriendo pudo vencer")
        ok = recurso.escribir(valor + 1, NOMBRE, token)
        if ok:
            hechos += 1
        else:
            log(NOMBRE, "el recurso RECHAZÓ mi escritura por token viejo, tendré que repetir este incremento")

        if not SIN_LOCK:
            try:
                if not coord.liberar(NOMBRE, token):
                    log(NOMBRE, f"el coordinador dice que el token {token} ya no era mío")
            except Pyro5.errors.CommunicationError:
                log(NOMBRE, "no pude devolver el permiso, el coordinador no responde")

    log(NOMBRE, f"TERMINÉ, hice {hechos} incrementos")


if __name__ == "__main__":
    main()
