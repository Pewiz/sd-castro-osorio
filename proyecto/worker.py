"""
Nodo worker (worker1, worker2). Dos trabajos en el mismo proceso:

1. Consumidor de la cola 'partidas' (viene de procesador.py de la semana 13 y
   del worker de la Evaluación 5). No guarda estado: cada partida la aplica
   en el objeto Juegos del nodo juegos, buscado por nombre.
     prefetch=1   a lo más una partida sin confirmar por worker
     ack MANUAL   el broker la borra recién cuando Juegos la aplicó
   Qué hace con cada mensaje
     aplicada o repetida      basic_ack
     error del dominio        basic_reject sin reencolar (venenosa, fallaría siempre)
     juegos o nombres caído   basic_nack con reencolar, después de REINTENTO s
   La cola entrega al menos una vez; Juegos recuerda los ids aplicados, así
   que el efecto sobre la tabla es una sola vez.

2. Candidato a árbitro de rondas (arbitro.py, elección de líder Bully).

Variables
  NOMBRE, MI_ID       worker1 / 1, worker2 / 2 (gana el id más alto)
  PROCESO     (2)     segundos que "revisa" la partida antes de aplicarla. Da
                      tiempo para ver el reparto y para matar un worker con
                      un mensaje en la mano.
  DEMORA_ACK  (0)     segundos entre aplicar y confirmar (falla entre 1 y 2)
  REINTENTO   (2)     segundos antes de devolver un mensaje a la cola
  RONDA       (30)    duración de una ronda, en segundos
  LATIDO      (1)     cada cuánto se revisa que el árbitro siga vivo
"""
import json
import os
import time

from pika.exceptions import AMQPError
from Pyro5.errors import CommunicationError, NamingError

import dominio
from arbitro import Arbitro
from cola import COLA, conectar, declarar
from comun import Remoto, log, publicar

MI_ID = int(os.environ.get("MI_ID", "1"))
PROCESO = float(os.environ.get("PROCESO", "2"))
DEMORA_ACK = float(os.environ.get("DEMORA_ACK", "0"))
REINTENTO = float(os.environ.get("REINTENTO", "2"))
RONDA = float(os.environ.get("RONDA", "30"))
LATIDO = float(os.environ.get("LATIDO", "1"))

juegos = Remoto("juegos", timeout=5.0)


def al_recibir(canal, metodo, props, cuerpo):
    try:
        m = json.loads(cuerpo)
        id_partida, jugadas = m["id"], m["jugadas"]
    except (ValueError, KeyError):
        log("mensaje mal formado, lo descarto sin reencolar")
        canal.basic_reject(delivery_tag=metodo.delivery_tag, requeue=False)
        return

    marca = " (REENTREGADA)" if metodo.redelivered else ""
    log(f"recibí partida {id_partida} {jugadas}{marca}, la reviso {PROCESO:g} s ...")
    time.sleep(PROCESO)

    try:
        r = juegos.llamar("aplicar", id_partida, jugadas)
    except (dominio.ErrorDominio, dominio.ErrorParametros) as e:
        log(f"partida {id_partida} RECHAZADA por el dominio: {e}. La descarto")
        canal.basic_reject(delivery_tag=metodo.delivery_tag, requeue=False)
        return
    except (CommunicationError, NamingError) as e:
        log(f"juegos no disponible ({type(e).__name__}), partida {id_partida} "
            f"vuelve a la cola en {REINTENTO:g} s")
        time.sleep(REINTENTO)
        canal.basic_nack(delivery_tag=metodo.delivery_tag, requeue=True)
        return

    if r["repetida"]:
        log(f"partida {id_partida} ya estaba aplicada, Juegos NO sumó de nuevo")
    else:
        log(f"partida {id_partida} aplicada -> {r['tabla']}")
        if DEMORA_ACK:
            log(f"partida {id_partida} aplicada, espero {DEMORA_ACK:g} s antes del ack ...")
            time.sleep(DEMORA_ACK)
    canal.basic_ack(delivery_tag=metodo.delivery_tag)   # recién aquí el broker la borra


def consumir():
    while True:
        try:
            conexion = conectar()
            canal = conexion.channel()
            declarar(canal)
            canal.basic_qos(prefetch_count=1)
            canal.basic_consume(COLA, al_recibir, auto_ack=False)
            log(f"esperando partidas en '{COLA}', prefetch=1, ack manual")
            canal.start_consuming()
        except (AMQPError, OSError) as e:
            log(f"se perdió la conexión con el broker ({type(e).__name__}), me reconecto")
            time.sleep(2)


def main():
    arbitro = Arbitro(MI_ID, RONDA, latido=LATIDO)
    _, uris = publicar({f"worker.{MI_ID}": arbitro})
    arbitro.partir(uris[f"worker.{MI_ID}"])
    consumir()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
