"""
Nodo lobby. Objetos remotos Lobby (entrada para jugar) y Partida (por referencia).

  Lobby     se registra en el servidor de nombres como sd.<EQUIPO>.lobby.
            No guarda la tabla: para unir jugadores y validar una partida
            llama al objeto Juegos del nodo juegos (llamada OBJETO A OBJETO
            entre nodos), con reintento y un error claro si no contesta.
  Partida   objeto con estado propio (los puntos de la partida en curso).
            No tiene nombre en el servidor de nombres: el cliente lo recibe
            POR REFERENCIA (un proxy) desde Lobby.abrir_partida().
            Ciclo de vida explícito:
              1. nace     abrir_partida() la crea y la registra en el daemon
              2. viaja    al cliente le llega un proxy con su URI, no una copia
              3. se usa   anotar() y ver() cambian y leen su estado AQUÍ, en el lobby
              4. muere    finalizar() deja el resultado en la cola (POR VALOR, un
                          JSON) y la saca del daemon. cancelar() la saca sin publicar.
                          Una llamada después responde 'unknown object'.

Variables
  RABBIT_HOST  para publicar las partidas terminadas
"""
import threading
import time
import uuid

from pika.exceptions import AMQPError
from Pyro5.api import behavior, expose

import cola
import dominio
from comun import NOMBRE_NODO, NoDisponible, Remoto, con_reintento, log, publicar


@expose
class Partida:
    def __init__(self, lobby, jugadores):
        self.id = uuid.uuid4().hex[:8]
        self.puntos = {j: 0 for j in jugadores}
        self.creada = time.time()
        self._lobby = lobby
        self._lock = threading.Lock()

    def anotar(self, jugador, puntos):
        """Cambia el estado de la partida. No toca la tabla."""
        jugador = dominio.normalizar(jugador)
        if jugador not in self.puntos:
            raise dominio.ErrorDominio(f"{jugador} no juega en la partida {self.id}")
        if not isinstance(puntos, int) or puntos <= 0:
            raise dominio.ErrorParametros("los puntos deben ser un entero mayor que cero")
        with self._lock:
            self.puntos[jugador] += puntos
            return self.puntos[jugador]

    def ver(self):
        """Consulta. Devuelve una COPIA (por valor) del estado."""
        with self._lock:
            return {"id": self.id, "jugadores": dict(self.puntos),
                    "segundos": round(time.time() - self.creada, 1)}

    def finalizar(self):
        """Publica el resultado en la cola y termina la vida del objeto.

        Si la cola no está, la partida NO muere: el jugador puede volver a
        llamar finalizar() cuando RabbitMQ vuelva. El id viaja en el mensaje,
        así que aunque se publique dos veces, Juegos la aplica una sola vez.
        """
        with self._lock:
            mensaje = {"id": self.id, "jugadas": dict(self.puntos), "lobby": NOMBRE_NODO}
            try:
                cola.publicar(mensaje)
            except (AMQPError, OSError) as e:
                log(f"partida {self.id}: la cola NO está disponible ({type(e).__name__}), "
                    "la partida sigue abierta")
                raise NoDisponible("la cola no está disponible, la partida sigue abierta: "
                                   "vuelve a llamar finalizar()") from None
            log(f"partida {self.id} publicada en la cola '{cola.COLA}' por valor {mensaje['jugadas']}")
            self._terminar("finalizada")
            return {"partida": self.id, "estado": "en_cola", "jugadas": mensaje["jugadas"]}

    def cancelar(self):
        """Termina la vida del objeto sin tocar la tabla."""
        self._terminar("cancelada")
        return {"partida": self.id, "estado": "cancelada"}

    def _terminar(self, como):
        self._pyroDaemon.unregister(self)
        self._lobby._olvidar(self.id)
        log(f"partida {self.id} {como}, MUERE (fuera del daemon)")


@expose
@behavior(instance_mode="single")
class Lobby:
    def __init__(self):
        self.juegos = Remoto("juegos")      # el objeto del otro nodo, buscado por nombre
        self._vivas = {}
        self._lock = threading.Lock()

    def unir(self, jugador):
        """Llamada objeto a objeto: Lobby (nodo lobby) -> Juegos (nodo juegos)."""
        return con_reintento(self.juegos, "unir", jugador)

    def abrir_partida(self, jugadores):
        """Fábrica de Partida. Devuelve una referencia remota, no una copia."""
        if isinstance(jugadores, str):
            jugadores = [jugadores]
        jugadores = [dominio.normalizar(j) for j in jugadores]
        if not jugadores or len(set(jugadores)) != len(jugadores):
            raise dominio.ErrorParametros("la partida necesita jugadores distintos")
        faltan = con_reintento(self.juegos, "faltantes", jugadores)   # objeto a objeto
        if faltan:
            raise dominio.ErrorDominio(f"no existen en la tabla: {', '.join(faltan)}")
        partida = Partida(self, jugadores)
        uri = self._pyroDaemon.register(partida)                       # 1. nace
        with self._lock:
            self._vivas[partida.id] = partida
        log(f"partida {partida.id} NACE con {jugadores} -> {uri}")
        return partida                                                 # 2. viaja como proxy

    def partidas_vivas(self):
        """Pyro5 no tiene recolector de basura distribuido: una partida que nadie
        finaliza ni cancela sigue viva. Esto permite verlas."""
        with self._lock:
            return [p.ver() for p in self._vivas.values()]

    def _olvidar(self, id_partida):
        with self._lock:
            self._vivas.pop(id_partida, None)


if __name__ == "__main__":
    publicar({"lobby": Lobby()})
    log("listo, las partidas terminadas van a la cola "
        f"'{cola.COLA}' en {cola.RABBIT_HOST}")
    threading.Event().wait()
