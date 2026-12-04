# Casos de falla: cómo provocarlas, qué pasa y cómo se arreglan

Todas se probaron el 04-12-2026 en `evaluacion05/servicio`. Las salidas son reales (hora del
contenedor en UTC). Atajo usado: `function juego { docker compose exec cliente python cliente.py @args }`.

Para cada caso: **Provocar → Predicción → Qué se ve → Por qué → Cómo se recupera o se arregla.**

---

## Caso 1 · Cae el servidor gRPC (nuestra caída)

**Provocar**

```powershell
docker compose stop servidor        # o kill
juego anotar david 1
juego partida felipe:4
docker compose start servidor
```

**Predicción.** Síncrono: 503 rápido. Asíncrono: 202. Workers: nack y reintento. Al volver: tabla
intacta y la partida aplicada una vez.

**Qué se ve**

```text
503  20.3 ms  POST /jugadores/david/puntos  {"detail":{"error":"UNAVAILABLE",...,"replica":"api1"}}
202  50.7 ms  POST /partidas  {"tarea":"0e116c5f","estado":"en_cola",...}
[worker1] servidor no disponible (UNAVAILABLE), tarea=0e116c5f vuelve a la cola en 2 s
[worker2] recibida tarea=0e116c5f con 1 jugadas (REENTREGADO), proceso 3 s ...
[servidor] estado recuperado de disco: tabla {'david': 8, 'felipe': 0, 'ana': 7}, 3 ids y 2 partidas ya aplicadas
[servidor] AplicarPartida tarea=0e116c5f -> {'estado': 'aplicada', 'jugadores': {'felipe': 4}, ...}
200  GET /jugadores  {"jugadores":{"ana":7,"david":8,"felipe":4}}
```

**Por qué.** gRPC devuelve `UNAVAILABLE` cuando no puede conectar y la API lo traduce a 503. Si
el servidor estuviera lento en vez de caído, el deadline corta a los 2 s (caso 6). La cola no
depende del servidor, por eso el 202 sigue. El worker hace `basic_nack(requeue=True)`: el mensaje
vuelve a la cola y lo intenta de nuevo cualquiera de los dos workers.

**Cómo se recupera.** Solo, al hacer `start`. El servidor lee `/datos/estado.json` (volumen
`datos`), que tiene tabla, ids aplicados y partidas en una sola escritura.

**Qué pasaba antes (Ev4) y cómo se arregló.** La tabla vivía solo en memoria y volvía a
`{david:0, felipe:0}`. Se arregló con `guardar()` (escribe un temporal y lo renombra, con `fsync`)
y `cargar()` al arrancar, en `servidor_grpc.py`.

---

## Caso 2 · Muere un worker después de aplicar y antes del ack (duplicado)

**Provocar** (con `DEMORA_ACK=6` puesto al levantar)

```powershell
juego partida felipe:10
# en T2 mirar cuál worker dice "espero 6 s antes del ack" y matar ese
docker compose kill worker1
juego tabla
docker compose start worker1
```

**Predicción.** El broker reentrega la partida al otro worker. El servidor la reconoce y no suma de
nuevo. Felipe sube 10, no 20.

**Qué se ve**

```text
[worker1] recibida tarea=3003dbb2 con 1 jugadas, proceso 3 s ...
[worker1] tarea=3003dbb2 aplicada: 1 jugadas aplicadas
[worker1] tarea=3003dbb2 aplicada, espero 6 s antes del ack ...
          ... docker compose kill worker1 ...
[worker2] recibida tarea=3003dbb2 con 1 jugadas (REENTREGADO), proceso 3 s ...
[servidor] AplicarPartida tarea=3003dbb2 REPETIDA, no se suma de nuevo
[worker2] tarea=3003dbb2 ya estaba aplicada, el servidor NO sumó de nuevo
200  GET /jugadores  {"jugadores":{"ana":7,"david":8,"felipe":14}}      <- 4 + 10, no 24
```

**Por qué.** Con ack manual, RabbitMQ borra el mensaje solo cuando recibe el ack. Si la conexión
del consumidor se corta antes, el mensaje vuelve a la cola con `redelivered=true`. Eso es
**at-least-once**. El duplicado se neutraliza porque la `tarea` funciona como `id_solicitud`: el
servidor guarda las tareas aplicadas y no las repite (**idempotencia**). Resultado: efecto
**exactly-once** sobre la tabla.

