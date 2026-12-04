"""
Servidor gRPC del servicio de juegos. Es el único nodo con estado.

Viene de semana11/laboratorio/servidor_grpc.py con tres cambios (Evaluación 5)
  1. Deduplicación SIEMPRE activa. Cada id_solicitud (o tarea) se aplica una sola vez.
  2. La tabla, los ids ya aplicados y los resultados de las partidas se guardan
     en disco (ARCHIVO), en la misma escritura. Si el servidor se cae y vuelve,
     no pierde ni la tabla ni la memoria de duplicados.
  3. Dos operaciones nuevas para la ruta asíncrona: AplicarPartida (la llama el
     worker) y EstadoPartida (la llama la API cuando el cliente pregunta).

Variables
  PUERTO   (50051)
  ARCHIVO  (/datos/estado.json)  dónde se guarda el estado, en un volumen de Docker
  DEMORA   (0)  segundos que espera DESPUÉS de aplicar y ANTES de responder.
                Sirve para provocar un servidor lento y ver el deadline de la API.
"""
import json
import os
import signal
import threading
import time
from concurrent import futures

import grpc

import dominio
import juegos_pb2 as pb
import juegos_pb2_grpc as pb_grpc

PUERTO = os.getenv("PUERTO", "50051")
ARCHIVO = os.getenv("ARCHIVO", "/datos/estado.json")
DEMORA = float(os.getenv("DEMORA", "0"))

_lock = threading.Lock()   # una sola modificación a la vez, y la escritura a disco va adentro
_vistas = {}               # id_solicitud -> ["ok", {...}] o ["error", "CODIGO", "detalle"]
_partidas = {}             # tarea -> {"estado", "detalle", "jugadores"}


def log(msg):
    print(time.strftime("[%H:%M:%S]"), "[servidor]", msg, flush=True)


# ------------------------------------------------------------------ disco
def cargar():
    if not os.path.exists(ARCHIVO):
        log(f"no hay {ARCHIVO}, parto con la tabla inicial {dominio.tabla()}")
        return
    with open(ARCHIVO, encoding="utf-8") as f:
        datos = json.load(f)
    dominio.importar(datos["puntajes"])
    _vistas.update(datos["vistas"])
    _partidas.update(datos["partidas"])
    log(f"estado recuperado de disco: tabla {dominio.tabla()}, "
        f"{len(_vistas)} ids y {len(_partidas)} partidas ya aplicadas")


def guardar():
    """Se llama con _lock tomado. Escribe en un temporal y lo renombra,
    así el archivo nunca queda a medio escribir si el servidor muere."""
    os.makedirs(os.path.dirname(ARCHIVO), exist_ok=True)
    tmp = ARCHIVO + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"puntajes": dominio.exportar(), "vistas": _vistas, "partidas": _partidas}, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, ARCHIVO)


def demorar():
    if DEMORA:
        log(f"DEMORA={DEMORA:g}, el cambio YA está aplicado, demoro la respuesta")
        time.sleep(DEMORA)


def jugadores_pb(puntajes):
    return [pb.Jugador(jugador=j, puntos=p) for j, p in sorted(puntajes.items())]


# ------------------------------------------------------------------ servicio
class Juegos(pb_grpc.JuegosServicer):

    def Tabla(self, request, context):
        tabla = dominio.tabla()
        log(f"Tabla -> {tabla}")
        demorar()
        return pb.TablaRespuesta(jugadores=jugadores_pb(tabla))

    def Unir(self, request, context):
        return self._modificar("Unir", request.id_solicitud, context, "ALREADY_EXISTS",
                               lambda: dominio.unir(request.jugador))

    def Anotar(self, request, context):
        return self._modificar("Anotar", request.id_solicitud, context, "NOT_FOUND",
                               lambda: dominio.anotar(request.jugador, request.puntos))

    def _modificar(self, nombre, ids, context, codigo_dominio, aplicar):
        """Toda operación síncrona que cambia estado pasa por aquí."""
        if not ids:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "falta id_solicitud")
        with _lock:
            if ids in _vistas:
                log(f"{nombre} id={ids} REPETIDO, devuelvo lo guardado sin aplicar de nuevo")
                r = _vistas[ids]
            else:
                try:
                    r = ["ok", aplicar()]
                except dominio.ErrorParametros as e:
                    r = ["error", "INVALID_ARGUMENT", str(e)]
                except dominio.ErrorDominio as e:
                    r = ["error", codigo_dominio, str(e)]
                _vistas[ids] = r
                guardar()                     # se guarda ANTES de responder
                log(f"{nombre} id={ids} -> {r[1] if r[0] == 'ok' else r[2]}")
        if r[0] == "error":
            context.abort(getattr(grpc.StatusCode, r[1]), r[2])
        demorar()
        return pb.Jugador(**r[1])

    def AplicarPartida(self, request, context):
        """Aplica todas las jugadas de una partida o ninguna. La tarea es la clave
        de duplicados: si el worker la manda dos veces, la segunda no suma."""
        tarea = request.tarea
        with _lock:
            repetida = tarea in _partidas
            if repetida:
                log(f"AplicarPartida tarea={tarea} REPETIDA, no se suma de nuevo")
            else:
                tabla = dominio.tabla()
                error = next((f"el jugador {j.jugador} no existe" for j in request.jugadas
                              if j.jugador.lower() not in tabla), None)
                if error is None:
                    error = next((f"puntos inválidos para {j.jugador}" for j in request.jugadas
                                  if j.puntos <= 0), None)
                if error:
                    _partidas[tarea] = {"estado": "rechazada", "detalle": error, "jugadores": {}}
                else:
                    afectados = {}
                    for j in request.jugadas:
                        afectados[j.jugador.lower()] = dominio.anotar(j.jugador, j.puntos)["puntos"]
                    _partidas[tarea] = {"estado": "aplicada", "jugadores": afectados,
                                        "detalle": f"{len(request.jugadas)} jugadas aplicadas"}
                guardar()
                log(f"AplicarPartida tarea={tarea} -> {_partidas[tarea]}")
            p = _partidas[tarea]
        demorar()
        return pb.PartidaRespuesta(tarea=tarea, estado=p["estado"], detalle=p["detalle"],
                                   jugadores=jugadores_pb(p["jugadores"]), repetida=repetida)

    def EstadoPartida(self, request, context):
        with _lock:
            p = _partidas.get(request.tarea)
        if p is None:
            return pb.PartidaRespuesta(tarea=request.tarea, estado="pendiente",
                                       detalle="sigue en la cola o en un worker (o el id no existe)")
        return pb.PartidaRespuesta(tarea=request.tarea, estado=p["estado"], detalle=p["detalle"],
                                   jugadores=jugadores_pb(p["jugadores"]))


def main():
    cargar()
    servidor = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    pb_grpc.add_JuegosServicer_to_server(Juegos(), servidor)
    servidor.add_insecure_port(f"0.0.0.0:{PUERTO}")
    servidor.start()
    log(f"gRPC escuchando en {PUERTO}, DEMORA={DEMORA:g}, estado en {ARCHIVO}")
    signal.signal(signal.SIGTERM, lambda *_: servidor.stop(1))
    servidor.wait_for_termination()


if __name__ == "__main__":
    main()
