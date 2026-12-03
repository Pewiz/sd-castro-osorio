# Semana 14, observaciones del laboratorio (Guía N°6)

Equipo castro-osorio  Dominio servicio de juegos (tabla de puntajes)  Fecha 27-11-2026

Integrantes Felipe Castro, David Osorio

## Entorno

| Dato | Valor |
|---|---|
| CPU de Docker | 12 |
| Procesador del notebook | AMD Ryzen 5 5500U, 6 núcleos físicos y 12 hilos |
| Sistema operativo | Windows 11 Home, Docker Desktop 29.1.3 (WSL2) |
| Broker | RabbitMQ 4.4.1, nodo `rabbit@rabbitmq` |



## Paso 1. Carpeta semana14 y broker arriba

```
$ docker compose config -q         
$ docker compose --profile herramientas build
$ docker compose up -d rabbitmq
$ docker compose ps rabbitmq
sd_rabbitmq   rabbitmq:4-management   Up 8 seconds (healthy)   0.0.0.0:15672->15672/tcp

$ curl -u guest:guest http://localhost:15672/api/overview
consola OK 4.4.1 rabbit@rabbitmq
```

Usamos la carpeta de la semana 13 y le sumamos los archivos de la guía.

Cambio: a nuestro `cola.py` le faltaban funciones que usa la guía (`leer()`, `env_bool()` y
`nombre_nodo()`), así que las agregamos.

## Paso 2. Filtrado por tópico con el dominio propio

Cada evento lleva una etiqueta (clave) con la forma `juegos.<accion>.<jugador>`.

```
juegos.anotar.david     david suma puntos
juegos.unir.ana         ana entra a la tabla
```

| Suscriptor | Claves de enlace (CLAVES) | Cola (temporal o durable) |
|---|---|---|
| auditoria | `#` | durable, `auditoria` |
| marcador (por operación) | `juegos.anotar.*` | temporal |
| david (por objeto) | `juegos.*.david` | temporal |

```
$ docker compose run --rm -e NOMBRE=auditoria -e CLAVES="#" -e COLA=auditoria suscriptor
$ docker compose run --rm -e NOMBRE=marcador -e CLAVES="juegos.anotar.*" suscriptor
$ docker compose run --rm -e NOMBRE=david -e CLAVES="juegos.*.david" suscriptor
```

Antes de publicar, anoten qué suscriptor creen que recibe cada evento (sí o no). Después anoten lo que vieron.

| Clave publicada | auditoria (predicción / visto) | marcador (predicción / visto) | david (predicción / visto) |
|---|---|---|---|
| `juegos.anotar.david 5` | sí / sí | sí / sí | sí / sí |
| `juegos.unir.ana` | sí / sí | no / no | no / no |
| `juegos.anotar.felipe 3` | sí / sí | sí / sí | no / no |
| `--n 2 juegos.unir.david` | sí / sí (2) | no / no | sí / sí (2) |

Acertamos las 12 predicciones.

```
== auditoria
[18:11:38] [auditoria] suscrito a ['#'] en 'eventos' con la cola auditoria (durable, sobrevive si me caigo)
[18:11:53] [auditoria] <- juegos.anotar.david              datos=['5'] id=1  [total 1]
[18:11:56] [auditoria] <- juegos.unir.ana                  datos=[] id=1  [total 2]
[18:11:59] [auditoria] <- juegos.anotar.felipe             datos=['3'] id=1  [total 3]
[18:12:01] [auditoria] <- juegos.unir.david                datos=[] id=1  [total 4]
[18:12:01] [auditoria] <- juegos.unir.david                datos=[] id=2  [total 5]
== marcador
[18:11:40] [marcador] suscrito a ['juegos.anotar.*'] en 'eventos' con la cola amq.gen-YP1hYnxGQt-gQBXCLcawPw (temporal, se borra cuando salgo)
[18:11:53] [marcador] <- juegos.anotar.david              datos=['5'] id=1  [total 1]
[18:11:59] [marcador] <- juegos.anotar.felipe             datos=['3'] id=1  [total 2]
== david
[18:11:42] [david] suscrito a ['juegos.*.david'] en 'eventos' con la cola amq.gen-XPYqqrmERBSKFnZyYXAuSg (temporal, se borra cuando salgo)
[18:11:53] [david] <- juegos.anotar.david              datos=['5'] id=1  [total 1]
[18:12:01] [david] <- juegos.unir.david                datos=[] id=1  [total 2]
[18:12:01] [david] <- juegos.unir.david                datos=[] id=2  [total 3]
```

Qué claves escucha cada cola (captura en `evidencia_exchange.png`).

