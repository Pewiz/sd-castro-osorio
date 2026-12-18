"""Relojes lógicos de Lamport, en una simulación que corre en cualquier computador.

Tres procesos (P1, P2, P3) tienen relojes que avanzan a ritmos distintos, como
los relojes de cuarzo reales, que nunca marchan iguales. Se mandan cuatro
mensajes. Es el ejemplo de la figura de Tanenbaum y Van Steen (cap. 6).

Primero se muestra lo que pasa usando cada reloj físico tal cual. Algunos
mensajes "llegan antes de haber salido", algo imposible. Después se aplican las
dos reglas de Lamport y el orden queda coherente con la causalidad.

Uso
    python3 lamport.py
"""

# Cuánto avanza el reloj de cada proceso en cada paso de tiempo real.
RITMO = {"P1": 6, "P2": 8, "P3": 10}

# (paso de envío, emisor, paso de llegada, receptor, nombre del mensaje)
MENSAJES = [
    (1, "P1", 2, "P2", "m1"),
    (3, "P2", 5, "P3", "m2"),
    (6, "P3", 7, "P2", "m3"),
    (8, "P2", 9, "P1", "m4"),
]
PASOS = 10


def simular(con_lamport):
    """Devuelve una lista de filas (mensaje, emisor, marca de envío, receptor, reloj al llegar)."""
    reloj = {p: 0 for p in RITMO}
    marca_envio = {}
    filas = []
    for paso in range(1, PASOS + 1):
        # 1. Todos los relojes avanzan a su propio ritmo (un evento local más).
        for p in reloj:
            reloj[p] += RITMO[p]
        # 2. Llegadas de este paso.
        for (pe, emisor, pl, receptor, m) in MENSAJES:
            if pl == paso:
                ts = marca_envio[m]
                if con_lamport and reloj[receptor] <= ts:
                    # Regla de Lamport al recibir. La llegada debe quedar DESPUÉS del envío,
                    # así que si mi reloj no supera la marca del mensaje, salto a marca + 1.
                    reloj[receptor] = ts + 1
                filas.append((m, emisor, ts, receptor, reloj[receptor]))
        # 3. Envíos de este paso. El mensaje lleva la marca del reloj del emisor.
        for (pe, emisor, pl, receptor, m) in MENSAJES:
            if pe == paso:
                marca_envio[m] = reloj[emisor]
    return filas


def mostrar(titulo, filas):
    print(titulo)
    print(f"  {'msj':4s} {'de':3s} {'marca al salir':>15s}   {'a':3s} {'reloj al llegar':>16s}   observación")
    for m, e, ts, r, llegada in filas:
        nota = "IMPOSIBLE, llega antes de salir" if llegada <= ts else "ok"
        print(f"  {m:4s} {e:3s} {ts:15d}   {r:3s} {llegada:16d}   {nota}")
    print()


if __name__ == "__main__":
    print("Ritmos de reloj por paso  " + ", ".join(f"{p}={v}" for p, v in RITMO.items()))
    print()
    mostrar("1) Cada proceso usa su reloj físico", simular(con_lamport=False))
    mostrar("2) Con relojes de Lamport (al recibir, el reloj nunca queda bajo la marca del mensaje + 1)", simular(con_lamport=True))
    print("Lo que Lamport garantiza. Si a ocurrió antes que b (a -> b), entonces L(a) < L(b).")
    print("Lo que NO garantiza. Si L(a) < L(b) no se puede concluir que a ocurrió antes que b.")
    print("Ejemplo en esta corrida. El envío de m1 (P1, marca 6) y el primer tic de P3 (marca 10)")
    print("no tienen ninguna relación causal, son concurrentes, aunque 6 < 10.")
    print("Para detectar concurrencia se usan relojes vectoriales (Tanenbaum y Van Steen, cap. 6).")
