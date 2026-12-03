"""topico.py, publicar y suscribirse a traves de un topic exchange de RabbitMQ.

Se apoya en cola.py de la semana 13 (conectar, log, leer), que ya esta en la
carpeta del equipo. Se usa igual en la demo del jueves y en el laboratorio.

Idea central
    El publicador NO elige destinatarios. Publica en un exchange con una
    clave de ruteo (routing key) de palabras separadas por puntos, por ejemplo
        inventario.agregar.tornillo
    Cada suscriptor crea su propia cola y la enlaza (binding) al exchange con
    una o mas claves de enlace, que pueden usar comodines
        *  reemplaza exactamente una palabra     inventario.*.tornillo
        #  reemplaza cero o mas palabras         inventario.#
    El broker copia el mensaje en cada cola cuyo enlace calza con la clave.
"""
import json

import pika

from cola import log  # noqa: F401  (se re-exporta para los scripts de la semana 14)


def declarar_exchange(canal, nombre):
    """Declara un exchange de tipo topic y durable (su definicion sobrevive a un reinicio)."""
    canal.exchange_declare(exchange=nombre, exchange_type="topic", durable=True)


def publicar_topico(canal, exchange, clave, cuerpo, persistente=True, obligatorio=False):
    """Publica un diccionario como JSON en el exchange con la clave de ruteo indicada.

    obligatorio=True le pide al broker que avise si ninguna cola calzo con la
    clave. Con confirmaciones activas (canal.confirm_delivery()) pika lanza
    pika.exceptions.UnroutableError en ese caso.
    """
    propiedades = pika.BasicProperties(
        content_type="application/json",
        delivery_mode=2 if persistente else 1,  # 2 persistente, 1 transiente
    )
    canal.basic_publish(
        exchange=exchange,
        routing_key=clave,
        body=json.dumps(cuerpo).encode("utf-8"),
        properties=propiedades,
        mandatory=obligatorio,
    )


def suscribir(canal, exchange, claves, cola="", frescura_ms=0):
    """Crea la cola del suscriptor, la enlaza a cada clave y devuelve su nombre.

    cola = ""        cola temporal. El broker le pone un nombre al azar
                     (amq.gen-...) y la borra cuando el suscriptor se
                     desconecta. Lo que se publique mientras no esta conectado
                     se pierde. Es la suscripcion transiente.
    cola = "nombre"  cola durable con nombre. Sigue existiendo aunque el
                     suscriptor se caiga y acumula lo publicado mientras
                     tanto. Es la suscripcion persistente (durable).
    frescura_ms > 0  agrega x-message-ttl, el broker descarta los mensajes que
                     llevan mas de esos milisegundos esperando en la cola.
    """
    argumentos = {"x-message-ttl": int(frescura_ms)} if frescura_ms and int(frescura_ms) > 0 else None
    if cola:
        r = canal.queue_declare(queue=cola, durable=True, arguments=argumentos)
    else:
        r = canal.queue_declare(queue="", exclusive=True, arguments=argumentos)
    nombre = r.method.queue
    for clave in claves:
        canal.queue_bind(queue=nombre, exchange=exchange, routing_key=clave)
    return nombre


def separar_claves(texto):
    """'a.*.c, x.#' -> ['a.*.c', 'x.#']"""
    return [c.strip() for c in texto.split(",") if c.strip()]