**Relación con la "escritura doble".** El worker escribe en dos lugares: aplica en el servidor (1)
y hace ack en RabbitMQ (2). Este caso es justo "cae entre 1 y 2". No queda inconsistente porque
la reentrega + la deduplicación por `tarea` atan los dos pasos (consumidor idempotente). La API,
en cambio, nunca escribe en dos lugares en la misma petición.

**Cómo se rompería y cómo se arregla.**
- Con `auto_ack=True` el broker borra el mensaje al entregarlo. Si el worker muere antes de
  aplicar, la partida **se pierde** (at-most-once). Arreglo: ack manual (lo que usamos).
- Si el worker deduplicara en su memoria, no serviría: la reentrega llega al **otro** worker.
  Arreglo: la memoria de ids vive donde vive el estado, en el servidor.

---

## Caso 3 · Cae una réplica de la API (api1 o api2)

**Provocar**

```powershell
docker compose kill api1
juego tabla --repetir 4
juego anotar david 1
docker compose start api1
juego tabla --repetir 4
```

**Predicción.** Todo sigue con api2. La primera petición puede tardar ~1 s. Al volver, api1 entra
de nuevo al reparto.

**Qué se ve**

```text
200    46.8 ms  GET /jugadores  {...,"replica":"api2"}
200  1010.6 ms  GET /jugadores  {...,"replica":"api2"}   <- Nginx probó api1, esperó 1 s y pasó a api2
200     5.2 ms  GET /jugadores  {...,"replica":"api2"}
201    31.9 ms  POST /jugadores/david/puntos  {"jugador":"david","puntos":9,"replica":"api2"}
   ... docker compose start api1 ...
200  {...,"replica":"api2"}  200  {...,"replica":"api1"}  200  {...,"replica":"api2"}
```

**Por qué.** `proxy_connect_timeout 1s` + `proxy_next_upstream error timeout`: si api1 no contesta
en 1 s, Nginx reintenta la misma petición en api2. Con `max_fails=1 fail_timeout=10s` deja de
mandarle a api1 por 10 s. Como las APIs **no tienen estado**, cualquiera puede atender. Un `POST`
que ya llegó a una réplica **no** se reenvía (Nginx no repite métodos no idempotentes), así que no
hay doble anotación por esta vía.

**Cómo se recupera.** `start api1`. El `resolve` en `nginx.conf` hace que Nginx vuelva a preguntar
la IP de api1 al DNS de Docker cada 5 s, por si volvió con otra IP.

---

## Caso 4 · Cae RabbitMQ

**Provocar**

```powershell
juego partida david:2 felipe:3
juego partida david:10
docker compose kill rabbitmq
juego partida ana:1          # 503
juego tabla                  # 200, la ruta síncrona no se entera
docker compose start rabbitmq
```

**Predicción.** Síncrono normal. Partidas nuevas: 503 controlado. Lo que ya estaba en la cola
sobrevive. Los workers se reconectan solos.

**Qué se ve**

```text
503  4022.1 ms  POST /partidas  {"detail":{"error":"COLA_NO_DISPONIBLE","detalle":"gaierror",...}}
[worker1] tarea=3d8976db aplicada: 2 jugadas aplicadas
[worker1] se perdió la conexión con el broker (StreamLostError), me reconecto
[worker1] broker no disponible (gaierror), intento 1, reintento en 2 s
   ... docker compose start rabbitmq ...
[worker1] esperando en 'partidas', prefetch=1, ack manual
[worker1] recibida tarea=3d8976db con 2 jugadas (REENTREGADO), proceso 3 s ...
[worker1] tarea=3d8976db ya estaba aplicada, el servidor NO sumó de nuevo
200  GET /jugadores  {"jugadores":{"david":12,"felipe":3}}     <- 2 + 10, sin duplicar
```

**Por qué.** La cola es durable y los mensajes persistentes, y RabbitMQ guarda todo en el volumen
`rabbit`. La partida que estaba aplicada pero sin ack (el broker murió antes del ack) volvió a
entregarse, y el servidor la reconoció como repetida. El 503 tarda ~4 s porque el nombre
`rabbitmq` deja de existir en el DNS de Docker y la resolución tarda en fallar: igual es un error
controlado, no se cuelga.

