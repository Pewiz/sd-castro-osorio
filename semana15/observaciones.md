# Semana 15, observaciones de transacciones distribuidas

Integrantes Felipe Castro, David Osorio

## Entorno

| Dato | Valor |
|---|---|
| Sistema operativo | Windows 11 Pro |
| Docker | Docker Engine 28.1.1 |
| Imagen | `python:3.12-slim` |

```
$ docker compose up -d banco_a banco_b
$ docker compose ps
sd_banco_a   python:3.12-slim   "python banco.py"   banco_a   Up 10 seconds
sd_banco_b   python:3.12-slim   "python banco.py"   banco_b   Up 10 seconds
$ docker compose run --rm ver
[20:01:42] ana  1000 | beto   500 | total  1500
```

Usamos la demo de la clase sin cambios. `ver` quedó abierto en otra terminal durante todos los pasos.

Antes de cada paso anotamos qué esperábamos ver.

| Paso | Predicción | Visto |
|---|---|---|
| 1 | ana 900, beto 600, total 1500 | igual |
| 2 | banco_a vota no, nada cambia | igual |
| 3 | ana y beto quedan bloqueadas | igual |
| 4 | los dos bancos votan no | igual |
| 5 | se liberan los bloqueos, saldos sin cambios | igual |
| 6 | total 1400 durante la pausa, después 1500 | igual |
| 7 | total 1400 y vuelve a 1500 con la compensación | igual |

Acertamos las 7 predicciones.

## Paso 1. Commit en dos fases, caso feliz

```
$ docker compose run --rm coordinador 2pc --monto 100
[20:01:45] [coordinador] tx 98f533  mover 100 desde banco_a:ana hacia banco_b:beto con commit en dos fases
[20:01:45] [coordinador] FASE 1, preparar y votar
[20:01:46] [coordinador]    banco_a vota SI
[20:01:46] [coordinador]    banco_b vota SI
[20:01:46] [coordinador] FASE 2, la decision es COMMIT y ya quedo escrita en la bitacora
[20:01:46] [coordinador]    COMMIT enviado a banco_a
[20:01:46] [coordinador]    COMMIT enviado a banco_b
[20:01:46] [coordinador] tx 98f533 terminada, la plata se movio en los dos bancos
== ver
[20:01:45] ana  1000 | beto   500 | total  1500
[20:01:46] ana   900 | beto   600 | total  1500
```

El total no se movió de 1500.

## Paso 2. Un participante vota que no

```
$ docker compose run --rm coordinador 2pc --monto 5000
[20:01:50] [coordinador] FASE 1, preparar y votar
[20:01:50] [coordinador]    banco_a vota NO  (saldo insuficiente en ana (tiene 900))
[20:01:50] [coordinador]    banco_b vota SI
[20:01:50] [coordinador] FASE 2, la decision es ABORT y ya quedo escrita en la bitacora
[20:01:50] [coordinador] tx 2da670 terminada, no cambio nada en ningun banco
```

Con un solo no se aborta en los dos bancos, aunque banco_b había votado que sí.

## Paso 3. Muere el coordinador

```
$ docker compose run --rm --name sd_coordinador -e PAUSA=30 coordinador 2pc --monto 100
[20:01:54] [coordinador]    banco_a vota SI
[20:01:54] [coordinador]    banco_b vota SI
[20:01:54] [coordinador] Tengo los votos y todavia no decido. Espero 30 s. ESTE es el momento de matar al coordinador
$ docker kill sd_coordinador
== ver
[20:01:55] ana   900 | beto   600 | total  1500  | BLOQUEADAS ana (tx e93210), beto (tx e93210)
== bancos
[20:01:54] [banco_a] tx e93210 PREPARE ana -100 -> voto SI, cuenta bloqueada, quedo EN DUDA
[20:01:54] [banco_b] tx e93210 PREPARE beto +100 -> voto SI, cuenta bloqueada, quedo EN DUDA
```

Los dos bancos quedaron en duda. Ya votaron que sí, así que no pueden decidir solos y esperan con la cuenta bloqueada.

## Paso 4. Otra transferencia con las cuentas bloqueadas

```
$ docker compose run --rm coordinador 2pc --monto 50
[20:02:06] [coordinador]    banco_a vota NO  (la cuenta ana esta bloqueada por la transaccion e93210)
[20:02:06] [coordinador]    banco_b vota NO  (la cuenta beto esta bloqueada por la transaccion e93210)
[20:02:06] [coordinador] FASE 2, la decision es ABORT y ya quedo escrita en la bitacora
```

No se puede mover plata mientras el coordinador no vuelva. Él no guarda plata, pero dejó detenidos a los dos bancos.

## Paso 5. El coordinador vuelve

```
$ docker compose run --rm coordinador recuperar
[20:02:10] [coordinador] tx e93210 quedo a medias (no alcance a decidir, lo seguro es abortar). Envio ABORT a los participantes
[20:02:10] [coordinador]    ABORT enviado a banco_a
[20:02:10] [coordinador]    ABORT enviado a banco_b
[20:02:10] [coordinador] 1 de 1 transaccion(es) resuelta(s)
== ver
[20:02:11] ana   900 | beto   600 | total  1500
```

