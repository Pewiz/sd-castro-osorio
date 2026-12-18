"""
Piezas comunes de RabbitMQ (semanas 13 y 14, y Evaluación 5). La usan lobby.py y worker.py.

  COLA        'partidas', durable: su definición sobrevive a un reinicio del broker.
  publicar()  la Partida, al finalizar, deja su resultado en la cola. Mensaje
              persistente (delivery_mode=2) y con confirmación del broker: si
              publicar() no lanza excepción, el broker lo tiene guardado.
  conectar()  el worker se conecta y reintenta mientras el broker no está.

Variables
  RABBIT_HOST  (rabbitmq)   RABBIT_PORT  (5672)
"""
import json
import os
import time

import pika
from pika.exceptions import AMQPError

from comun import log

RABBIT_HOST = os.environ.get("RABBIT_HOST", "rabbitmq")
RABBIT_PORT = int(os.environ.get("RABBIT_PORT", "5672"))
COLA = "partidas"


def parametros():
    return pika.ConnectionParameters(RABBIT_HOST, RABBIT_PORT, heartbeat=10,
                                     connection_attempts=1, socket_timeout=2,
                                     stack_timeout=3, blocked_connection_timeout=3)


def declarar(canal):
    canal.queue_declare(queue=COLA, durable=True)


def publicar(datos):
    """Una conexión corta por publicación (como publicar_pedido de la clínica).
    Aguanta que el broker se caiga y vuelva entre una partida y otra, y no
    comparte la conexión entre hilos (pika no es seguro entre hilos)."""
    conexion = pika.BlockingConnection(parametros())
    try:
        canal = conexion.channel()
        declarar(canal)
        canal.confirm_delivery()            # el broker confirma cada publicación
        canal.basic_publish(exchange="", routing_key=COLA, mandatory=True,
                            body=json.dumps(datos).encode("utf-8"),
                            properties=pika.BasicProperties(delivery_mode=2,   # persistente
                                                            content_type="application/json"))
    finally:
        conexion.close()


def conectar():
    """Reintenta para siempre: si el broker se cae, el worker espera a que vuelva."""
    intento = 0
    while True:
        intento += 1
        try:
            return pika.BlockingConnection(parametros())
        except (AMQPError, OSError) as e:    # OSError: el nombre rabbitmq no resuelve (DNS)
            if intento == 1 or intento % 10 == 0:
                log(f"broker no disponible ({type(e).__name__}), intento {intento}, reintento cada 2 s")
            time.sleep(2)
