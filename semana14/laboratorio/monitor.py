"""monitor.py, recibe el flujo del sensor y mide su calidad de servicio (QoS).

Por cada lectura calcula
    latencia   hora de llegada menos hora de envio (los contenedores comparten
               el reloj del mismo computador, por eso la resta tiene sentido.
               Entre computadores distintos habria que sincronizar relojes,
               tema de la semana 16)
    jitter     variacion de la latencia, con el estimador del RFC 3550 (RTP)
                   D = (llegada_i - llegada_j) - (envio_i - envio_j)
                   J = J + (|D| - J) / 16
    perdidas   numeros de secuencia que nunca llegaron
    desorden   lecturas que llegan despues de una mas nueva

Cada segundo imprime una linea. Cuando el flujo se detiene por 3 segundos,
imprime el resumen de la corrida y agrega una fila a mediciones/flujo.csv.

Uso
    docker compose up -d monitor
    docker compose logs -f monitor

Variables de entorno
    ESCENARIO     etiqueta de la corrida para el CSV (por defecto base)
    FRESCURA_MS   0 = sin limite. Si es mayor que 0, la cola del monitor
                  descarta lecturas que esperaron mas de esos ms (x-message-ttl)
    CLAVES        claves de enlace (por defecto #)
    EXCHANGE      exchange del flujo (por defecto telemetria)
"""
import csv
import os
import signal
import statistics
import sys
import time

from cola import conectar, leer, log
from topico import declarar_exchange, separar_claves, suscribir

ESCENARIO = os.environ.get("ESCENARIO", "base")
FRESCURA_MS = int(os.environ.get("FRESCURA_MS", "0"))
CLAVES = separar_claves(os.environ.get("CLAVES", "#"))
EXCHANGE = os.environ.get("EXCHANGE", "telemetria")
INACTIVIDAD_FIN = 3.0
ARCHIVO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mediciones", "flujo.csv")


class Corrida:
    def __init__(self):
        self.latencias = []
        self.vistos = set()
        self.max_seq = -1
        self.desorden = 0
        self.jitter = 0.0
        self.jitter_max = 0.0
        self.anterior = None  # (llegada, envio) de la lectura anterior
        self.ultima_llegada = None
        self.ventana = []

    def registrar(self, seq, envio, llegada):
        lat = (llegada - envio) * 1000.0
        self.latencias.append(lat)
        self.ventana.append(lat)
        if seq in self.vistos:
            return
        self.vistos.add(seq)
        if seq < self.max_seq:
            self.desorden += 1
        self.max_seq = max(self.max_seq, seq)
        if self.anterior is not None:
            d = (llegada - self.anterior[0]) - (envio - self.anterior[1])
            self.jitter += (abs(d) * 1000.0 - self.jitter) / 16.0
            self.jitter_max = max(self.jitter_max, self.jitter)
        self.anterior = (llegada, envio)
        self.ultima_llegada = llegada

    def perdidas(self):
        return (self.max_seq + 1) - len(self.vistos)

    def p95(self):
        if len(self.latencias) < 2:
            return self.latencias[0] if self.latencias else 0.0
        return statistics.quantiles(self.latencias, n=20)[18]


def guardar(c):
    os.makedirs(os.path.dirname(ARCHIVO), exist_ok=True)
    nuevo = not os.path.exists(ARCHIVO)
    with open(ARCHIVO, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if nuevo:
            w.writerow(["fecha", "escenario", "frescura_ms", "recibidas", "perdidas", "desorden",
                        "lat_media_ms", "lat_p95_ms", "lat_max_ms", "jitter_final_ms", "jitter_max_ms"])
        w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), ESCENARIO, FRESCURA_MS, len(c.vistos), c.perdidas(),
                    c.desorden, f"{statistics.mean(c.latencias):.1f}", f"{c.p95():.1f}",
                    f"{max(c.latencias):.1f}", f"{c.jitter:.1f}", f"{c.jitter_max:.1f}"])


def main():
    conexion = conectar()
    canal = conexion.channel()
    declarar_exchange(canal, EXCHANGE)
    canal.basic_qos(prefetch_count=1)  # una lectura a la vez, el resto espera en la cola del broker
    cola = suscribir(canal, EXCHANGE, CLAVES, cola="", frescura_ms=FRESCURA_MS)
    limite = f"descarta lecturas con mas de {FRESCURA_MS} ms de espera" if FRESCURA_MS > 0 else "sin limite de frescura"
    log(f"monitor listo, escenario '{ESCENARIO}', claves {CLAVES}, {limite}")

    c = Corrida()
    ultimo_informe = time.time()
    vueltas_sin_datos = 0  # cada vuelta vacia son 0,5 s en que el monitor estuvo despierto y no llego nada
    for metodo, _, cuerpo in canal.consume(cola, inactivity_timeout=0.5):
        ahora = time.time()
        if metodo is not None:
            vueltas_sin_datos = 0
            m = leer(cuerpo)
            c.registrar(m["seq"], m["t"], ahora)
            canal.basic_ack(metodo.delivery_tag)
        else:
            vueltas_sin_datos += 1

        if c.ventana and ahora - ultimo_informe >= 1.0:
            log(f"llegaron {len(c.ventana):>3} | latencia media {statistics.mean(c.ventana):7.1f} ms"
                f" max {max(c.ventana):7.1f} ms | jitter {c.jitter:6.1f} ms | perdidas {c.perdidas():>3}")
            c.ventana = []
            ultimo_informe = ahora

        if c.ultima_llegada and vueltas_sin_datos * 0.5 >= INACTIVIDAD_FIN:
            log("-" * 70)
            log(f"FIN de corrida '{ESCENARIO}'  recibidas {len(c.vistos)}  perdidas {c.perdidas()}  desorden {c.desorden}")
            log(f"latencia media {statistics.mean(c.latencias):.1f} ms  p95 {c.p95():.1f} ms  max {max(c.latencias):.1f} ms")
            log(f"jitter final {c.jitter:.1f} ms  jitter maximo {c.jitter_max:.1f} ms")
            guardar(c)
            log("fila agregada a mediciones/flujo.csv, esperando la siguiente corrida")
            log("-" * 70)
            c = Corrida()


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # docker compose stop termina rapido
    try:
        main()
    except KeyboardInterrupt:
        pass
