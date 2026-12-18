"""Coordinador de exclusión mutua centralizada, con arriendo (lease) y token de cerca.

Un solo nodo decide quién entra a la sección crítica. Es el algoritmo
centralizado de Tanenbaum y Van Steen (cap. 6) con dos mejoras de la industria.

- Arriendo. El permiso dura ARRIENDO segundos. Si el dueño se cae o se congela,
  el permiso vence solo y el siguiente de la fila puede entrar.
- Token de cerca (fencing token). Cada permiso lleva un número que siempre
  crece. El recurso compartido rechaza escrituras con un número viejo.
  El último token se anota en disco ANTES de entregarlo (como la bitácora del
  2PC de la semana 15), para que siga creciendo aunque el coordinador se reinicie.

Se publica como sd.<EQUIPO>.coordinador.
"""
import os
import threading
import time
from collections import deque

import Pyro5.api

from comun import log, publicar

ARRIENDO = float(os.environ.get("ARRIENDO", "3"))
ARCHIVO_TOKEN = os.environ.get("ARCHIVO_TOKEN", "token_coordinador.txt")
YO = "coordinador"


def leer_token_guardado():
    try:
        with open(ARCHIVO_TOKEN) as f:
            return int(f.read().strip() or 0)
    except (FileNotFoundError, ValueError):
        return 0


def guardar_token(token):
    with open(ARCHIVO_TOKEN, "w") as f:
        f.write(str(token))
        f.flush()
        os.fsync(f.fileno())


@Pyro5.api.expose
@Pyro5.api.behavior(instance_mode="single")
class Coordinador:
    def __init__(self, arriendo):
        self.arriendo = arriendo
        self._cv = threading.Condition()
        self._fila = deque()      # nodos esperando, en orden de llegada (justicia)
        self._dueno = None        # quién tiene el permiso ahora
        self._token = leer_token_guardado()   # último token entregado, siempre crece
        self._vence = 0.0         # instante (reloj local del coordinador) en que vence el arriendo
        self._concedidos = 0
        self._vencidos = 0

    def _revisar_arriendo(self):
        """Si el dueño se pasó del arriendo, le quita el permiso. Se llama con el candado tomado."""
        if self._dueno is not None and time.monotonic() > self._vence:
            log(YO, f"ARRIENDO VENCIDO de {self._dueno} (token {self._token}), el permiso queda libre")
            self._dueno = None
            self._vencidos += 1
            self._cv.notify_all()

    def pedir(self, nodo, espera=15.0):
        """Pide el permiso. Bloquea hasta obtenerlo o hasta `espera` segundos.

        Devuelve el token (entero mayor que cero) si lo obtuvo, o 0 si se aburrió de esperar.
        """
        limite = time.monotonic() + espera
        with self._cv:
            self._fila.append(nodo)
            while True:
                self._revisar_arriendo()
                if self._dueno is None and self._fila and self._fila[0] == nodo:
                    self._fila.popleft()
                    self._token += 1
                    guardar_token(self._token)   # primero se anota, después se entrega
                    self._dueno = nodo
                    self._vence = time.monotonic() + self.arriendo
                    self._concedidos += 1
                    log(YO, f"CONCEDE a {nodo} token {self._token} (en fila: {len(self._fila)})")
                    return self._token
                restante = limite - time.monotonic()
                if restante <= 0:
                    self._fila.remove(nodo)
                    self._cv.notify_all()
                    log(YO, f"{nodo} se cansó de esperar y sale de la fila")
                    return 0
                self._cv.wait(min(restante, 0.2))

    def liberar(self, nodo, token):
        """Devuelve el permiso. Solo vale si el que libera es el dueño actual y con su token vigente."""
        with self._cv:
            self._revisar_arriendo()
            if self._dueno == nodo and token == self._token:
                self._dueno = None
                self._cv.notify_all()
                log(YO, f"LIBERA {nodo} token {token}")
                return True
            log(YO, f"RECHAZA liberar de {nodo} token {token}, ese permiso ya no es suyo")
            return False

    def estado(self):
        """Foto del coordinador, para ver.py."""
        with self._cv:
            self._revisar_arriendo()
            return {
                "dueno": self._dueno,
                "token": self._token,
                "fila": list(self._fila),
                "concedidos": self._concedidos,
                "vencidos": self._vencidos,
                "arriendo": self.arriendo,
            }


if __name__ == "__main__":
    c = Coordinador(ARRIENDO)
    publicar(YO, c, "coordinador")
    log(YO, f"listo, arriendo de {ARRIENDO:g} s, último token anotado {c._token}")
    threading.Event().wait()
