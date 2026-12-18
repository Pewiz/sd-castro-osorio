"""
Nodo juegos. Objeto remoto Juegos, el marcador. Es el ÚNICO nodo con estado
que importa: la tabla, las rondas y la memoria de partidas ya aplicadas.

Viene de objetos.py (semana 12) y de servidor_grpc.py de la Evaluación 5:
  - Todo el estado se guarda en ARCHIVO (volumen 'datos') en una sola
    escritura, ANTES de responder. Si el nodo se cae, vuelve con la tabla,
    las rondas, los ids aplicados y la época del árbitro.
  - aplicar() no aplica dos veces la misma partida (id). La cola entrega
    al menos una vez; con esta memoria el efecto sobre la tabla es una vez.
  - Rondas con TOKEN DE CERCA. Solo cierra la ronda quien trae la época
    vigente. nueva_epoca() la entrega el árbitro recién elegido, siempre
    crece y se anota en disco antes de entregarla (como la bitácora del 2PC).
    Un árbitro viejo (congelado o aislado que vuelve) trae una época menor
    y se le rechaza.

Se publica como sd.<EQUIPO>.juegos. Lo llaman el lobby (unir, faltantes),
los workers (aplicar, rondas) y el cliente (consultas).

Variables
  ARCHIVO  (/datos/estado.json)
  BONO     (10) puntos extra para el ganador de cada ronda
"""
import json
import os
import threading

from Pyro5.api import behavior, expose

import dominio
from comun import log, publicar

ARCHIVO = os.environ.get("ARCHIVO", "/datos/estado.json")
BONO = int(os.environ.get("BONO", "10"))


@expose
@behavior(instance_mode="single")
class Juegos:
    def __init__(self):
        self._lock = threading.Lock()   # una operación a la vez, y la escritura a disco va adentro
        self.marcador = dominio.Marcador()
        self.aplicadas = set()          # ids de partidas ya aplicadas
        self.epoca = 0                  # último token de cerca entregado
        self.lider = None
        self._cargar()

    # ------------------------------------------------------------ disco
    def _cargar(self):
        if not os.path.exists(ARCHIVO):
            log(f"no hay {ARCHIVO}, parto con la tabla inicial {self.marcador.tabla}")
            return
        with open(ARCHIVO, encoding="utf-8") as f:
            datos = json.load(f)
        self.marcador = dominio.Marcador.importar(datos["marcador"])
        self.aplicadas = set(datos["aplicadas"])
        self.epoca, self.lider = datos["epoca"], datos["lider"]
        log(f"estado recuperado de disco: tabla {self.marcador.tabla}, ronda {self.marcador.ronda}, "
            f"{len(self.aplicadas)} partidas aplicadas, época {self.epoca} ({self.lider})")

    def _guardar(self):
        """Con el candado tomado. Temporal + renombrar: el archivo nunca queda a medias."""
        os.makedirs(os.path.dirname(ARCHIVO) or ".", exist_ok=True)
        tmp = ARCHIVO + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"marcador": self.marcador.exportar(), "aplicadas": sorted(self.aplicadas),
                       "epoca": self.epoca, "lider": self.lider}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, ARCHIVO)

    # ------------------------------------------------------------ consultas (por valor)
    def tabla(self):
        with self._lock:
            return dict(self.marcador.tabla)

    def faltantes(self, jugadores):
        """La usa Lobby.abrir_partida (llamada objeto a objeto entre nodos)."""
        with self._lock:
            return self.marcador.faltantes(jugadores)

    def ronda(self):
        with self._lock:
            m = self.marcador
            return {"ronda": m.ronda, "segundos": round(m.segundos_ronda(), 1),
                    "puntos": m.puntos_ronda(), "epoca": self.epoca, "lider": self.lider}

    def historial(self, n=5):
        with self._lock:
            return self.marcador.historial[-n:]

    # ------------------------------------------------------------ cambios
    def unir(self, jugador):
        with self._lock:
            r = self.marcador.unir(jugador)
            self._guardar()
        log(f"unir -> {r}")
        return r

    def aplicar(self, id_partida, jugadas):
        """La llaman los workers con cada partida que sale de la cola."""
        with self._lock:
            if id_partida in self.aplicadas:
                log(f"partida {id_partida} REPETIDA, no se suma de nuevo")
                return {"repetida": True}
            r = self.marcador.aplicar_partida(jugadas)   # ErrorDominio si algo no cuadra
            self.aplicadas.add(id_partida)
            self._guardar()                              # se guarda ANTES de responder
        log(f"partida {id_partida} aplicada -> {r}")
        return {"repetida": False, "tabla": r}

    # ------------------------------------------------------------ coordinación
    def nueva_epoca(self, lider):
        """El árbitro recién elegido pide su token de cerca. Siempre crece."""
        with self._lock:
            self.epoca += 1
            self.lider = lider
            self._guardar()                              # primero se anota, después se entrega
            log(f"nueva época {self.epoca} para el árbitro {lider}")
            return self.epoca

    def cerrar_ronda(self, ronda, epoca, lider):
        """Cierra la ronda `ronda` y entrega el bono. Dos defensas:
        - token de cerca: si `epoca` no es la vigente, quien llama ya no es árbitro.
        - número de ronda: si ya se cerró, no se cierra dos veces (un reintento no da dos bonos).
        """
        with self._lock:
            if epoca != self.epoca:
                log(f"RECHAZO cerrar ronda {ronda} de {lider}: trae época {epoca} y la vigente es "
                    f"{self.epoca} ({self.lider}). Token de cerca viejo")
                return {"cerrada": False, "motivo": "epoca", "vigente": self.epoca, "lider": self.lider}
            if ronda != self.marcador.ronda:
                log(f"ronda {ronda} ya estaba cerrada, no se cierra dos veces")
                return {"cerrada": False, "motivo": "ronda", "vigente": self.epoca, "lider": self.lider}
            r = self.marcador.cerrar_ronda(BONO, lider, epoca)
            self._guardar()
        quien = f"gana {r['ganador']} (+{r['bono']})" if r["ganador"] else "sin ganador"
        log(f"RONDA {r['ronda']} cerrada por {lider} (época {epoca}): {quien}, puntos {r['puntos_ronda']}")
        return dict(r, cerrada=True)


if __name__ == "__main__":
    publicar({"juegos": Juegos()})
    log(f"listo, bono de ronda {BONO}, estado en {ARCHIVO}")
    threading.Event().wait()
