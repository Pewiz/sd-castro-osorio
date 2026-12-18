"""
Piezas comunes de todos los nodos (viene de semana16/laboratorio/comun.py).

No hay ninguna dirección escrita en el código. Pyro5 lee su configuración de
variables de entorno con prefijo PYRO_, que pone docker-compose.yml:
  PYRO_HOST      nombre con que el daemon de ESTE nodo se anuncia (el del servicio).
                 Si quedara en localhost, el nombre se registraría con una
                 dirección que en otro contenedor apunta a sí mismo.
  PYRO_NS_HOST   dónde está el servidor de nombres (nombres)
  PYRO_NS_PORT   (9090)
Variables propias
  EQUIPO      (castro-osorio)  los nombres lógicos son sd.<EQUIPO>.<objeto>
  NOMBRE      nombre del nodo en los logs
  REREGISTRO  (5) segundos entre re-registros en el servidor de nombres. Si
              nombres se reinicia pierde su lista (vive en memoria), y así
              cada objeto vuelve a aparecer solo (lección de la semana 12).
"""
import os
import socket
import threading
import time

import Pyro5.api
import Pyro5.errors
from Pyro5.errors import CommunicationError, NamingError

import dominio

EQUIPO = os.environ.get("EQUIPO", "castro-osorio")
NOMBRE_NODO = os.environ.get("NOMBRE", socket.gethostname())
REREGISTRO = float(os.environ.get("REREGISTRO", "5"))


class NoDisponible(Exception):
    """Un nodo del que dependemos no contestó después de reintentar."""


# Las excepciones viajan serializadas (por valor). Pyro5 solo sabe reconstruir
# las de Python, las propias hay que enseñárselas a cada nodo que las recibe.
_EXCEPCIONES = {"dominio.ErrorDominio": dominio.ErrorDominio,
                "dominio.ErrorParametros": dominio.ErrorParametros,
                "comun.NoDisponible": NoDisponible}


def _a_excepcion(nombre_clase, datos):
    return _EXCEPCIONES[nombre_clase](*datos.get("args", ()))


for _clase in _EXCEPCIONES:
    Pyro5.api.register_dict_to_class(_clase, _a_excepcion)


def nombre(objeto):
    """Nombre lógico completo, por ejemplo sd.castro-osorio.juegos."""
    return f"sd.{EQUIPO}.{objeto}"


def log(msg, quien=None):
    # Una sola cadena por print: con varios argumentos, dos hilos mezclaban sus líneas.
    print(f"{time.strftime('%H:%M:%S')} [{quien or NOMBRE_NODO}] {msg}", flush=True)


def ns():
    """Proxy nuevo al servidor de nombres (usa PYRO_NS_HOST y PYRO_NS_PORT).

    broadcast=False: sin eso Pyro5 primero busca por broadcast UDP (3 x 0,7 s)
    y nuestro servidor de nombres corre con -x (sin broadcast). Cada búsqueda
    tardaba 2,1 s; directo tarda milisegundos.
    """
    return Pyro5.api.locate_ns(broadcast=False)


def proxy(objeto, timeout=5.0):
    """Proxy a un objeto por su nombre lógico. Es lo que hace PYRONAME:, pero
    preguntando directo al servidor de nombres (ver ns())."""
    with ns() as n:
        p = Pyro5.api.Proxy(n.lookup(nombre(objeto)))
    p._pyroTimeout = timeout
    return p


def esperar_ns(segundos=120):
    limite = time.monotonic() + segundos
    while True:
        try:
            with ns() as n:
                n.ping()
            return
        except Pyro5.errors.PyroError:
            if time.monotonic() > limite:
                raise SystemExit("el servidor de nombres no responde, me rindo")
            time.sleep(1)


