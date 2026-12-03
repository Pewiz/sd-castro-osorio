"""suscriptor.py, se suscribe a un topic exchange con una o mas claves de enlace.

Uso, un suscriptor por terminal (desde la carpeta semana14)
    docker compose run --rm -e NOMBRE=auditoria -e CLAVES="#" -e COLA=auditoria suscriptor
    docker compose run --rm -e NOMBRE=alertas   -e CLAVES="*.quitar.*" suscriptor
Se detiene con Ctrl+C.

Variables de entorno
    NOMBRE    nombre del suscriptor para los logs (por defecto el id del contenedor)
    CLAVES    claves de enlace separadas por coma (por defecto #, es decir todo)
    COLA      vacio  -> cola temporal, se borra al salir (suscripcion transiente)
              nombre -> cola durable, guarda lo publicado mientras no esta (persistente)
    EXCHANGE  nombre del exchange (por defecto eventos)
"""
import os
import sys

from cola import conectar, leer, log
from topico import declarar_exchange, separar_claves, suscribir

EXCHANGE = os.environ.get("EXCHANGE", "eventos")
CLAVES = separar_claves(os.environ.get("CLAVES", "#"))
COLA = os.environ.get("COLA", "").strip()


def main():
    conexion = conectar()
    canal = conexion.channel()
    declarar_exchange(canal, EXCHANGE)
    nombre_cola = suscribir(canal, EXCHANGE, CLAVES, cola=COLA)
    tipo = "durable, sobrevive si me caigo" if COLA else "temporal, se borra cuando salgo"
    log(f"suscrito a {CLAVES} en '{EXCHANGE}' con la cola {nombre_cola} ({tipo})")

    recibidos = 0

    def al_recibir(ch, metodo, propiedades, cuerpo):
        nonlocal recibidos
        recibidos += 1
        e = leer(cuerpo)
        marca = " (REENTREGADO)" if metodo.redelivered else ""
        log(f"<- {metodo.routing_key:<32} datos={e.get('datos')} id={e.get('id')}{marca}  [total {recibidos}]")
        ch.basic_ack(delivery_tag=metodo.delivery_tag)

    canal.basic_consume(queue=nombre_cola, on_message_callback=al_recibir)
    try:
        canal.start_consuming()
    except KeyboardInterrupt:
        log(f"Ctrl+C, salgo. Recibi {recibidos} evento(s)")
    finally:
        try:
            conexion.close()
        except Exception:
            pass
        sys.exit(0)


if __name__ == "__main__":
    main()
