"""
Cliente del servicio de juegos. Solo habla HTTP con Nginx (biblioteca estándar).

  python cliente.py tabla
  python cliente.py unir ana
  python cliente.py anotar david 5                 (síncrono, REST -> gRPC)
  python cliente.py partida david:5 felipe:3       (asíncrono, REST -> cola -> worker)
  python cliente.py estado <tarea>                 (consulta el resultado de la partida)
  python cliente.py tabla --repetir 10 --cada 1    (vigilar durante una caída)

API_URL (http://nginx) es la única dirección que conoce el cliente.
"""
import argparse
import json
import os
import time
import urllib.error
import urllib.request

API_URL = os.environ.get("API_URL", "http://nginx")


def pedir(metodo, ruta, cuerpo=None):
    datos = json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None
    req = urllib.request.Request(API_URL + ruta, data=datos, method=metodo,
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            estado, texto = r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        estado, texto = e.code, e.read().decode("utf-8")
    except (urllib.error.URLError, OSError) as e:
        estado, texto = 0, json.dumps({"error": f"SIN RESPUESTA ({getattr(e, 'reason', e)})"})
    return estado, texto.strip(), (time.perf_counter() - t0) * 1000


def armar(a):
    if a.op == "tabla":
        return "GET", "/jugadores", None
    if a.op == "unir":
        return "POST", "/jugadores", {"jugador": a.args[0]}
    if a.op == "anotar":
        return "POST", f"/jugadores/{a.args[0]}/puntos", {"puntos": int(a.args[1])}
    if a.op == "partida":
        jugadas = [{"jugador": j.split(":")[0], "puntos": int(j.split(":")[1])} for j in a.args]
        return "POST", "/partidas", {"jugadas": jugadas}
    if a.op == "estado":
        return "GET", f"/partidas/{a.args[0]}", None
    return "GET", "/salud", None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("op", choices=["tabla", "unir", "anotar", "partida", "estado", "salud"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--repetir", type=int, default=1)
    ap.add_argument("--cada", type=float, default=0, help="segundos entre repeticiones")
    a = ap.parse_args()

    metodo, ruta, cuerpo = armar(a)
    for i in range(a.repetir):
        estado, texto, ms = pedir(metodo, ruta, cuerpo)
        print(f"{time.strftime('%H:%M:%S')}  {estado}  {ms:7.1f} ms  {metodo} {ruta}  {texto}", flush=True)
        if a.cada and i < a.repetir - 1:
            time.sleep(a.cada)


if __name__ == "__main__":
    main()
