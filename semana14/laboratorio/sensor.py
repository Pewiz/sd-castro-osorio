"""sensor.py, simula un sensor que transmite un flujo continuo de lecturas.

Publica HZ lecturas por segundo durante DURACION segundos en el topic
exchange de telemetria. Cada lectura lleva su numero de secuencia y la hora
de envio, para que el monitor pueda medir latencia, jitter y perdidas.

El ritmo se calcula contra el reloj (t0 + i/HZ) y no con sleep fijos, asi
el emisor no se atrasa poco a poco. Si el sensor sale con ritmo parejo, toda
variacion que vea el monitor la agrego el camino (broker, red o receptor).

Uso
    docker compose run --rm sensor
    docker compose run --rm -e HZ=50 -e DURACION=20 sensor

Variables de entorno
    HZ            lecturas por segundo (por defecto 20)
    DURACION      segundos de transmision (por defecto 30)
    CLAVE         clave de ruteo (por defecto pmontt.jaula1.oxigeno)
    EXCHANGE      exchange del flujo (por defecto telemetria)
    PERSISTENTE   0 por defecto. Una lectura vieja no le sirve a nadie, por eso
                  el flujo viaja como mensajes transientes
"""
import math
import os
import random
import time

from cola import conectar, env_bool, log
from topico import declarar_exchange, publicar_topico

HZ = float(os.environ.get("HZ", "20"))
DURACION = float(os.environ.get("DURACION", "30"))
CLAVE = os.environ.get("CLAVE", "pmontt.jaula1.oxigeno")
EXCHANGE = os.environ.get("EXCHANGE", "telemetria")
PERSISTENTE = env_bool("PERSISTENTE", "0")


def lectura(i):
    """Oxigeno disuelto simulado en mg/L, una onda lenta mas ruido."""
    return round(8.0 + 1.2 * math.sin(i / (HZ * 10)) + random.uniform(-0.1, 0.1), 2)


def main():
    conexion = conectar()
    canal = conexion.channel()
    declarar_exchange(canal, EXCHANGE)

    total = int(HZ * DURACION)
    corrida = str(int(time.time()))
    log(f"transmitiendo {total} lecturas a {HZ:g} Hz ({1000 / HZ:.0f} ms entre lecturas) con clave {CLAVE}")
    t0 = time.time()
    for i in range(total):
        objetivo = t0 + i / HZ
        espera = objetivo - time.time()
        if espera > 0:
            conexion.sleep(espera)  # duerme atendiendo los latidos (heartbeat) de la conexion
        publicar_topico(canal, EXCHANGE, CLAVE,
                        {"corrida": corrida, "seq": i, "t": time.time(), "valor": lectura(i)},
                        persistente=PERSISTENTE)
        if i and i % int(HZ * 5) == 0:
            log(f"enviadas {i} de {total}")
    conexion.close()
    log(f"listo, {total} lecturas en {time.time() - t0:.1f} s")


if __name__ == "__main__":
    main()
