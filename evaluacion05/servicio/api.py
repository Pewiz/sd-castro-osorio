"""
Puerta REST pública del servicio de juegos (viene de semana07/laboratorio/api.py).

El cliente SOLO habla HTTP con Nginx. Nginx reparte entre api1 y api2.
La API no guarda nada: traduce cada petición a gRPC (síncrono) o a un mensaje
en RabbitMQ (asíncrono).

  Ruta síncrona, REST -> gRPC con deadline
    GET  /jugadores                    -> Tabla
    POST /jugadores                    -> Unir
    POST /jugadores/{jugador}/puntos   -> Anotar
    GET  /partidas/{tarea}             -> EstadoPartida (consultar el resultado)

  Ruta asíncrona, REST -> cola -> worker -> gRPC
    POST /partidas                     -> deja la partida en la cola 'partidas' y responde 202

Variables
  REPLICA       nombre de la réplica, aparece en cada respuesta
  GRPC_DESTINO  (servidor:50051)
  DEADLINE      (2) segundos como máximo que la API espera al servidor gRPC
"""
import os
import socket
import uuid

import grpc
from fastapi import FastAPI, HTTPException, Path
from pydantic import BaseModel, Field

import cola
import juegos_pb2 as pb
import juegos_pb2_grpc as pb_grpc

REPLICA = os.getenv("REPLICA", socket.gethostname())
GRPC_DESTINO = os.getenv("GRPC_DESTINO", "servidor:50051")
DEADLINE = float(os.getenv("DEADLINE", "2"))

# Un canal por réplica, se reutiliza. Si el servidor se cae, gRPC reconecta solo;
# las opciones acortan la espera entre intentos de reconexión (por defecto llega a 120 s).
canal = grpc.insecure_channel(GRPC_DESTINO, options=[
    ("grpc.initial_reconnect_backoff_ms", 500),
    ("grpc.min_reconnect_backoff_ms", 500),
    ("grpc.max_reconnect_backoff_ms", 2000),
])
stub = pb_grpc.JuegosStub(canal)

# Código gRPC -> código HTTP
CODIGOS = {
    grpc.StatusCode.INVALID_ARGUMENT: 400,
    grpc.StatusCode.NOT_FOUND: 404,
    grpc.StatusCode.ALREADY_EXISTS: 409,
    grpc.StatusCode.UNAVAILABLE: 503,         # el servidor gRPC no está
    grpc.StatusCode.DEADLINE_EXCEEDED: 504,   # el servidor no respondió dentro del plazo
}

app = FastAPI(title="Servicio de juegos", version="5.0",
              description="Evaluación 5. Nginx -> FastAPI -> gRPC y RabbitMQ.")

NOMBRE = r"^[a-z0-9_]{1,30}$"
JUGADOR = Path(pattern=NOMBRE, description="nombre del jugador, sin espacios")


class NuevoJugador(BaseModel):
    jugador: str = Field(pattern=NOMBRE)


class Anotacion(BaseModel):
    puntos: int = Field(gt=0)


class Jugada(BaseModel):
    jugador: str = Field(pattern=NOMBRE)
    puntos: int = Field(gt=0)


class Partida(BaseModel):
    jugadas: list[Jugada] = Field(min_length=1, description="todas las jugadas de la partida")


def llamar(metodo, solicitud):
    """Llamada gRPC con plazo máximo. Nunca espera más de DEADLINE segundos."""
    try:
        return metodo(solicitud, timeout=DEADLINE)
    except grpc.RpcError as e:
        raise HTTPException(CODIGOS.get(e.code(), 500),
                            {"error": e.code().name, "detalle": e.details(), "replica": REPLICA})


def tabla(jugadores):
    return {j.jugador: j.puntos for j in jugadores}


# ------------------------------------------------------------------ síncrono
@app.get("/salud")
def salud():
    return {"estado": "ok", "replica": REPLICA}


@app.get("/jugadores")
def listar():
    r = llamar(stub.Tabla, pb.TablaSolicitud())
    return {"jugadores": tabla(r.jugadores), "replica": REPLICA}


@app.post("/jugadores", status_code=201)
def unir(nuevo: NuevoJugador):
    r = llamar(stub.Unir, pb.UnirSolicitud(id_solicitud=uuid.uuid4().hex[:8], jugador=nuevo.jugador))
    return {"jugador": r.jugador, "puntos": r.puntos, "replica": REPLICA}


@app.post("/jugadores/{jugador}/puntos", status_code=201)
def anotar(anotacion: Anotacion, jugador: str = JUGADOR):
    r = llamar(stub.Anotar, pb.AnotarSolicitud(id_solicitud=uuid.uuid4().hex[:8],
                                               jugador=jugador, puntos=anotacion.puntos))
    return {"jugador": r.jugador, "puntos": r.puntos, "replica": REPLICA}


# ------------------------------------------------------------------ asíncrono
@app.post("/partidas", status_code=202)
def cerrar_partida(partida: Partida):
    """El juego termina una partida y manda todas sus jugadas. No espera a que se
    apliquen: recibe un número de tarea y consulta el resultado después."""
    tarea = uuid.uuid4().hex[:8]
    try:
        cola.publicar({"tarea": tarea, "jugadas": [j.model_dump() for j in partida.jugadas]})
    except Exception as e:                    # broker caído o no confirmó
        raise HTTPException(503, {"error": "COLA_NO_DISPONIBLE", "detalle": type(e).__name__,
                                  "replica": REPLICA})
    return {"tarea": tarea, "estado": "en_cola", "consultar": f"/partidas/{tarea}", "replica": REPLICA}


@app.get("/partidas/{tarea}")
def estado_partida(tarea: str = Path(pattern=r"^[a-f0-9]{8}$")):
    r = llamar(stub.EstadoPartida, pb.EstadoSolicitud(tarea=tarea))
    return {"tarea": r.tarea, "estado": r.estado, "detalle": r.detalle,
            "jugadores": tabla(r.jugadores), "replica": REPLICA}
