"""Cliente que le manda un pedido por segundo al líder, sin saber quién es.

Usa el nombre lógico sd.<EQUIPO>.lider. Cuando el líder cae, verán unos
segundos de error (el tiempo de detectar la caída más el de la elección) y
después las respuestas vuelven, ahora desde otro nodo.

Uso (desde el contenedor cliente)
    python cliente_lider.py          pedidos hasta que lo detengan con Ctrl+C
    python cliente_lider.py 30       solo 30 pedidos
"""
import sys
import time

import Pyro5.errors

from comun import proxy

TOTAL = int(sys.argv[1]) if len(sys.argv) > 1 else 0


def main():
    n = 0
    sin_lider_desde = None
    while TOTAL == 0 or n < TOTAL:
        n += 1
        hora = time.strftime("%H:%M:%S")
        try:
            with proxy("lider", timeout=1.0) as lider:
                respuesta = lider.atender(n)
            if sin_lider_desde is not None:
                print(f"{hora}  ... {time.monotonic() - sin_lider_desde:.1f} s sin líder")
                sin_lider_desde = None
            print(f"{hora}  {respuesta}", flush=True)
        except (Pyro5.errors.CommunicationError, Pyro5.errors.NamingError, RuntimeError) as e:
            if sin_lider_desde is None:
                sin_lider_desde = time.monotonic()
            print(f"{hora}  SIN LÍDER ({type(e).__name__}: {e})", flush=True)
        time.sleep(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
