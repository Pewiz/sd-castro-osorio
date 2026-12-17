"""ver.py, muestra cada segundo el estado de los dos bancos (demo del jueves, semana 15).

Imprime los saldos, la suma total, las cuentas bloqueadas y las transacciones en duda.
La suma total es la pista clave. Si la plata no se crea ni se destruye, deberia ser
siempre la misma. Cuando no lo es, alguien esta viendo un estado intermedio.

Variables de entorno
    BANCOS        lista separada por comas (por defecto banco_a,banco_b)
    PUERTO_BANCO  puerto de los bancos (por defecto 7000)
    MAPA          solo para pruebas sin Docker, "banco_a=127.0.0.1:7001,..."
    VECES         cuantas lecturas hacer, 0 = sin limite (por defecto 0)
"""
import json
import os
import time
import urllib.request

BANCOS = os.environ.get("BANCOS", "banco_a,banco_b").split(",")
PUERTO_BANCO = os.environ.get("PUERTO_BANCO", "7000")
MAPA = dict(p.split("=") for p in os.environ.get("MAPA", "").split(",") if "=" in p)
VECES = int(os.environ.get("VECES", "0"))


def estado(banco):
    destino = MAPA.get(banco, f"{banco}:{PUERTO_BANCO}")
    try:
        with urllib.request.urlopen(f"http://{destino}/estado", timeout=1) as r:
            return json.loads(r.read())
    except Exception:
        return None


def main():
    total_inicial = None
    n = 0
    while VECES == 0 or n < VECES:
        n += 1
        partes, total, bloqueos, caidos = [], 0, [], []
        for b in BANCOS:
            e = estado(b)
            if e is None:
                caidos.append(b)
                continue
            for cuenta, saldo in e["saldos"].items():
                partes.append(f"{cuenta} {saldo:>5}")
                total += saldo
            bloqueos += [f"{c} (tx {tx})" for c, tx in e["bloqueos"].items()]
        if total_inicial is None and not caidos:
            total_inicial = total
        linea = f"[{time.strftime('%H:%M:%S')}] " + " | ".join(partes) + f" | total {total:>5}"
        if total_inicial is not None and not caidos and total != total_inicial:
            linea += f"  <-- faltan {total_inicial - total}, plata en el aire"
        if bloqueos:
            linea += "  | BLOQUEADAS " + ", ".join(bloqueos)
        if caidos:
            linea += "  | SIN RESPUESTA " + ", ".join(caidos)
        print(linea, flush=True)
        time.sleep(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
