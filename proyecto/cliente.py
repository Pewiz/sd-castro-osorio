"""
Cliente del juego (nodo cliente). Solo conoce NOMBRES lógicos, nunca direcciones.

Uso (atajo: function c { docker compose exec cliente python cliente.py @args })
  c nombres                         lo que hay en el servidor de nombres
  c unir ana                        Lobby -> Juegos (objeto a objeto entre nodos)
  c partida david:3 felipe:5        ciclo de vida completo de una Partida por referencia
  c partida ana:4 --esperar 20      deja la partida abierta 20 s (para provocar fallas)
  c rafaga 10                       10 partidas seguidas, para ver el reparto entre workers
  c tabla                           consulta directa a Juegos
  c rondas                          últimas rondas cerradas y quién las cerró
  c ver [--cada 2]                  monitor: tabla, ronda, árbitro y partidas vivas
  c cerca                           hace de árbitro viejo: Juegos rechaza su token de cerca

Para que se vean las fallas sin trazas largas, cada error se muestra en una línea.
"""
import argparse
import random
import sys
import time

import Pyro5.api
import Pyro5.errors
from Pyro5.errors import CommunicationError, NamingError

from comun import NoDisponible, Remoto, nombre, ns, proxy

LENTO = 20   # el lobby puede reintentar unos 7 s antes de rendirse


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def lobby():
    return proxy("lobby", LENTO)


def juegos():
    return proxy("juegos", 5)


# ------------------------------------------------------------------ comandos
def cmd_nombres(_):
    with ns() as n:
        for nom, uri in sorted(n.list(prefix=nombre("")).items()):
            log(f"{nom:32s} {uri}")


def cmd_unir(a):
    with lobby() as l:
        log(f"unir -> {l.unir(a.jugador)}")


def _jugadas(textos):
    jugadas = {}
    for t in textos:
        jugador, _, puntos = t.partition(":")
        jugadas[jugador.lower()] = int(puntos or 1)
    return jugadas


def cmd_partida(a):
    jugadas = _jugadas(a.jugadas)
    with lobby() as l:
        partida = l.abrir_partida(list(jugadas))                       # 1. nace en el lobby
    partida._pyroTimeout = LENTO
    log(f"recibí un {type(partida).__name__} (referencia, no copia) -> {partida._pyroUri}")
    for jugador, puntos in jugadas.items():                             # 3. se usa
        log(f"anotar {jugador} {puntos} -> {partida.anotar(jugador, puntos)}")
    log(f"estado en el lobby {partida.ver()}")
    if a.esperar:
        log(f"espero {a.esperar} s antes de finalizar (momento para provocar una falla)")
        time.sleep(a.esperar)
    try:
        log(f"finalizar -> {partida.finalizar()}")                     # 4. muere
    except CommunicationError as e:
        log(f"el lobby no responde ({type(e).__name__}). La partida vivía en su memoria: "
            "se perdió y no se sumó nada a la tabla")
        sys.exit(3)
    except NoDisponible as e:
        log(f"no se pudo finalizar: {e}")
        log("la partida SIGUE VIVA en el lobby, reintento cada 3 s durante 60 s")
        limite = time.time() + 60
        while True:
            time.sleep(3)
            try:
                log(f"finalizar -> {partida.finalizar()}")
                break
            except NoDisponible:
                if time.time() > limite:
                    raise
    log("vuelvo a llamar a la partida ya finalizada ...")
    try:
        partida.ver()
    except Pyro5.errors.PyroError as e:
        log(f"  {type(e).__name__}: {e}  <- la Partida murió, la referencia quedó colgando")


def cmd_rafaga(a):
    with juegos() as j:
        jugadores = sorted(j.tabla())
    with lobby() as l:
        for i in range(a.n):
            elegidos = random.sample(jugadores, k=min(len(jugadores), random.randint(1, 2)))
            partida = l.abrir_partida(elegidos)
            partida._pyroTimeout = LENTO
            for jugador in elegidos:
                partida.anotar(jugador, random.randint(1, 5))
            r = partida.finalizar()
            log(f"{i + 1:2d}/{a.n} partida {r['partida']} en cola {r['jugadas']}")
    log("miren el reparto con: docker compose logs -f worker1 worker2")


def cmd_tabla(_):
    with juegos() as j:
        for jugador, puntos in sorted(j.tabla().items(), key=lambda x: -x[1]):
            log(f"{jugador:10s} {puntos:5d}")


