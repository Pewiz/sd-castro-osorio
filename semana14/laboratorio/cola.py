"""
Piezas comunes de las colas, semanas 13 y 14.

Lo usan publicador.py, procesador.py, master.py y worker.py (semana 13) y
topico.py, evento.py, suscriptor.py, sensor.py y monitor.py (semana 14).
Aquí está lo que se repetiría en cada script: la conexión al broker con
reintentos, los nombres de las colas y cómo se publica un mensaje persistente.

Cambio de la semana 14. Los scripts de la guía esperan que conectar()
devuelva solo la conexión (cada uno abre su canal) y usan leer(), env_bool()
y nombre_nodo(). Se agregaron y se ajustaron los cuatro scripts de la
semana 13 para abrir el canal con conexion.channel().

Variables
  RABBIT_HOST  (rabbitmq)  nombre del servicio del broker en sd_net
  RABBIT_PORT  (5672)      puerto AMQP
  NOMBRE       (hostname)  nombre para los logs, lo usa suscriptor.py
"""
import json
import os
import socket
import time

import pika
from pika.exceptions import AMQPConnectionError

RABBIT_HOST = os.environ.get("RABBIT_HOST", "rabbitmq")
RABBIT_PORT = int(os.environ.get("RABBIT_PORT", "5672"))

# Nombres de las colas. Con el exchange por defecto ("") la routing key
# es el nombre de la cola.
COLA_OPERACIONES = "operaciones"        # pasos 2 y 3
COLA_TAREAS = "tareas_primos"           # paso 4, del master a los workers
COLA_RESULTADOS = "resultados_primos"   # paso 4, de los workers al master

# Identificador corto de la réplica. En Docker el hostname es el id del
# contenedor, así cada réplica de --scale se distingue en los logs.
REPLICA = socket.gethostname()[:6]


def nombre_nodo():
    """NOMBRE si viene (auditoria, marcador, ...), si no el id del contenedor."""
    return os.environ.get("NOMBRE") or os.environ.get("NOMBRE_NODO") or REPLICA


def log(msg):
    print(time.strftime("[%H:%M:%S]"), f"[{nombre_nodo()}]", msg, flush=True)


def conectar(intentos=30):
    """Abre la conexión con el broker. Reintenta mientras RabbitMQ arranca."""
    parametros = pika.ConnectionParameters(RABBIT_HOST, RABBIT_PORT, heartbeat=30)
    for i in range(1, intentos + 1):
        try:
            return pika.BlockingConnection(parametros)
        except AMQPConnectionError:
            log(f"broker no disponible, intento {i}/{intentos}")
            time.sleep(2)
    raise SystemExit("no pude conectarme al broker, ¿está arriba rabbitmq?")


def declarar(canal, cola):
    """Cola durable, sobrevive a un reinicio del broker."""
    canal.queue_declare(queue=cola, durable=True)


def publicar(canal, cola, datos):
    """Publica un dict como JSON. delivery_mode=2 lo escribe a disco (persistente)."""
    canal.basic_publish(exchange="", routing_key=cola,
                        body=json.dumps(datos).encode(),
                        properties=pika.BasicProperties(delivery_mode=2))


def leer(cuerpo):
    """Bytes JSON del mensaje -> dict."""
    return json.loads(cuerpo.decode("utf-8"))


def env_bool(nombre, defecto="0"):
    return os.environ.get(nombre, defecto).strip().lower() in ("1", "true", "si", "sí", "yes")
