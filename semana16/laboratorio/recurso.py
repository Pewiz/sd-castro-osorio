"""Recurso compartido. Un contador que varios workers quieren incrementar.

A propósito no ofrece una operación "incrementar". Solo deja leer y escribir,
así que incrementar es leer, sumar uno y escribir. Si dos workers lo hacen al
mismo tiempo, uno pisa al otro y se pierde una actualización (condición de
carrera, como en la semana 6, pero ahora entre nodos distintos).

Con CERCA=1 el recurso revisa el token de cerca y rechaza escrituras que traen
un token más viejo que el último que vio.

Se publica como sd.<EQUIPO>.recurso.
"""
import threading

import Pyro5.api

from comun import bandera, log, publicar

CERCA = bandera("CERCA")
YO = "recurso"


@Pyro5.api.expose
@Pyro5.api.behavior(instance_mode="single")
class Recurso:
    def __init__(self, cerca):
        self.cerca = cerca
        self._lock = threading.Lock()   # protege solo la memoria de este proceso, no la operación completa
        self._valor = 0
        self._ultimo_token = 0
        self._escrituras = 0
        self._rechazadas = 0

    def leer(self):
        with self._lock:
            return self._valor

    def escribir(self, valor, quien, token=0):
        """Guarda el valor. Devuelve True si quedó escrito, False si se rechazó por token viejo."""
        with self._lock:
            if self.cerca:
                if token < self._ultimo_token:
                    self._rechazadas += 1
                    log(YO, f"RECHAZADA escritura de {quien} con token {token}, ya vi el {self._ultimo_token}")
                    return False
                self._ultimo_token = token
            antes = self._valor
            self._valor = valor
            self._escrituras += 1
            if valor != antes + 1:
                n = antes + 1 - valor
                perdidas = "se perdió 1 actualización" if n == 1 else f"se perdieron {n} actualizaciones"
                log(YO, f"OJO {quien} escribió {valor} sobre {antes}, {perdidas}")
            return True

    def reiniciar(self):
        with self._lock:
            self._valor = 0
            self._ultimo_token = 0
            self._escrituras = 0
            self._rechazadas = 0
            log(YO, "reiniciado a cero")
            return True

    def estado(self):
        with self._lock:
            return {
                "valor": self._valor,
                "escrituras": self._escrituras,
                "rechazadas": self._rechazadas,
                "cerca": self.cerca,
            }


if __name__ == "__main__":
    publicar(YO, Recurso(CERCA), "recurso")
    log(YO, f"listo, token de cerca {'ACTIVADO' if CERCA else 'desactivado'}")
    threading.Event().wait()