| Cola | Clave de enlace |
|---|---|
| `auditoria` | `#` |
| `amq.gen-YP1hYnxGQt-gQBXCLcawPw` (marcador) | `juegos.anotar.*` |
| `amq.gen-XPYqqrmERBSKFnZyYXAuSg` (david) | `juegos.*.david` |

Evento publicado cuando nadie estaba suscrito. ¿Qué mostró `evento.py` y por qué?

```
$ docker compose run --rm evento juegos.anotar.david 5
[18:11:31] [ae41cb] id=1 clave=juegos.anotar.david -> NADIE estaba suscrito a esa clave, el broker descarto el evento
[18:11:31] [ae41cb] listo, 0 entregado(s) al exchange 'eventos', 1 descartado(s) por no tener suscriptores
```

> Mostró que el evento se perdió. Nadie estaba escuchando y RabbitMQ no guarda eventos que nadie
> espera, así que lo botó. `evento.py` lo supo porque le pide a RabbitMQ que le avise (`mandatory=True`).

## Paso 3. Falla provocada, suscriptores apagados

Mandamos 3 eventos con los dos suscriptores apagados. A `marcador` le tocaban 2 de ellos.

| Suscriptor | Tipo de cola | Eventos recibidos al volver |
|---|---|---|
| auditoria | durable | 3 |
| marcador | temporal | 0 |

```
== auditoria
[14:20:07] [auditoria] suscrito a ['#'] en 'eventos' con la cola auditoria (durable, sobrevive si me caigo)
[14:20:07] [auditoria] <- juegos.anotar.david              datos=['5'] id=1  [total 1]
[14:20:07] [auditoria] <- juegos.anotar.felipe             datos=['3'] id=1  [total 2]
[14:20:07] [auditoria] <- juegos.unir.ana                  datos=[] id=1  [total 3]
== marcador
[14:20:08] [marcador] suscrito a ['juegos.anotar.*'] en 'eventos' con la cola amq.gen-dqg_I17WRMGjuByZXgR40w (temporal, se borra cuando salgo)
```

Expliquen la diferencia usando las palabras transiente y persistente (Tanenbaum, cap. 4).

> `auditoria` es **persistente**: su cola se queda guardada aunque se apague, así que al volver
> recibió los 3 eventos.
> `marcador` es **transiente**: su cola se borra cuando se apaga, así que perdió sus 2 eventos.

## Paso 4. Flujo continuo, línea base

| Escenario | Recibidas | Perdidas | Latencia media (ms) | Latencia p95 (ms) | Jitter final (ms) |
|---|---|---|---|---|---|
| base | 600 | 0 | 1.6 | 2.1 | 0.2 |

El sensor manda 20 lecturas por segundo durante 30 s. Sin fallas todo llega en unos 2 ms.

## Paso 5. Falla provocada en el flujo, monitor pausado 5 segundos

| Escenario | FRESCURA_MS | Recibidas | Perdidas | Latencia media (ms) | Latencia p95 (ms) | Latencia máx (ms) | Jitter máx (ms) |
|---|---|---|---|---|---|---|---|
| pausa | 0 | 600 | 0 | 455.3 | 3709.9 | 5126.2 | 320.7 |
| pausa_frescura | 500 | 508 | 92 | 16.4 | 2.4 | 5113.0 | 590.4 |

Sin límite de frescura no se pierde nada, pero algunas lecturas llegan hasta 5 s tarde. Con un
límite de 500 ms se botan las lecturas viejas y solo llegan las nuevas. Datos en `mediciones/flujo.csv`.

¿Por qué la latencia máxima casi no cambia entre los dos escenarios, aunque la media y el p95 bajan mucho?

> Porque el límite solo bota lecturas que siguen esperando en la cola. Una lectura ya la tenía el
> monitor cuando se pausó, así que llegó 5 s tarde igual. Las demás lecturas viejas se botaron, por
> eso bajan el promedio y el p95.

## Preguntas de cierre

1. En nuestro dominio, ¿qué datos se comportan como mensajes (cada uno importa) y cuáles como flujo (solo importa el más reciente)? Den un ejemplo de cada uno.

> **Mensaje:** `juegos.anotar.david 5`. Si se pierde, el puntaje queda mal.
>
> **Flujo:** la tabla de puntajes en pantalla. Solo sirve la más nueva.

2. Si mañana se agrega un nuevo consumidor de nuestros eventos, ¿qué hay que cambiar en el publicador? Justifiquen con el desacoplamiento de pub/sub.

> Nada. El publicador no sabe quién recibe los eventos. El nuevo consumidor solo se suscribe a las
> claves que le interesan.

3. ¿Qué parte de este laboratorio van a usar en la presentación del 4 de diciembre?

> El paso 2, donde cada suscriptor recibe solo los eventos que le interesan, y el paso 3, la
> diferencia entre la cola que se guarda y la que se borra.
