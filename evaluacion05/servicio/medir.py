"""
Medición propia de la Evaluación 5. Corre en el contenedor cliente, todo pasa por Nginx.

Mide, con N peticiones cada una
  sync_tabla    GET  /jugadores               REST -> gRPC (lectura)
  sync_anotar   POST /jugadores/david/puntos  REST -> gRPC (escritura)
  async_aceptar POST /partidas                REST -> cola, cuánto tarda el 202
  async_total   desde el POST /partidas hasta que GET /partidas/{tarea} dice 'aplicada'

Pregunta que responde: ¿el deadline de 2 s es razonable? y ¿qué gana el cliente con la cola?

  docker compose exec cliente python medir.py --n 100
  docker compose cp cliente:/app/mediciones.csv mediciones/mediciones.csv
"""
import argparse
import csv
import json
import os
import statistics
import time

from cliente import pedir


def resumen(nombre, ms, n):
    ms = sorted(ms)
    p95 = ms[max(0, int(len(ms) * 0.95) - 1)]
    return {"medicion": nombre, "n": n, "ok": len(ms), "p50_ms": round(statistics.median(ms), 1),
            "p95_ms": round(p95, 1), "max_ms": round(ms[-1], 1)}


def medir(nombre, metodo, ruta, cuerpo, n, codigo_ok):
    ms = []
    for _ in range(n):
        estado, _, t = pedir(metodo, ruta, cuerpo)
        if estado == codigo_ok:
            ms.append(t)
    return resumen(nombre, ms, n)


def medir_async(n):
    total = []
    for _ in range(n):
        t0 = time.perf_counter()
        estado, texto, _ = pedir("POST", "/partidas", {"jugadas": [{"jugador": "felipe", "puntos": 1}]})
        if estado != 202:
            continue
        tarea = json.loads(texto)["tarea"]
        while True:                      # el cliente consulta cada 100 ms
            _, texto, _ = pedir("GET", f"/partidas/{tarea}")
            if json.loads(texto).get("estado") != "pendiente":
                break
            time.sleep(0.1)
        total.append((time.perf_counter() - t0) * 1000)
    return resumen("async_total", total, n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--n-async", type=int, default=10, help="partidas para async_total (cada una tarda PROCESO s)")
    a = ap.parse_args()

    for _ in range(10):                  # calentamiento
        pedir("GET", "/jugadores")
    # async_total va PRIMERO, con la cola vacía. Si se mide después de encolar
    # N partidas, la nueva espera detrás de todas (lo vimos: 151 s con 100 en cola).
    filas = [
        medir_async(a.n_async),
        medir("sync_tabla", "GET", "/jugadores", None, a.n, 200),
        medir("sync_anotar", "POST", "/jugadores/david/puntos", {"puntos": 1}, a.n, 201),
        medir("async_aceptar", "POST", "/partidas",
              {"jugadas": [{"jugador": "felipe", "puntos": 1}]}, a.n, 202),
    ]
    print("| Medición | n | ok | p50 ms | p95 ms | máx ms |")
    print("|---|---|---|---|---|---|")
    for f in filas:
        print(f"| {f['medicion']} | {f['n']} | {f['ok']} | {f['p50_ms']} | {f['p95_ms']} | {f['max_ms']} |")
    nuevo = not os.path.exists("mediciones.csv")
    with open("mediciones.csv", "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["fecha", *filas[0].keys()])
        if nuevo:
            w.writeheader()
        for fila in filas:
            w.writerow({"fecha": time.strftime("%d-%m-%Y %H:%M"), **fila})


if __name__ == "__main__":
    main()
