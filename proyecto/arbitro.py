"""
Árbitro de rondas: elección de líder entre los workers (algoritmo del matón,
Bully), adaptado de semana16/laboratorio/nodo_bully.py.

Qué decide en nuestro dominio
  El juego va por rondas de RONDA segundos. Al cerrar una ronda, el jugador
  que más puntos sumó en ella recibe un bono. Ese cierre lo debe hacer UN SOLO
  nodo: si dos workers cerraran la misma ronda, el bono se entregaría dos veces
  (o se cerrarían dos rondas seguidas). Los workers son réplicas iguales, así
  que eligen entre ellos a uno, el árbitro, y solo él cierra rondas.

Reglas del Bully (Garcia-Molina 1982; Tanenbaum y Van Steen, cap. 6)
  1. Gana el MI_ID más alto que esté vivo.
  2. Quien nota que el árbitro no responde manda ELECCION a los de id mayor.
  3. Si alguno mayor contesta OK, ese se hace cargo. Si nadie contesta, se
     proclama árbitro y avisa COORDINADOR a los menores.
  4. Un nodo que vuelve de una caída inicia elección y, si es el mayor, recupera
     el puesto (regreso del líder caído).

Agregado: token de cerca (época)
  Al proclamarse, el árbitro pide a Juegos una época nueva (siempre crece y se
  guarda en disco). Juegos.cerrar_ronda() rechaza a quien trae una época vieja.
  Así un árbitro que estuvo congelado (docker compose pause) o aislado de la red
  y vuelve creyéndose líder no puede cerrar rondas: el rechazo le avisa que ya
  no es árbitro y llama a elección.

Nombres
  sd.<EQUIPO>.worker.<MI_ID>   cada nodo, para que los demás lo encuentren
  sd.<EQUIPO>.arbitro          el árbitro actual (lo usa el cliente para mirar)
"""
import threading
import time

import Pyro5.api
import Pyro5.errors
from Pyro5.errors import CommunicationError, NamingError

from comun import Remoto, log, nombre, ns

PREFIJO = nombre("worker.")


def _proxy(uri, timeout):
    p = Pyro5.api.Proxy(uri)
    p._pyroTimeout = timeout
    return p