def cmd_rondas(a):
    with juegos() as j:
        for r in j.historial(a.n):
            quien = f"ganó {r['ganador']} +{r['bono']}" if r["ganador"] else "sin ganador"
            log(f"ronda {r['ronda']:3d} cerrada {r['hora']} por {r['lider']} (época {r['epoca']}): "
                f"{quien}  {r['puntos_ronda']}")


def cmd_cerca(_):
    """Hace de árbitro viejo: intenta cerrar la ronda con la época ANTERIOR a la vigente.
    Muestra que Juegos (el recurso) rechaza el token de cerca viejo."""
    with juegos() as j:
        r = j.ronda()
        vieja = r["epoca"] - 1
        log(f"época vigente {r['epoca']} ({r['lider']}). Intento cerrar la ronda {r['ronda']} con la época {vieja}")
        log(f"respuesta de Juegos {j.cerrar_ronda(r['ronda'], vieja, 'arbitro-viejo')}")


def cmd_ver(a):
    """Monitor. Usa Remoto, que recuerda las URIs: sigue mirando aunque nombres se caiga."""
    remotos = {"juegos": Remoto("juegos", 2), "arbitro": Remoto("arbitro", 2), "lobby": Remoto("lobby", 2)}
    while True:
        lineas = []
        try:
            t = remotos["juegos"].llamar("tabla")
            r = remotos["juegos"].llamar("ronda")
            lineas.append("tabla  " + "  ".join(f"{j} {p}" for j, p in sorted(t.items(), key=lambda x: -x[1])))
            lineas.append(f"ronda  {r['ronda']} lleva {r['segundos']:.0f} s, puntos de la ronda {r['puntos']}, "
                          f"época vigente {r['epoca']} ({r['lider']})")
        except (CommunicationError, NamingError) as e:
            lineas.append(f"juegos NO RESPONDE ({type(e).__name__})")
        try:
            remotos["arbitro"].uri(refrescar=True)    # el árbitro cambia de nodo: preguntar siempre
        except (CommunicationError, NamingError):
            pass
        try:
            e = remotos["arbitro"].llamar("estado")
            lineas.append(f"árbitro {e['nodo']}, época {e['epoca']}, cerró {e['rondas_cerradas_por_mi']} rondas")
        except (CommunicationError, NamingError) as e:
            lineas.append(f"árbitro NO RESPONDE ({type(e).__name__})")
        try:
            v = remotos["lobby"].llamar("partidas_vivas")
            lineas.append(f"lobby  {len(v)} partidas vivas {[p['id'] for p in v]}")
        except (CommunicationError, NamingError) as e:
            lineas.append(f"lobby NO RESPONDE ({type(e).__name__})")
        print(time.strftime("%H:%M:%S"), "-" * 60, flush=True)
        for linea in lineas:
            print("   ", linea, flush=True)
        time.sleep(a.cada)


def main():
    p = argparse.ArgumentParser(description="Cliente del proyecto integrador")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("nombres").set_defaults(f=cmd_nombres)
    s = sub.add_parser("unir")
    s.add_argument("jugador")
    s.set_defaults(f=cmd_unir)
    s = sub.add_parser("partida")
    s.add_argument("jugadas", nargs="+", help="jugador:puntos, por ejemplo david:3 felipe:5")
    s.add_argument("--esperar", type=int, default=0)
    s.set_defaults(f=cmd_partida)
    s = sub.add_parser("rafaga")
    s.add_argument("n", type=int, nargs="?", default=10)
    s.set_defaults(f=cmd_rafaga)
    sub.add_parser("tabla").set_defaults(f=cmd_tabla)
    sub.add_parser("cerca").set_defaults(f=cmd_cerca)
    s = sub.add_parser("rondas")
    s.add_argument("--n", type=int, default=5)
    s.set_defaults(f=cmd_rondas)
    s = sub.add_parser("ver")
    s.add_argument("--cada", type=float, default=2)
    s.set_defaults(f=cmd_ver)
    a = p.parse_args()
    try:
        a.f(a)
    except KeyboardInterrupt:
        pass
    except NamingError as e:
        log(f"ERROR de nombres, no encuentro el objeto: {e}")
        sys.exit(2)
    except CommunicationError as e:
        log(f"ERROR de comunicación {type(e).__name__}: {e}")
        sys.exit(3)
    except NoDisponible as e:
        log(f"ERROR, servicio no disponible: {e}")
        sys.exit(4)
    except Exception as e:   # errores del dominio que vienen desde el otro nodo
        log(f"ERROR {type(e).__name__}: {e}")
        sys.exit(5)


if __name__ == "__main__":
    main()
