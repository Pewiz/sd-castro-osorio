"""banco.py, un banco que participa en transacciones distribuidas (demo del jueves, semana 15).

Guarda saldos en memoria y atiende por HTTP dos familias de operaciones.

Commit en dos fases (2PC), el banco es PARTICIPANTE
    POST /prepare   {"tx", "cuenta", "delta"}  bloquea la cuenta y VOTA si o no
    POST /commit    {"tx"}                     aplica el cambio y libera el bloqueo
    POST /abort     {"tx"}                     descarta el cambio y libera el bloqueo
  Despues de votar que si, el banco queda EN DUDA. No puede confirmar ni abortar por
  su cuenta, tiene que esperar la decision del coordinador con la cuenta bloqueada.

Saga, el banco ejecuta transacciones LOCALES
    POST /aplicar   {"op", "cuenta", "delta"}  aplica el cambio de inmediato
    POST /compensar {"op"}                     deshace una operacion ya aplicada
  Las dos son idempotentes. Si llega dos veces la misma "op", la segunda no hace nada.

Consulta
    GET /estado     saldos, cuentas bloqueadas y transacciones en duda

Variables de entorno
    NOMBRE   nombre del banco para los logs (por defecto banco)
    PUERTO   puerto HTTP (por defecto 7000)
    SALDOS   saldos iniciales en JSON, por ejemplo {"ana": 1000}

Simplificacion de la demo. El estado vive en memoria, si el banco se reinicia lo pierde.
Un participante real escribe en disco su voto antes de responder.
"""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NOMBRE = os.environ.get("NOMBRE", "banco")
PUERTO = int(os.environ.get("PUERTO", "7000"))
SALDOS = json.loads(os.environ.get("SALDOS", '{"ana": 1000}'))

BLOQUEOS = {}      # cuenta -> tx que la tiene bloqueada
PREPARADAS = {}    # tx -> [(cuenta, delta), ...], transacciones en duda
APLICADAS = {}     # op -> (cuenta, delta), operaciones de saga ya aplicadas
COMPENSADAS = set()  # op ya compensadas o anuladas antes de llegar
candado = threading.Lock()


def log(*partes):
    print(f"[{time.strftime('%H:%M:%S')}] [{NOMBRE}]", *partes, flush=True)


def revisar(cuenta, delta, tx=None):
    """Devuelve None si el cambio se puede hacer, o el motivo por el que no."""
    if cuenta not in SALDOS:
        return f"la cuenta {cuenta} no existe"
    if cuenta in BLOQUEOS and BLOQUEOS[cuenta] != tx:
        return f"la cuenta {cuenta} esta bloqueada por la transaccion {BLOQUEOS[cuenta]}"
    if SALDOS[cuenta] + delta < 0:
        return f"saldo insuficiente en {cuenta} (tiene {SALDOS[cuenta]})"
    return None


def prepare(d):
    tx, cuenta, delta = d["tx"], d["cuenta"], int(d["delta"])
    motivo = revisar(cuenta, delta, tx)
    if motivo:
        log(f"tx {tx} PREPARE {cuenta} {delta:+d} -> voto NO, {motivo}")
        return 200, {"voto": "no", "motivo": motivo}
    BLOQUEOS[cuenta] = tx
    cambios = PREPARADAS.setdefault(tx, [])
    if (cuenta, delta) not in cambios:      # un PREPARE repetido no se anota dos veces
        cambios.append((cuenta, delta))
    log(f"tx {tx} PREPARE {cuenta} {delta:+d} -> voto SI, cuenta bloqueada, quedo EN DUDA")
    return 200, {"voto": "si"}


def commit(d):
    tx = d["tx"]
    if tx in PREPARADAS:
        for cuenta, delta in PREPARADAS.pop(tx):
            SALDOS[cuenta] += delta
            BLOQUEOS.pop(cuenta, None)
            log(f"tx {tx} COMMIT, {cuenta} queda en {SALDOS[cuenta]}, bloqueo liberado")
    else:
        log(f"tx {tx} COMMIT repetido o desconocido, no hago nada")
    return 200, {"ok": True}


def abort(d):
    tx = d["tx"]
    if tx in PREPARADAS:
        for cuenta, _ in PREPARADAS.pop(tx):
            BLOQUEOS.pop(cuenta, None)
            log(f"tx {tx} ABORT, {cuenta} sin cambios, bloqueo liberado")
    else:
        log(f"tx {tx} ABORT, no tenia nada preparado")
    return 200, {"ok": True}


def aplicar(d):
    op, cuenta, delta = d["op"], d["cuenta"], int(d["delta"])
    if op in APLICADAS:
        log(f"op {op} APLICAR repetida, ya estaba hecha (idempotente)")
        return 200, {"ok": True, "repetida": True}
    if op in COMPENSADAS:
        log(f"op {op} APLICAR llego despues de su compensacion, no se aplica")
        return 409, {"ok": False, "motivo": f"la operacion {op} ya fue compensada"}
    motivo = revisar(cuenta, delta)
    if motivo:
        log(f"op {op} APLICAR {cuenta} {delta:+d} -> RECHAZADA, {motivo}")
        return 409, {"ok": False, "motivo": motivo}
    SALDOS[cuenta] += delta
    APLICADAS[op] = (cuenta, delta)
    log(f"op {op} APLICAR {cuenta} {delta:+d} -> hecho, {cuenta} queda en {SALDOS[cuenta]}")
    return 200, {"ok": True}


def compensar(d):
    op = d["op"]
    if op in APLICADAS and op not in COMPENSADAS:
        cuenta, delta = APLICADAS[op]
        SALDOS[cuenta] -= delta
        COMPENSADAS.add(op)
        log(f"op {op} COMPENSAR -> deshecho, {cuenta} vuelve a {SALDOS[cuenta]}")
    else:
        COMPENSADAS.add(op)   # si el APLICAR llegara atrasado, ya no se aplica
        log(f"op {op} COMPENSAR, nada que deshacer (idempotente)")
    return 200, {"ok": True}


RUTAS = {"/prepare": prepare, "/commit": commit, "/abort": abort, "/aplicar": aplicar, "/compensar": compensar}


class Manejador(BaseHTTPRequestHandler):
    def _responder(self, codigo, cuerpo):
        datos = json.dumps(cuerpo).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)

    def do_GET(self):
        if self.path != "/estado":
            return self._responder(404, {"error": "ruta desconocida"})
        with candado:
            self._responder(200, {"nombre": NOMBRE, "saldos": dict(SALDOS),
                                  "bloqueos": dict(BLOQUEOS), "en_duda": sorted(PREPARADAS)})

    def do_POST(self):
        funcion = RUTAS.get(self.path)
        if not funcion:
            return self._responder(404, {"error": "ruta desconocida"})
        largo = int(self.headers.get("Content-Length", "0"))
        datos = json.loads(self.rfile.read(largo) or b"{}")
        with candado:
            codigo, cuerpo = funcion(datos)
        self._responder(codigo, cuerpo)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    log(f"escuchando en el puerto {PUERTO}, saldos iniciales {SALDOS}")
    ThreadingHTTPServer(("0.0.0.0", PUERTO), Manejador).serve_forever()
