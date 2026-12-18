"""Nodo que participa en la elección de líder con el algoritmo del matón (Bully).

Reglas del algoritmo (Garcia-Molina, 1982; Tanenbaum y Van Steen, cap. 6)
1. Cada nodo tiene un número (MI_ID). Gana siempre el número más alto que esté vivo.
2. Cuando un nodo nota que el líder no responde, manda ELECCION a todos los de
   número mayor.
3. Si alguno mayor contesta OK, ese se hace cargo y el que preguntó espera el
   anuncio. Si nadie mayor contesta, se proclama líder y manda COORDINADOR a
   todos los menores.
4. Un nodo que vuelve después de caerse inicia una elección. Si es el mayor,
   le quita el puesto al líder actual (por eso se llama "matón").

Además, el líder se registra en el servidor de nombres como sd.<EQUIPO>.lider,
así los clientes siempre lo encuentran con PYRONAME, sin saber quién es.

Si el servidor de nombres se cae, los nodos siguen funcionando con las
direcciones que ya conocían, pero los clientes nuevos no encuentran al líder.
El servidor de nombres también es un punto único de falla.

Variables
- MI_ID         número del nodo (1, 2, 3...)
- LATIDO        cada cuántos segundos revisa que el líder siga vivo (1)
- ESPERA_COORD  cuánto espera el anuncio del ganador antes de reintentar (3)
"""
import os
import threading
import time

import Pyro5.api
import Pyro5.errors

from comun import log, nombre, ns, proxy_uri, publicar

MI_ID = int(os.environ.get("MI_ID", "1"))
LATIDO = float(os.environ.get("LATIDO", "1"))
ESPERA_COORD = float(os.environ.get("ESPERA_COORD", "3"))
YO = f"nodo{MI_ID}"
PREFIJO = nombre("nodo.")


@Pyro5.api.expose
@Pyro5.api.behavior(instance_mode="single")
class Nodo:
    def __init__(self, mi_id):
        self.mi_id = mi_id
        self.lider = None
        self.uri = None
        self._en_eleccion = threading.Lock()
        self._anuncio = threading.Event()
        self._conocidos = {}       # última dirección conocida de cada nodo, {id: uri}
        self._ns_caido = False
        self.atendidos = 0

    # ---------------------------------------------------------------- mensajes remotos
    def ping(self):
        return self.mi_id

    def eleccion(self, desde_id):
        """Un nodo menor me avisa que hay elección. Le contesto OK y sigo yo con la elección."""
        log(YO, f"recibo ELECCION de nodo{desde_id}, contesto OK y me hago cargo")
        threading.Thread(target=self.iniciar_eleccion, daemon=True).start()
        return True

    def coordinador(self, lider_id):
        """Un nodo anuncia que ganó."""
        if lider_id < self.mi_id:
            log(YO, f"nodo{lider_id} dice ser líder, pero yo soy mayor. Inicio elección")
            threading.Thread(target=self.iniciar_eleccion, daemon=True).start()
            return False
        self.lider = lider_id
        self._anuncio.set()
        log(YO, f"acepto a nodo{lider_id} como LÍDER")
        return True

    def quien_es_lider(self):
        return self.lider

    def atender(self, pedido):
        """Trabajo que solo hace el líder. En el proyecto, aquí va lo que su dominio necesita que haga uno solo."""
        if self.lider != self.mi_id:
            raise RuntimeError(f"nodo{self.mi_id} no es el líder")
        self.atendidos += 1
        return f"nodo{self.mi_id} (líder) atendió el pedido {pedido}"

    # ---------------------------------------------------------------- lógica local
    def _pares(self):
        """Los demás nodos, como {id: uri}. Se consulta el servidor de nombres y se recuerda la respuesta.

        Si el servidor de nombres no responde, se usan las direcciones que ya se conocían.
        """
        try:
            with ns() as servidor:
                registrados = servidor.list(prefix=PREFIJO)
                if nombre(f"nodo.{self.mi_id}") not in registrados:
                    # El servidor de nombres se reinició y perdió su lista. Me anoto de nuevo.
                    servidor.register(nombre(f"nodo.{self.mi_id}"), self.uri)
                    if self.lider == self.mi_id:
                        servidor.register(nombre("lider"), self.uri)
                    log(YO, "el servidor de nombres no me tenía anotado, me registro otra vez")
            if self._ns_caido:
                log(YO, "el servidor de nombres volvió a responder")
                self._ns_caido = False
            for n, uri in registrados.items():
                try:
                    self._conocidos[int(n[len(PREFIJO):])] = uri
                except ValueError:
                    continue
        except Pyro5.errors.PyroError:
            if not self._ns_caido:
                log(YO, "el servidor de nombres NO RESPONDE, sigo con las direcciones que ya conocía")
                self._ns_caido = True
        return {i: uri for i, uri in self._conocidos.items() if i != self.mi_id}

    def iniciar_eleccion(self):
        if not self._en_eleccion.acquire(blocking=False):
            return  # ya hay una elección en curso en este nodo
        try:
            while True:
                self._anuncio.clear()
                mayores = {i: u for i, u in self._pares().items() if i > self.mi_id}
                log(YO, f"ELECCION, pregunto a los mayores {sorted(mayores) or 'ninguno'}")
                alguien = False
                for i in sorted(mayores):
                    try:
                        if proxy_uri(mayores[i]).eleccion(self.mi_id):
                            log(YO, f"nodo{i} contestó OK, espero su anuncio")
                            alguien = True
                    except Pyro5.errors.CommunicationError:
                        log(YO, f"nodo{i} no responde")
                if not alguien:
                    self._proclamarse()
                    return
                if self._anuncio.wait(ESPERA_COORD) and self.lider is not None and self.lider > self.mi_id:
                    return
                log(YO, "nadie anunció ser líder a tiempo, repito la elección")
        finally:
            self._en_eleccion.release()

    def _proclamarse(self):
        self.lider = self.mi_id
        try:
            with ns() as servidor:
                servidor.register(nombre("lider"), self.uri)
            log(YO, "*** SOY EL LÍDER *** registrado como " + nombre("lider"))
        except Pyro5.errors.PyroError:
            log(YO, "*** SOY EL LÍDER *** pero no pude registrarme, el servidor de nombres no responde")
        for i, uri in sorted(self._pares().items()):
            if i < self.mi_id:
                try:
                    proxy_uri(uri).coordinador(self.mi_id)
                except Pyro5.errors.CommunicationError:
                    log(YO, f"no pude avisar a nodo{i}, está caído")

    def vigilar(self):
        """Latido. Si no soy líder, reviso cada LATIDO segundos que el líder responda."""
        while True:
            time.sleep(LATIDO)
            pares = self._pares()   # también me vuelve a registrar si el servidor de nombres se reinició
            if self._en_eleccion.locked() or self.lider == self.mi_id:
                continue
            if self.lider is None:
                self.iniciar_eleccion()
                continue
            uri = pares.get(self.lider)
            try:
                if uri is None:
                    raise Pyro5.errors.CommunicationError("no está registrado")
                proxy_uri(uri).ping()
            except Pyro5.errors.CommunicationError:
                log(YO, f"el líder nodo{self.lider} NO RESPONDE")
                self.lider = None
                self.iniciar_eleccion()


if __name__ == "__main__":
    nodo = Nodo(MI_ID)
    _, nodo.uri = publicar(YO, nodo, f"nodo.{MI_ID}")
    time.sleep(1)
    nodo.iniciar_eleccion()
    nodo.vigilar()
