"""
Piezas comunes de RabbitMQ (viene de semana13/14, cola.py). La usan api.py y worker.py.

  COLA        'partidas', durable: su definición sobrevive a un reinicio del broker
  publicar()  la API deja una partida en la cola. Mensaje persistente (delivery_mode=2)
              y con confirmación del broker: la API responde 202 SOLO si el broker
              dijo "lo tengo". Si el broker está caído lanza una excepción y la API
              responde 503.
  conectar()  el worker se conecta y reintenta mientras el broker no está.

Variables
  RABBIT_HOST  (rabbitmq)   RABBIT_PORT  (5672)
"""
import json
import os
import socket
import time

import pika
from pika.exceptions import AMQPError

RABBIT_HOST = os.environ.get("RABBIT_HOST", "rabbitmq")
RABBIT_PORT = int(os.environ.get("RABBIT_PORT", "5672"))
COLA = "partidas"
NOMBRE = os.environ.get("NOMBRE", socket.gethostname()[:8])


def log(msg):
    print(time.strftime("[%H:%M:%S]"), f"[{NOMBRE}]", msg, flush=True)


def parametros(intentos=1):
    return pika.ConnectionParameters(RABBIT_HOST, RABBIT_PORT, heartbeat=30,
                                     connection_attempts=intentos, retry_delay=1,
                                     socket_timeout=2, stack_timeout=3,
                                     blocked_connection_timeout=3)


def declarar(canal):
    canal.queue_declare(queue=COLA, durable=True)


def publicar(datos):
    """Una conexión corta por publicación. Es lo más simple y aguanta que el
    broker se caiga y vuelva entre una petición y otra."""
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
            log(f"broker no disponible ({type(e).__name__}), intento {intento}, reintento en 2 s")
            time.sleep(2)