@Pyro5.api.expose
@Pyro5.api.behavior(instance_mode="single")
class Arbitro:
    def __init__(self, mi_id, ronda, latido=1.0, espera_coord=3.0):
        self.mi_id = mi_id
        self.yo = f"worker{mi_id}"
        self.ronda_seg = ronda
        self.latido = latido
        self.espera_coord = espera_coord
        self.lider = None          # id del árbitro que conozco
        self.epoca = None          # mi token de cerca, solo si yo soy el árbitro
        self.uri = None
        self.cerradas = 0
        self.juegos = Remoto("juegos", timeout=3.0)
        self._en_eleccion = threading.Lock()
        self._anuncio = threading.Event()
        self._conocidos = {}       # última dirección conocida de cada nodo {id: uri}
        self._ns_caido = False
        self._juegos_caido = False

    # ---------------------------------------------------------------- mensajes remotos
    def ping(self):
        return self.mi_id

    def eleccion(self, desde_id):
        """Un nodo menor pregunta. Contesto OK (soy mayor y estoy vivo) y me hago cargo."""
        log(f"recibo ELECCION de worker{desde_id}, contesto OK")
        threading.Thread(target=self._responder_eleccion, args=(desde_id,), daemon=True).start()
        return True

    def _responder_eleccion(self, desde_id):
        with self._en_eleccion:      # si ya hay una elección en curso, espero a que termine
            pass
        if self.lider == self.mi_id and self.epoca is not None:
            log(f"ya soy el árbitro, le repito el anuncio a worker{desde_id}")
            self._avisar(desde_id)
        else:
            self.iniciar_eleccion()

    def _avisar(self, id_nodo):
        uri = self._pares().get(id_nodo)
        try:
            if uri:
                _proxy(uri, 1.5).coordinador(self.mi_id)
        except CommunicationError:
            log(f"no pude avisar a worker{id_nodo}, está caído")

    def coordinador(self, lider_id):
        if lider_id < self.mi_id:
            log(f"worker{lider_id} dice ser árbitro, pero yo soy mayor. Inicio elección")
            threading.Thread(target=self.iniciar_eleccion, kwargs={"forzar": True}, daemon=True).start()
            return False
        if self.lider == self.mi_id:
            log(f"dejo de ser árbitro, worker{lider_id} es mayor")
        if self.lider != lider_id:
            log(f"acepto a worker{lider_id} como ÁRBITRO")
        self.lider, self.epoca = lider_id, None
        self._anuncio.set()
        return True

    def estado(self):
        return {"nodo": self.yo, "lider": f"worker{self.lider}" if self.lider else None,
                "soy_arbitro": self.lider == self.mi_id, "epoca": self.epoca,
                "rondas_cerradas_por_mi": self.cerradas, "ronda_cada_s": self.ronda_seg}

    # ---------------------------------------------------------------- pares y nombres
    def _pares(self):
        """Los demás nodos {id: uri}. Si nombres no responde, uso los que ya conocía."""
        try:
            with ns() as n:
                registrados = n.list(prefix=PREFIJO)
                if self.lider == self.mi_id and nombre("arbitro") not in n.list(prefix=nombre("arbitro")):
                    n.register(nombre("arbitro"), self.uri)     # nombres se reinició
            if self._ns_caido:
                log("el servidor de nombres volvió a responder")
                self._ns_caido = False
            for n_, uri in registrados.items():
                try:
                    self._conocidos[int(n_[len(PREFIJO):])] = uri
                except ValueError:
                    continue
        except Pyro5.errors.PyroError:
            if not self._ns_caido:
                log("el servidor de nombres NO RESPONDE, sigo con las direcciones que ya conocía")
                self._ns_caido = True
        return {i: u for i, u in self._conocidos.items() if i != self.mi_id}

    # ---------------------------------------------------------------- elección
    def iniciar_eleccion(self, forzar=False):
        """forzar=True solo cuando un menor se declaró árbitro y hay que corregirlo."""
        if not self._en_eleccion.acquire(blocking=False):
            return
        try:
            if not forzar and self.lider == self.mi_id and self.epoca is not None:
                return                  # otra llamada ya me hizo árbitro hace un instante
            while True:
                self._anuncio.clear()
                mayores = {i: u for i, u in self._pares().items() if i > self.mi_id}
                log(f"ELECCION, pregunto a los mayores {['worker%d' % i for i in sorted(mayores)] or 'ninguno'}")
                alguien = False
                for i in sorted(mayores):
                    try:
                        if _proxy(mayores[i], 1.5).eleccion(self.mi_id):
                            log(f"worker{i} contestó OK, espero su anuncio")
                            alguien = True
                    except CommunicationError:
                        log(f"worker{i} no responde")
                if not alguien:
                    self._proclamarse()
                    return
                if self._anuncio.wait(self.espera_coord) and self.lider and self.lider > self.mi_id:
                    return
                log("nadie anunció ser árbitro a tiempo, repito la elección")
        finally:
            self._en_eleccion.release()

    def _proclamarse(self):
        # Primero la época y DESPUÉS me declaro árbitro: si fuera al revés, el
        # bucle arbitrar() vería "soy árbitro sin época" y pediría otra.
        self.epoca = None
        self._pedir_epoca()
        self.lider = self.mi_id
        try:
            with ns() as n:
                n.register(nombre("arbitro"), self.uri)
        except Pyro5.errors.PyroError:
            log("no pude registrarme como árbitro, el servidor de nombres no responde")
        log(f"*** SOY EL ÁRBITRO *** época {self.epoca}")
        for i, uri in sorted(self._pares().items()):
            if i < self.mi_id:
                try:
                    _proxy(uri, 1.5).coordinador(self.mi_id)
                except CommunicationError:
                    log(f"no pude avisar a worker{i}, está caído")

    def _pedir_epoca(self):
        try:
            self.epoca = self.juegos.llamar("nueva_epoca", self.yo)
        except (CommunicationError, NamingError):
            log("juegos no responde, sin época todavía (no cierro rondas hasta tenerla)")

    # ---------------------------------------------------------------- bucles
    def vigilar(self):
        """Latido. Si no soy árbitro, reviso que el árbitro responda."""
        while True:
            time.sleep(self.latido)
            pares = self._pares()
            if self._en_eleccion.locked() or self.lider == self.mi_id:
                continue
            if self.lider is None:
                self.iniciar_eleccion()
                continue
            try:
                uri = pares.get(self.lider)
                if uri is None:
                    raise CommunicationError("no está registrado")
                _proxy(uri, 1.5).ping()
            except CommunicationError:
                log(f"el árbitro worker{self.lider} NO RESPONDE")
                self.lider = None
                self.iniciar_eleccion()

    def arbitrar(self):
        """Solo hace algo si soy el árbitro: cierra la ronda cuando se cumple el tiempo.

        El tiempo lo mide Juegos con su propio reloj, así un árbitro nuevo
        sigue la misma ronda y no importa que los relojes de los nodos difieran.
        """
        while True:
            time.sleep(1)
            if self.lider != self.mi_id or self._en_eleccion.locked():
                continue
            try:
                if self.epoca is None:          # me proclamé con juegos caído
                    self._pedir_epoca()
                    if self.epoca is None:
                        continue
                epoca = self.epoca
                r = self.juegos.llamar("ronda")
                if self._juegos_caido:
                    log("juegos volvió a responder")
                    self._juegos_caido = False
                if r["epoca"] != epoca:
                    # Otro nodo se proclamó mientras yo no estaba (congelado o aislado).
                    self._destituir(f"la época vigente es {r['epoca']} ({r['lider']}) y la mía {epoca}")
                    continue
                if r["segundos"] < self.ronda_seg:
                    continue
                # Si me congelan JUSTO AQUÍ, entre leer y cerrar, el token de cerca
                # es lo único que impide que cierre una ronda que ya no me toca.
                res = self.juegos.llamar("cerrar_ronda", r["ronda"], epoca, self.yo)
            except (CommunicationError, NamingError) as e:
                if not self._juegos_caido:
                    log(f"no pude hablar con juegos ({type(e).__name__}), la ronda espera")
                self._juegos_caido = True
                continue
            if res["cerrada"]:
                self.cerradas += 1
                quien = f"gana {res['ganador']} +{res['bono']}" if res["ganador"] else "sin ganador"
                log(f"cerré la ronda {res['ronda']} con época {epoca}: {quien}")
            elif res["motivo"] == "epoca":
                self._destituir(f"Juegos RECHAZÓ mi cierre por token de cerca: mi época {epoca}, "
                                f"vigente {res['vigente']} ({res['lider']})")

    def _destituir(self, motivo):
        log(f"{motivo}. Ya no soy árbitro, llamo a elección")
        self.lider, self.epoca = None, None
        threading.Thread(target=self.iniciar_eleccion, daemon=True).start()

    def partir(self, uri):
        """Ya publicado como sd.<EQUIPO>.worker.<id>: primera elección y bucles."""
        self.uri = uri
        time.sleep(1)
        threading.Thread(target=self.iniciar_eleccion, daemon=True).start()
        threading.Thread(target=self.vigilar, daemon=True).start()
        threading.Thread(target=self.arbitrar, daemon=True).start()
