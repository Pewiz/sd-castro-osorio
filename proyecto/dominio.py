"""
Dominio del servicio de juegos (tabla de puntajes por rondas), sin nada de red.

Viene de las semanas 11 a 13 (tabla, unir, anotar). Lo nuevo del proyecto final:
  - el estado es un objeto Marcador y no variables del módulo, así juegos.py
    lo guarda en disco y lo recupera entero (exportar / importar).
  - aplicar_partida() aplica todas las jugadas de una partida o ninguna.
  - RONDAS. El juego se juega por rondas. Al cerrar una ronda, el jugador que
    más puntos sumó DURANTE esa ronda recibe un bono. El cierre lo decide un
    solo nodo, el árbitro (elección de líder, ver arbitro.py), y el bono de
    cada ronda se entrega una sola vez.

No es seguro entre hilos por sí solo. juegos.py lo usa con un candado.
"""
import time


class ErrorDominio(Exception):
    """Regla del negocio que no se cumple, por ejemplo un jugador que no existe."""


class ErrorParametros(Exception):
    """Parámetros con valor inválido."""


def normalizar(jugador):
    if not isinstance(jugador, str) or not jugador.strip() or " " in jugador.strip():
        raise ErrorParametros("jugador debe ser un texto sin espacios")
    return jugador.strip().lower()


class Marcador:
    def __init__(self, tabla=None):
        self.tabla = dict(tabla or {"david": 0, "felipe": 0})
        self.ronda = 1
        self.inicio_ronda = time.time()   # reloj del nodo juegos, el único que lo mira
        self.base = dict(self.tabla)      # puntajes al abrir la ronda
        self.historial = []               # rondas cerradas, la más nueva al final

    # ---------------------------------------------------------------- jugadores
    def unir(self, jugador):
        jugador = normalizar(jugador)
        if jugador in self.tabla:
            raise ErrorDominio(f"el jugador {jugador} ya existe")
        self.tabla[jugador] = 0
        return {"jugador": jugador, "puntos": 0}

    def faltantes(self, jugadores):
        """Los jugadores de la lista que no están en la tabla."""
        return [j for j in (normalizar(x) for x in jugadores) if j not in self.tabla]

    def aplicar_partida(self, jugadas):
        """jugadas = {jugador: puntos}. Valida todo antes de tocar la tabla (todo o nada)."""
        limpias = {}
        for jugador, puntos in jugadas.items():
            jugador = normalizar(jugador)
            if not isinstance(puntos, int) or puntos < 0:
                raise ErrorParametros(f"puntos inválidos para {jugador}")
            if jugador not in self.tabla:
                raise ErrorDominio(f"el jugador {jugador} no existe")
            limpias[jugador] = puntos
        for jugador, puntos in limpias.items():
            self.tabla[jugador] += puntos
        return {j: self.tabla[j] for j in limpias}

    # ---------------------------------------------------------------- rondas
    def segundos_ronda(self):
        return time.time() - self.inicio_ronda

    def puntos_ronda(self):
        """Lo que sumó cada jugador desde que se abrió la ronda."""
        return {j: p - self.base.get(j, 0) for j, p in self.tabla.items()
                if p - self.base.get(j, 0) > 0}

    def cerrar_ronda(self, bono, lider, epoca):
        """Cierra la ronda actual. Gana quien más sumó en ella. Empate o nadie, sin bono."""
        puntos = self.puntos_ronda()
        mejor = max(puntos.values(), default=0)
        primeros = [j for j, p in puntos.items() if p == mejor]
        ganador = primeros[0] if mejor > 0 and len(primeros) == 1 else None
        if ganador:
            self.tabla[ganador] += bono
        registro = {"ronda": self.ronda, "ganador": ganador, "puntos_ronda": puntos,
                    "bono": bono if ganador else 0, "lider": lider, "epoca": epoca,
                    "hora": time.strftime("%H:%M:%S")}
        self.historial.append(registro)
        self.ronda += 1
        self.base = dict(self.tabla)   # el bono no cuenta para la ronda siguiente
        self.inicio_ronda = time.time()
        return registro

    # ---------------------------------------------------------------- disco
    def exportar(self):
        return {"tabla": self.tabla, "ronda": self.ronda, "inicio_ronda": self.inicio_ronda,
                "base": self.base, "historial": self.historial}

    @classmethod
    def importar(cls, datos):
        m = cls(datos["tabla"])
        m.ronda = datos["ronda"]
        m.inicio_ronda = datos["inicio_ronda"]
        m.base = datos["base"]
        m.historial = datos["historial"]
        return m