Las cuentas estuvieron bloqueadas 16 segundos. En la bitácora la transacción tenía los votos pero no la decisión, por eso abortó.

```
{"tx": "e93210", "tipo": "2pc", "evento": "INICIO", "pasos": [["banco_a", "ana", -100], ["banco_b", "beto", 100]]}
{"tx": "e93210", "evento": "VOTOS", "votos": ["si", "si"]}
```

## Paso 6. Saga, caso feliz

```
$ docker compose run --rm -e PAUSA=6 coordinador saga --monto 100
[20:02:16] [coordinador] saga 0d702a  mover 100 desde banco_a:ana hacia banco_b:beto con dos transacciones locales
[20:02:16] [coordinador] PASO 1 listo, banco_a ya desconto 100 de ana y lo confirmo. No hay bloqueos
[20:02:22] [coordinador] PASO 2 listo, banco_b abono 100 en beto
[20:02:22] [coordinador] saga 0d702a terminada, la plata llego
== ver
[20:02:15] ana   900 | beto   600 | total  1500
[20:02:16] ana   800 | beto   600 | total  1400  <-- faltan 100, plata en el aire
[20:02:21] ana   800 | beto   600 | total  1400  <-- faltan 100, plata en el aire
[20:02:22] ana   800 | beto   700 | total  1500
```

Durante 6 segundos faltaron 100. No hubo bloqueos, pero se vio la plata a medio mover.

## Paso 7. Saga con falla, el destino no existe

```
$ docker compose run --rm -e PAUSA=4 coordinador saga --monto 100 --a banco_b:nadie
[20:02:28] [coordinador] PASO 1 listo, banco_a ya desconto 100 de ana y lo confirmo. No hay bloqueos
[20:02:32] [coordinador] PASO 2 fallo en banco_b (la cuenta nadie no existe)
[20:02:32] [coordinador] COMPENSACION, le pido a banco_a que devuelva 100 a ana
[20:02:32] [coordinador] saga 9176e0 terminada con compensacion, los saldos quedaron como al principio
== ver
[20:02:28] ana   700 | beto   700 | total  1400  <-- faltan 100, plata en el aire
[20:02:32] ana   800 | beto   700 | total  1500
== bancos
[20:02:28] [banco_a] op 9176e0-1 APLICAR ana -100 -> hecho, ana queda en 700
[20:02:32] [banco_b] op 9176e0-2 APLICAR nadie +100 -> RECHAZADA, la cuenta nadie no existe
[20:02:32] [banco_a] op 9176e0-1 COMPENSAR -> deshecho, ana vuelve a 800
```

El paso 1 ya estaba hecho, así que banco_a tuvo que devolver los 100. El total volvió a 1500.

| | 2PC | Saga |
|---|---|---|
| Total mientras se mueve la plata | 1500 | 1400 |
| Cuentas bloqueadas | sí | no |

## Preguntas de la clase

1. ¿Por qué el todo o nada es difícil entre nodos?

> Porque un banco puede aplicar su parte y el otro estar caído. Además, si no llega la
> respuesta no se sabe si el otro hizo su parte, y nadie ve los dos bancos al mismo tiempo.

2. ¿Puede un participante en duda abortar por su cuenta si el coordinador demora?

> No puede, porque ya votó que sí. El otro banco pudo haber recibido el commit, y si este
> aborta por su cuenta los dos quedan distintos. Por eso en el paso 3 los bancos esperaron
> bloqueados.

3. Si el coordinador escribió commit y murió, ¿qué tiene que hacer al volver?

> Tiene que reenviar el commit, porque algún banco pudo haberlo aplicado antes de la caída.
> En el paso 5 abortó porque todavía no había escrito ninguna decisión.

4. Mientras dura un 2PC, ¿se alcanza a ver la plata a medio mover?

> No se ve, porque las cuentas están bloqueadas hasta que llega la decisión. En los pasos 1
> al 5 el total siempre fue 1500. Con saga sí se vio, el total bajó a 1400.

5. ¿Detenerse para no equivocarse, o avanzar y reparar? ¿Qué elegimos para nuestro dominio?

> Avanzar y reparar. Si un puntaje se ve atrasado unos segundos no pasa nada, pero si la tabla
> se detiene porque cayó un nodo, nadie puede jugar. Para un banco elegiríamos 2PC.

6. ¿Qué hace el comercio si su servidor cae entre el paso 2 y el 3 de Webpay?

> El cliente ya pagó y el comercio no confirmó. Al volver tiene que revisar el token que
> guardó antes de mandar al cliente a pagar. Si puede entregar el producto, confirma. Si no,
> pide el reembolso.

7. ¿Qué operación de nuestro servicio escribe en dos lugares?

> El worker de la Evaluación 5, cuando cierra una partida. Primero suma los puntos en el
> servidor por gRPC y después hace el ack en RabbitMQ .
>
> Si cae entre los dos, los puntos ya se sumaron pero RabbitMQ entrega la partida de nuevo a
> otro worker. Si hiciéramos el ack primero, la partida se perdería.
>
> No se suma dos veces porque cada partida lleva un id (`tarea`) y el servidor no repite una
> tarea que ya aplicó. Lo probamos en el caso 2 de `evaluacion05/casos_falla.md`.
