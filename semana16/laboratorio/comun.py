"""Funciones compartidas por todos los nodos del laboratorio N°7.

Todo se configura con variables de entorno (archivo .env), nunca con
direcciones escritas en el código. Los objetos se encuentran por nombre
en el servidor de nombres de Pyro5, igual que en la semana 12.
"""
import os
import sys
import threading
import time

import Pyro5.api
import Pyro5.errors

EQUIPO = os.environ.get("EQUIPO", "equipo")
NS_HOST = os.environ.get("NS_HOST", "nombres")
NS_PORT = int(os.environ.get("NS_PORT", "9090"))
# Nombre con que este contenedor es alcanzable por los demás (en compose es el hostname).
NODO_HOST = os.environ.get("NODO_HOST", "127.0.0.1")
TIMEOUT = float(os.environ.get("TIMEOUT", "1.5"))


def nombre(objeto):
    """Nombre completo de un objeto en el servidor de nombres, por ejemplo sd.equipo.coordinador."""
    return f"sd.{EQUIPO}.{objeto}"


def log(quien, texto):
    """Imprime una línea con hora y autor, y la empuja de inmediato a la consola de Docker."""
    print(f"{time.strftime('%H:%M:%S')} [{quien}] {texto}", flush=True)


def ns():
    """Proxy nuevo al servidor de nombres. Cada hilo debe pedir el suyo."""
    return Pyro5.api.locate_ns(host=NS_HOST, port=NS_PORT)


def esperar_ns(quien, segundos=60):
    """Espera a que el servidor de nombres responda (útil al levantar todo junto)."""
    limite = time.monotonic() + segundos
    while True:
        try:
            ns().ping()
            return
        except Pyro5.errors.PyroError:
            if time.monotonic() > limite:
                log(quien, "el servidor de nombres no responde, me rindo")
                sys.exit(1)
            time.sleep(1)


def proxy(nombre_objeto, timeout=TIMEOUT):
    """Proxy a un objeto por su nombre lógico (PYRONAME), con timeout para no quedar colgado."""
    p = Pyro5.api.Proxy(f"PYRONAME:{nombre(nombre_objeto)}@{NS_HOST}:{NS_PORT}")
    p._pyroTimeout = timeout
    return p


def proxy_uri(uri, timeout=TIMEOUT):
    """Proxy a una URI concreta, con timeout."""
    p = Pyro5.api.Proxy(uri)
    p._pyroTimeout = timeout
    return p


def esperar_objeto(quien, nombre_objeto, segundos=60):
    """Espera a que un objeto aparezca registrado en el servidor de nombres."""
    limite = time.monotonic() + segundos
    while True:
        try:
            ns().lookup(nombre(nombre_objeto))
            return
        except Pyro5.errors.PyroError:
            if time.monotonic() > limite:
                log(quien, f"no encuentro {nombre(nombre_objeto)}, me rindo")
                sys.exit(1)
            time.sleep(1)


def publicar(quien, objeto, nombre_objeto):
    """Crea un Daemon en este nodo, registra el objeto en el servidor de nombres y lo deja atendiendo.

    Devuelve (daemon, uri). El daemon atiende en un hilo propio, así el programa
    principal puede seguir haciendo su trabajo.
    """
    esperar_ns(quien)
    daemon = Pyro5.api.Daemon(host=NODO_HOST)
    uri = daemon.register(objeto)
    ns().register(nombre(nombre_objeto), uri)
    hilo = threading.Thread(target=daemon.requestLoop, daemon=True)
    hilo.start()
    log(quien, f"publicado como {nombre(nombre_objeto)} en {uri}")
    return daemon, uri


def bandera(variable):
    """Lee una variable de entorno 0/1 como booleano."""
    return os.environ.get(variable, "0").strip() in ("1", "si", "sí", "true", "True")