**Cómo se rompería y cómo se arregla.** Una cola no durable desaparece al reiniciar el broker, y un
mensaje no persistente (`delivery_mode=1`) se pierde aunque la cola sea durable. Arreglo:
`queue_declare(durable=True)` + `delivery_mode=2` + volumen. **Bug encontrado y arreglado hoy:** el
worker moría si el broker caía con él conectado, porque el error de DNS (`socket.gaierror`) no es
un error de pika. Se agregó `OSError` al `except` en `cola.py` y `worker.py`.

---

## Caso 5 · Cae Nginx

**Provocar**

```powershell
docker compose kill nginx
juego tabla
docker compose start nginx
juego tabla
```

**Predicción.** El cliente se queda sin servicio aunque todo lo demás esté vivo.

**Qué se ve**

```text
0  4016.9 ms  GET /jugadores  {"error": "SIN RESPUESTA ([Errno -5] No address associated with hostname)"}
   ... docker compose start nginx ...
200  39.0 ms  GET /jugadores  {"jugadores":{...},"replica":"api2"}
```

**Por qué.** Nginx es la única puerta: es un **punto único de falla**. Las APIs, el servidor y la
cola siguen funcionando, pero el cliente solo conoce `http://nginx`.

**Cómo se arreglaría.** Dos Nginx con una IP virtual compartida (keepalived/VRRP) o un balanceador
administrado del proveedor de nube. No lo implementamos.

---

## Caso 6 · Servidor lento (deadline)

**Provocar**

```powershell
$env:DEMORA="5"; docker compose up -d servidor
juego anotar ana 1
$env:DEMORA="0"; docker compose up -d servidor
juego tabla
```

**Predicción.** La API corta a los 2 s con 504. Ojo: el servidor **sí aplicó** el cambio, solo
tardó en responder.

**Qué se ve**

```text
504  2029.0 ms  POST /jugadores/ana/puntos  {"detail":{"error":"DEADLINE_EXCEEDED",...}}
200  GET /jugadores  {"jugadores":{"ana":11,...}}       <- ana subió de 10 a 11
```

**Por qué.** El deadline limita cuánto espera la API, no lo que hace el servidor. Un timeout no
dice si la operación se hizo o no (semántica **maybe**, como en la semana 11). Por eso
`DEMORA` espera **después** de aplicar.

**Cómo se arregla.** Que el cliente reintente con el **mismo** `id_solicitud`: el servidor ya
deduplica, devolvería lo guardado sin sumar. Hoy la API genera el id en cada petición, así que un
reintento del cliente sería otra operación. Mejora pendiente: aceptar el id desde el cliente.

---

## Caso 7 · Partida inválida (mensaje que siempre fallaría)

**Provocar**

```powershell
juego partida zoe:1
juego estado <tarea>
```

**Qué se ve**

```text
202  POST /partidas  {"tarea":"95314b6c","estado":"en_cola",...}
[worker2] tarea=95314b6c rechazada: el jugador zoe no existe
200  GET /partidas/95314b6c  {"estado":"rechazada","detalle":"el jugador zoe no existe","jugadores":{}}
```

**Por qué.** Si el worker hiciera `nack` con reencolar, el mensaje volvería y fallaría para
siempre (**mensaje venenoso**). El servidor valida todas las jugadas antes de aplicar (todo o nada),
guarda el resultado `rechazada` y el worker hace ack. El cliente se entera consultando el estado.
Un mensaje que ni siquiera es JSON se descarta con `basic_reject(requeue=False)`.

---

## Caso 8 · Cae un worker sin mensajes en la mano, o los dos

```powershell
docker compose stop worker1 worker2
juego partida ana:1 ; juego partida ana:2      # 202 y 202, quedan en la cola (se ven en la consola)
docker compose start worker1 worker2           # se procesan al volver
```

La cola **amortigua**: guarda el trabajo hasta que haya quien lo haga. Con 100 partidas en cola y
2 workers de 3 s cada una, la última esperó ~151 s (medido). Si la cola crece, se agregan workers.