def publicar(objetos):
    """Crea el daemon de este nodo, registra los objetos y los anuncia por nombre.

    objetos = {"juegos": instancia}. Devuelve (daemon, {nombre_corto: uri}).
    El daemon atiende en un hilo propio y otro hilo re-registra cada REREGISTRO s.
    """
    esperar_ns()
    daemon = Pyro5.api.Daemon()                   # usa PYRO_HOST
    uris = {corto: daemon.register(obj, objectId=corto) for corto, obj in objetos.items()}
    registrar(uris)
    for corto, uri in uris.items():
        log(f"publicado como {nombre(corto)} -> {uri}")
    threading.Thread(target=daemon.requestLoop, daemon=True).start()
    threading.Thread(target=_reregistrar, args=(uris,), daemon=True).start()
    return daemon, uris


def registrar(uris):
    with ns() as n:
        for corto, uri in uris.items():
            n.register(nombre(corto), uri)


def _reregistrar(uris):
    caido = False
    while True:
        time.sleep(REREGISTRO)
        try:
            with ns() as n:
                faltan = {c: u for c, u in uris.items() if nombre(c) not in n.list(prefix=nombre(c))}
                for corto, uri in faltan.items():
                    n.register(nombre(corto), uri)
            if faltan:
                log(f"el servidor de nombres no me tenía, me registré otra vez como {sorted(faltan)}")
            elif caido:
                log("el servidor de nombres volvió a responder")
            caido = False
        except Pyro5.errors.PyroError:
            if not caido:
                log("el servidor de nombres NO RESPONDE, sigo atendiendo con mi dirección de siempre")
            caido = True


class Remoto:
    """Un objeto remoto buscado por nombre, que recuerda su URI.

    - La URI se pide al servidor de nombres la primera vez y se guarda. Si
      después nombres se cae, se sigue usando la URI conocida (los proxies ya
      resueltos siguen, las búsquedas nuevas fallan).
    - Cada llamada usa un proxy NUEVO. El daemon atiende cada llamada en un hilo
      distinto y un proxy pertenece al hilo que lo creó (error 'not the owner').
    - Si la llamada falla por comunicación, se vuelve a preguntar la URI una vez
      (el nodo pudo volver en otra dirección) y se reintenta.
    """

    def __init__(self, objeto, timeout=3.0):
        self.corto = objeto
        self.nombre = nombre(objeto)
        self.timeout = timeout
        self._uri = None

    def uri(self, refrescar=False):
        if self._uri is None or refrescar:
            with ns() as n:
                self._uri = n.lookup(self.nombre)
        return self._uri

    def _invocar(self, uri, metodo, args):
        with Pyro5.api.Proxy(uri) as p:
            p._pyroTimeout = self.timeout
            return getattr(p, metodo)(*args)

    def llamar(self, metodo, *args):
        uri = self.uri()
        try:
            return self._invocar(uri, metodo, args)
        except CommunicationError:
            try:
                nueva = self.uri(refrescar=True)
            except NamingError:
                raise                          # sin nombres, no hay otra dirección que probar
            if nueva == uri:
                raise
            log(f"{self.corto} cambió de dirección, ahora {nueva}")
            return self._invocar(nueva, metodo, args)


def con_reintento(remoto, metodo, *args, intentos=3):
    """Reintenta con espera exponencial (1, 2, 4 s) y al final da un error claro.

    Semántica AL MENOS UNA VEZ: si la llamada llegó pero la respuesta se perdió,
    el reintento la repite. Por eso solo se usa con operaciones que se pueden
    repetir sin daño (consultas, o unir, que la segunda vez dice 'ya existe').
    """
    for n in range(intentos):
        try:
            return remoto.llamar(metodo, *args)
        except (CommunicationError, NamingError) as e:
            if n + 1 == intentos:
                break
            log(f"{remoto.corto}.{metodo} intento {n + 1}/{intentos} falló "
                f"({type(e).__name__}), espero {2 ** n} s")
            time.sleep(2 ** n)
    log(f"{remoto.corto}.{metodo} falló {intentos} veces, me rindo")
    raise NoDisponible(f"{remoto.corto} no está disponible, intenta en un rato")
