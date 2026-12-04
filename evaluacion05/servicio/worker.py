"""
Worker de partidas (viene de semana13 procesador.py). No guarda estado.

Consume la cola durable 'partidas' con prefetch=1 y ack MANUAL, y aplica cada
partida en el servidor llamando a AplicarPartida por gRPC.

Qué hace con cada mensaje
  aplicada, rechazada o repetida  basic_ack   el resultado quedó guardado en el servidor
  mensaje mal formado             basic_reject sin reencolar (venenoso, fallaría siempre)
  servidor caído o lento          basic_nack con reencolar, se reintenta después

Semántica: at-least-once (el broker puede entregar dos veces). El servidor
reconoce la tarea repetida y no suma de nuevo, así que el efecto es una sola vez.

Variables
  GRPC_DESTINO (servidor:50051)   DEADLINE (2)
  PROCESO     (3) segundos que "trabaja" antes de llamar al servidor (simula el cierre
                  de la partida). Da tiempo para ver el estado 'pendiente' y para matar
                  al worker con el mensaje en la mano.
  DEMORA_ACK  (0) segundos entre aplicar y confirmar. Con 5 se puede matar al worker
                  DESPUÉS de aplicar y ANTES del ack, y ver el duplicado.
  REINTENTO   (2) segundos antes de devolver un mensaje a la cola
"""
import json
import os
import time

import grpc
from pika.exceptions import AMQPError

import juegos_pb2 as pb
import juegos_pb2_grpc as pb_grpc
from cola import COLA, conectar, declarar, log

GRPC_DESTINO = os.getenv("GRPC_DESTINO", "servidor:50051")
DEADLINE = float(os.getenv("DEADLINE", "2"))
PROCESO = float(os.getenv("PROCESO", "3"))
DEMORA_ACK = float(os.getenv("DEMORA_ACK", "0"))
REINTENTO = float(os.getenv("REINTENTO", "2"))

stub = pb_grpc.JuegosStub(grpc.insecure_channel(GRPC_DESTINO, options=[
    ("grpc.initial_reconnect_backoff_ms", 500),
    ("grpc.min_reconnect_backoff_ms", 500),
    ("grpc.max_reconnect_backoff_ms", 2000),
]))


def al_recibir(canal, metodo, props, cuerpo):
    try:
        m = json.loads(cuerpo)
        tarea, jugadas = m["tarea"], m["jugadas"]
    except (ValueError, KeyError):
        log("mensaje mal formado, lo descarto sin reencolar")
        canal.basic_reject(delivery_tag=metodo.delivery_tag, requeue=False)
        return

    marca = " (REENTREGADO)" if metodo.redelivered else ""
    log(f"recibida tarea={tarea} con {len(jugadas)} jugadas{marca}, proceso {PROCESO:g} s ...")
    time.sleep(PROCESO)

    solicitud = pb.PartidaSolicitud(tarea=tarea, jugadas=[
        pb.Jugador(jugador=j["jugador"], puntos=j["puntos"]) for j in jugadas])
    try:
        r = stub.AplicarPartida(solicitud, timeout=DEADLINE)
    except grpc.RpcError as e:
        log(f"servidor no disponible ({e.code().name}), tarea={tarea} vuelve a la cola en {REINTENTO:g} s")
        time.sleep(REINTENTO)
        canal.basic_nack(delivery_tag=metodo.delivery_tag, requeue=True)
        return

    if r.repetida:
        log(f"tarea={tarea} ya estaba aplicada, el servidor NO sumó de nuevo")
    else:
        log(f"tarea={tarea} {r.estado}: {r.detalle}")
        if DEMORA_ACK:
            log(f"tarea={tarea} aplicada, espero {DEMORA_ACK:g} s antes del ack ...")
            time.sleep(DEMORA_ACK)
    canal.basic_ack(delivery_tag=metodo.delivery_tag)   # recién aquí el broker la borra
    log(f"ack tarea={tarea}")


def main():
    while True:
        try:
            conexion = conectar()
            canal = conexion.channel()
            declarar(canal)
            canal.basic_qos(prefetch_count=1)     # a lo más una partida sin confirmar por worker
            canal.basic_consume(COLA, al_recibir, auto_ack=False)
            log(f"esperando en '{COLA}', prefetch=1, ack manual")
            canal.start_consuming()
        except (AMQPError, OSError) as e:
            log(f"se perdió la conexión con el broker ({type(e).__name__}), me reconecto")
            time.sleep(2)
        except KeyboardInterrupt:
            break


if __name__ == "__main__":
    main()
