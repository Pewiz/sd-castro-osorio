"""Muestra el estado del recurso y del coordinador, y lo compara con lo esperado.

Uso (desde el contenedor cliente)
    python ver.py              foto del estado
    python ver.py --reiniciar  pone el recurso en cero antes de otra corrida
"""
import os
import sys

import Pyro5.errors

from comun import nombre, ns, proxy

WORKERS = int(os.environ.get("WORKERS", "3"))
VECES = int(os.environ.get("VECES", "20"))


def main():
    try:
        recurso = proxy("recurso")
        if "--reiniciar" in sys.argv:
            recurso.reiniciar()
            print("Recurso reiniciado a cero.")
            return
        r = recurso.estado()
    except Pyro5.errors.PyroError as e:
        print(f"No pude hablar con {nombre('recurso')} ({e})")
        return

    esperado = WORKERS * VECES
    print(f"Valor del recurso      {r['valor']}")
    print(f"Valor esperado         {esperado}  ({WORKERS} workers x {VECES} incrementos)")
    print(f"Escrituras aceptadas   {r['escrituras']}")
    print(f"Escrituras rechazadas  {r['rechazadas']}  (token de cerca {'activado' if r['cerca'] else 'desactivado'})")
    if r["valor"] == esperado:
        print("Resultado              CORRECTO, no se perdió ninguna actualización")
    elif r["valor"] < esperado:
        print(f"Resultado              faltan {esperado - r['valor']} actualizaciones (se perdieron, o la corrida no ha terminado)")
    else:
        print("Resultado              hay más de lo esperado, revise WORKERS y VECES en .env o reinicie el recurso")

    try:
        c = proxy("coordinador").estado()
        print()
        print(f"Coordinador            dueño={c['dueno']}  último token={c['token']}  fila={c['fila']}")
        print(f"                       permisos concedidos={c['concedidos']}  arriendos vencidos={c['vencidos']}  arriendo={c['arriendo']:g} s")
    except Pyro5.errors.PyroError:
        print("\nCoordinador            no responde (o no se levantó en esta corrida)")

    print("\nObjetos registrados en el servidor de nombres")
    for n, uri in sorted(ns().list(prefix=nombre("")).items()):
        print(f"  {n:32s} {uri}")


if __name__ == "__main__":
    main()
