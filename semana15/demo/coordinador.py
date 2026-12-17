"""coordinador.py, mueve plata entre dos bancos de tres formas (demo del jueves, semana 15).

    python coordinador.py 2pc  [--de banco_a:ana] [--a banco_b:beto] [--monto 100]
    python coordinador.py saga [--de banco_a:ana] [--a banco_b:beto] [--monto 100]
    python coordinador.py recuperar

2pc        Commit en dos fases. Fase 1, pide a los dos bancos que se preparen y voten.
           Fase 2, si todos votaron que si manda COMMIT, si alguno voto que no manda ABORT.
saga       Dos transacciones locales seguidas. Paso 1 descuenta en el origen, paso 2
           abona en el destino. Si el paso 2 falla, COMPENSA el paso 1 (devuelve la plata).
recuperar  Lee la bitacora y termina lo que haya quedado a medias. Es lo que hace un
           coordinador real cuando vuelve a levantarse.

Antes de cada paso importante escribe una linea en la bitacora (LOG). Gracias a eso,
despues de una caida se puede saber en que iba cada transaccion. Una transaccion solo se
cierra (evento FIN) cuando todos los bancos acusaron recibo de la decision o de la
compensacion. Si alguno no responde queda pendiente y "recuperar" la reenvia despues.

Variables de entorno
    PAUSA         segundos de espera en el punto critico, para alcanzar a matar el proceso
                  (en 2pc, despues de los votos y antes de decidir. En saga, entre el paso 1 y el 2)
    LOG           archivo de bitacora (por defecto /datos/coordinador.log)
    PUERTO_BANCO  puerto de los bancos (por defecto 7000)
    MAPA          solo para pruebas sin Docker, "banco_a=127.0.0.1:7001,banco_b=127.0.0.1:7002"
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

PAUSA = float(os.environ.get("PAUSA", "0"))
LOG = os.environ.get("LOG", "/datos/coordinador.log")
PUERTO_BANCO = os.environ.get("PUERTO_BANCO", "7000")
MAPA = dict(p.split("=") for p in os.environ.get("MAPA", "").split(",") if "=" in p)


def log(*partes):
    print(f"[{time.strftime('%H:%M:%S')}] [coordinador]", *partes, flush=True)


def anotar(**registro):
    """Agrega una linea a la bitacora y la fuerza a disco antes de seguir."""
    os.makedirs(os.path.dirname(LOG) or ".", exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(registro) + "\n")
        f.flush()
        os.fsync(f.fileno())


def pedir(banco, ruta, cuerpo):
    """POST al banco. Devuelve (codigo, respuesta). Si no contesta, (0, {"motivo": ...})."""
    destino = MAPA.get(banco, f"{banco}:{PUERTO_BANCO}")
    req = urllib.request.Request(f"http://{destino}{ruta}", data=json.dumps(cuerpo).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")
    except Exception as e:
        return 0, {"motivo": f"{banco} no responde ({type(e).__name__})"}


def partir(texto):
    banco, cuenta = texto.split(":")
    return banco, cuenta


def pausa(mensaje):
    if PAUSA > 0:
        log(f"{mensaje}. Espero {PAUSA:g} s. ESTE es el momento de matar al coordinador")
        time.sleep(PAUSA)


# ------------------------------------------------------------------ 2PC
def enviar_decision(tx, decision, pasos):
    """Envia la decision a todos los participantes. True si todos acusaron recibo."""
    todos = True
    for banco in dict.fromkeys(b for b, _, _ in pasos):
        codigo, _ = pedir(banco, "/" + decision, {"tx": tx})
        if codigo == 200:
            log(f"   {decision.upper()} enviado a {banco}")
        else:
            todos = False
            log(f"   {banco} no acuso recibo del {decision.upper()}")
    return todos


def dos_fases(a):
    tx = uuid.uuid4().hex[:6]
    (b1, c1), (b2, c2) = partir(a.de), partir(a.a)
    pasos = [(b1, c1, -a.monto), (b2, c2, +a.monto)]
    anotar(tx=tx, tipo="2pc", evento="INICIO", pasos=pasos)
    log(f"tx {tx}  mover {a.monto} desde {a.de} hacia {a.a} con commit en dos fases")

    log("FASE 1, preparar y votar")
    votos = []
    for banco, cuenta, delta in pasos:
        _, r = pedir(banco, "/prepare", {"tx": tx, "cuenta": cuenta, "delta": delta})
        voto = r.get("voto", "no")
        votos.append(voto)
        log(f"   {banco} vota {voto.upper()}" + (f"  ({r.get('motivo')})" if voto != "si" else ""))
    anotar(tx=tx, evento="VOTOS", votos=votos)

    pausa("Tengo los votos y todavia no decido")

    decision = "commit" if all(v == "si" for v in votos) else "abort"
    anotar(tx=tx, evento="DECISION", decision=decision)
    log(f"FASE 2, la decision es {decision.upper()} y ya quedo escrita en la bitacora")
    if not enviar_decision(tx, decision, pasos):
        log(f"tx {tx} decidida, pero falta el acuse de algun banco. Queda pendiente en la bitacora, ejecutar recuperar cuando vuelva")
        return
    anotar(tx=tx, evento="FIN")
    log(f"tx {tx} terminada, " + ("la plata se movio en los dos bancos" if decision == "commit" else "no cambio nada en ningun banco"))


# ------------------------------------------------------------------ saga
def compensar(op, bancos):
    """Pide deshacer los pasos indicados, en orden inverso. True si todos respondieron."""
    todos = True
    for banco, paso in reversed(bancos):
        codigo, _ = pedir(banco, "/compensar", {"op": f"{op}-{paso}"})
        if codigo != 200:
            todos = False
            log(f"   {banco} no respondio a la compensacion del paso {paso}")
    return todos


def saga(a):
    op = uuid.uuid4().hex[:6]
    (b1, c1), (b2, c2) = partir(a.de), partir(a.a)
    anotar(tx=op, tipo="saga", evento="INICIO", pasos=[(b1, c1, -a.monto), (b2, c2, +a.monto)])
    log(f"saga {op}  mover {a.monto} desde {a.de} hacia {a.a} con dos transacciones locales")

    codigo, r = pedir(b1, "/aplicar", {"op": op + "-1", "cuenta": c1, "delta": -a.monto})
    if codigo == 0:
        log(f"PASO 1 sin respuesta de {b1} ({r.get('motivo')}). No se sabe si se aplico, queda pendiente en la bitacora, ejecutar recuperar")
        return
    if codigo != 200:
        log(f"PASO 1 fallo en {b1} ({r.get('motivo')}). No hay nada que compensar")
        anotar(tx=op, evento="FIN")
        return
    anotar(tx=op, evento="PASO1_OK")
    log(f"PASO 1 listo, {b1} ya desconto {a.monto} de {c1} y lo confirmo. No hay bloqueos")

    pausa("La plata salio del origen y todavia no llega al destino")

    codigo, r = pedir(b2, "/aplicar", {"op": op + "-2", "cuenta": c2, "delta": +a.monto})
    if codigo == 200:
        log(f"PASO 2 listo, {b2} abono {a.monto} en {c2}")
        anotar(tx=op, evento="FIN")
        log(f"saga {op} terminada, la plata llego")
        return
    log(f"PASO 2 fallo en {b2} ({r.get('motivo')})")
    log(f"COMPENSACION, le pido a {b1} que devuelva {a.monto} a {c1}")
    # si el paso 2 no respondio (codigo 0) no se sabe si se aplico, asi que tambien se compensa
    if not compensar(op, [(b1, 1)] + ([(b2, 2)] if codigo == 0 else [])):
        log(f"saga {op} queda pendiente en la bitacora, ejecutar recuperar cuando el banco vuelva")
        return
    anotar(tx=op, evento="COMPENSADO")
    anotar(tx=op, evento="FIN")
    log(f"saga {op} terminada con compensacion, los saldos quedaron como al principio")


# ------------------------------------------------------------------ recuperacion
def recuperar(_):
    if not os.path.exists(LOG):
        log("no hay bitacora, nada que recuperar")
        return
    txs = {}
    with open(LOG, encoding="utf-8") as f:
        for linea in f:
            try:
                r = json.loads(linea)
            except json.JSONDecodeError:
                continue  # ultima linea cortada por la caida
            t = txs.setdefault(r["tx"], {"eventos": []})
            t["eventos"].append(r["evento"])
            t.update({k: v for k, v in r.items() if k in ("tipo", "pasos", "decision")})
    pendientes = {tx: t for tx, t in txs.items() if "FIN" not in t["eventos"]}
    if not pendientes:
        log("la bitacora no tiene transacciones a medias")
        return
    resueltas = 0
    for tx, t in pendientes.items():
        if t["tipo"] == "2pc":
            decision = t.get("decision", "abort")
            motivo = "estaba decidida" if "decision" in t else "no alcance a decidir, lo seguro es abortar"
            log(f"tx {tx} quedo a medias ({motivo}). Envio {decision.upper()} a los participantes")
            if "decision" not in t:
                anotar(tx=tx, evento="DECISION", decision=decision)
            listo = enviar_decision(tx, decision, t["pasos"])
        else:
            log(f"saga {tx} quedo a medias. Compenso sus pasos en orden inverso")
            (b1, _, _), (b2, _, _) = t["pasos"]
            listo = compensar(tx, [(b1, 1), (b2, 2)])
        if listo:
            anotar(tx=tx, evento="FIN")
            resueltas += 1
        else:
            log(f"{tx} sigue pendiente, algun banco no respondio. Repetir recuperar cuando vuelva")
    log(f"{resueltas} de {len(pendientes)} transaccion(es) resuelta(s)")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Coordinador de transacciones distribuidas")
    p.add_argument("modo", choices=["2pc", "saga", "recuperar"])
    p.add_argument("--de", default="banco_a:ana", help="origen, banco:cuenta")
    p.add_argument("--a", default="banco_b:beto", help="destino, banco:cuenta")
    p.add_argument("--monto", type=int, default=100)
    args = p.parse_args()
    try:
        {"2pc": dos_fases, "saga": saga, "recuperar": recuperar}[args.modo](args)
    except KeyboardInterrupt:
        sys.exit(130)
