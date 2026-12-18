# Proyecto integrador · Servicio de juegos (tabla de puntajes por rondas)

Equipo Castro - Osorio · Felipe Castro, David Osorio · Sistemas Distribuidos (FDICI25) · Evaluación 6

Es el mismo dominio de todo el semestre (tabla de puntajes de un juego multijugador: `unir`,
`anotar`, `tabla`), ahora como aplicación distribuida orientada a objetos: objetos remotos de
Pyro5 en nodos distintos, una cola de RabbitMQ con dos workers y un árbitro elegido entre ellos
que cierra las **rondas** del juego y entrega el bono al ganador de cada una.

## Levantar en tres comandos

```bash
git clone https://github.com/Pewiz/sd-castro-osorio.git
cd sd-castro-osorio/proyecto
docker compose up -d --build
```

Antes, bajen cualquier otra semana con `docker compose down`: todas usan la red `sd_net` y
varias los mismos nombres de contenedor (`sd_nombres`, `sd_cliente`, `sd_rabbitmq`).

Para jugar (en PowerShell se define un atajo; en bash `alias c='docker compose exec cliente python cliente.py'`):

```powershell
function c { docker compose exec cliente python cliente.py @args }
c nombres                      # lo que hay en el servidor de nombres
c partida david:3 felipe:5     # una partida de punta a punta
c ver                          # monitor: tabla, ronda, árbitro, partidas vivas (Ctrl+C para salir)
docker compose logs -f lobby worker1 worker2 juegos
```

Consola de RabbitMQ en http://localhost:15672 (usuario y clave `guest`). Para empezar de cero
(tabla y cola vacías): `docker compose down -v`.

## Arquitectura

Diagrama en [`arquitectura.drawio`](arquitectura.drawio) (se abre en app.diagrams.net). Coincide
con `docker-compose.yml`.

![Arquitectura](arquitectura.drawio.png)

```text
cliente --Pyro5--> lobby [Lobby, Partida*] --Pyro5, objeto a objeto--> juegos [Juegos] (volumen datos)
                     |                                                     ^
                     +--AMQP, partida por valor--> rabbitmq --AMQP--> worker1, worker2 --Pyro5--+
todos se registran y se buscan en: nombres                worker1 <--Bully--> worker2 (árbitro)
* Partida viaja por referencia
```

| Nodo | Rol | Objeto remoto | Habla con |
|---|---|---|---|
| `nombres` | Servidor de nombres de Pyro5 (9090) | — | todos |
| `lobby` | Entrada para jugar. Fabrica partidas | `Lobby` (con nombre) y `Partida` (por referencia) | `juegos` (Pyro5), `rabbitmq` (AMQP) |
| `juegos` | Marcador. **Único nodo con estado**, guardado en el volumen `datos` | `Juegos` (con nombre) | — |
| `rabbitmq` | Cola durable `partidas`, volumen `rabbit` | — | — |
| `worker1`, `worker2` | Aplican las partidas de la cola. Eligen árbitro entre ellos | `Arbitro` (con nombre `worker.1`, `worker.2`; el ganador además `arbitro`) | `rabbitmq`, `juegos`, el otro worker |
| `cliente` | `cliente.py` | — | `lobby`, `juegos` |

## Los ocho requisitos y dónde se ven

| # | Requisito | Cómo lo cumplimos | Dónde se ve |
|---|---|---|---|
| 1 | Tres nodos o más con roles distintos en `sd_net` | 7 contenedores con 6 roles | `docker compose ps` |
| 2 | Dos clases remotas en nodos distintos y una llamada objeto a objeto | `Lobby` (nodo `lobby`) llama a `Juegos` (nodo `juegos`) en `unir` y `abrir_partida`. Además `Arbitro` en los workers | `c unir ana` y el log del lobby |
| 3 | Objeto por referencia con ciclo de vida | `Partida`: nace en `abrir_partida`, viaja como proxy, se usa con `anotar`, muere en `finalizar` o `cancelar` | `c partida david:3 felipe:5` termina con `unknown object` |
| 4 | Servidor de nombres, sin direcciones en el código | Todo por nombre lógico `sd.castro-osorio.*`. Pyro5 lee `PYRO_HOST` y `PYRO_NS_HOST` del compose | `c nombres` |
| 5 | Cola con al menos dos workers | Cola durable `partidas`, `prefetch=1`, ack manual, `worker1` y `worker2` | `c rafaga 6` y `docker compose logs -f worker1 worker2` |
| 6 | Exclusión mutua o elección de líder | Elección de líder (Bully) entre los workers. Solo el árbitro cierra rondas. Agregados: token de cerca (época) y regreso del líder caído | `c ver`, `c rondas`, `c cerca` |
| 7 | Falla provocada con comportamiento documentado | 8 caídas probadas con predicción y salida real | [`casos_falla.md`](casos_falla.md) |
| 8 | README, diagrama y bitácora | Este archivo, `arquitectura.drawio`, `bitacora.md` | — |

## Qué es objeto remoto y qué viaja por valor (y por qué)

| Cosa | Cómo viaja | Por qué |
|---|---|---|
| `Juegos`, `Lobby`, `Arbitro` | Objetos remotos con nombre | Son servicios: tienen un lugar fijo y muchos los usan |
| `Partida` | **Por referencia** (proxy sin nombre) | Tiene estado que cambia durante el juego (`anotar`). Si viajara por valor, cada jugador tendría su copia y los puntos no se juntarían. Vive en el lobby y solo el que la abrió tiene la referencia |
| Resultado de la partida al finalizar | **Por valor**, JSON `{id, jugadas}` en la cola | Ya no cambia. Tiene que sobrevivir a la caída del lobby y de `juegos`, y un objeto remoto no se puede guardar en una cola |
| Tabla, ronda, historial, `ver()` | **Por valor** (dict) | Son fotos para mostrar. Una referencia obligaría a una llamada remota por cada dato |
| Excepciones del dominio | **Por valor** | Pyro5 las serializa. Cada nodo registra `ErrorDominio`, `ErrorParametros` y `NoDisponible` para reconstruirlas (`comun.py`) |

## Coordinación: el árbitro de rondas

El juego va por rondas de 30 s (`RONDA`). Al cerrar una ronda, quien más puntos sumó **en esa
ronda** recibe un bono de 10 (`BONO`); con empate, nadie. Ese cierre lo tiene que hacer **un solo
nodo**: si los dos workers cerraran, el bono se pagaría dos veces o se cerrarían dos rondas
seguidas. Por eso los workers eligen un **árbitro** con el algoritmo del matón (Bully, de
`semana16/laboratorio/nodo_bully.py`): gana el `MI_ID` más alto vivo.

- **Modo de falla.** Si el árbitro cae, el otro lo nota por latido (1 s) y se proclama: unos 3 s sin
  árbitro (medido: 2 s entre detectar y proclamarse). La ronda no se pierde porque el tiempo
  lo mide `juegos` con su propio reloj, no el árbitro.
- **Agregado 1, token de cerca.** Cada árbitro recién elegido pide a `Juegos.nueva_epoca()` una
  época que siempre crece y se guarda en disco antes de entregarse. `Juegos.cerrar_ronda(ronda,
  época, …)` rechaza a quien trae una época que no es la vigente. Un árbitro congelado o aislado
  que vuelve creyéndose líder no puede cerrar (`casos_falla.md`, casos 2 y 8).
- **Agregado 2, regreso del líder caído.** Cuando `worker2` vuelve, inicia elección y, por ser
  mayor, recupera el puesto con una época nueva; `worker1` se retira.
- **Por qué elección de líder y no exclusión mutua.** No hay un recurso que muchos usen por turnos:
  hay una tarea periódica que uno solo debe hacer. Con exclusión mutua, cada worker pediría el
  permiso cada segundo solo para ver si le toca cerrar. Además el estado ya está en un solo nodo
  (`juegos`), que serializa sus operaciones con un candado; lo distribuido es *quién decide*.

## Mejoras desde la Evaluación 5 y pendientes de la bitácora

| Pendiente | Dónde quedó |
|---|---|
| La tabla se perdía al caer el servidor (bitácora, entrada 2) | `juegos.py` guarda tabla, rondas, ids aplicados y época en el volumen `datos`, temporal + `fsync` + renombrar, **antes** de responder. Caso 3 |
| Segunda clase remota en otro nodo que llame a `Juegos` (bitácora, entrada 2) | `Lobby` en el nodo `lobby` (`lobby.py`) |
| Ev5, caso 6: un reintento del cliente era otra operación porque el id se generaba en cada petición | El id lo genera la `Partida` una vez y viaja en el mensaje. Reintentar `finalizar()` o una reentrega del broker reusan el mismo id. Casos 5 y 7 |
| Ev5, caso 4: el worker moría si el broker caía (`socket.gaierror`) | `cola.py` y `worker.py` atrapan `OSError` y se reconectan. Casos 5 y 8 |
| Un diagrama que coincida con lo que corre | `arquitectura.drawio`, uno solo, igual al compose |
| Mecanismo de coordinación (bitácora, entrada 2) | `arbitro.py` |

## Archivos

| Archivo | Qué es | Viene de |
|---|---|---|
| `docker-compose.yml` | Los 7 contenedores, la red `sd_net` y los volúmenes `datos` y `rabbit` | semanas 12 a 16 |
| `dominio.py` | Reglas del negocio sin red: `Marcador` con tabla, partidas y rondas | semanas 11 a 13 |
| `comun.py` | Nombres lógicos, registro y re-registro, `Remoto` (URI recordada y proxy por llamada), `con_reintento` | semana 16, clínica semana 17 |
| `juegos.py` | Nodo `juegos`: objeto `Juegos`, persistencia, deduplicación y token de cerca | semana 12 y Evaluación 5 |
| `lobby.py` | Nodo `lobby`: objetos `Lobby` y `Partida` | semana 12 |
| `cola.py` | RabbitMQ: cola durable, publicación persistente con confirmación, reconexión | semanas 13 y 14, Evaluación 5 |
| `worker.py` | Nodo worker: consumidor con ack manual y candidato a árbitro | semana 13 (`procesador.py`) y Evaluación 5 |
| `arbitro.py` | Elección Bully, cierre de rondas y época | semana 16 (`nodo_bully.py`) |
| `cliente.py` | Cliente de línea de comandos | semana 12 (`cliente_pyro.py`) |
| `arquitectura.drawio`, `arquitectura.drawio.png` | Diagrama por niveles y su imagen | — |
| `casos_falla.md` | Tabla de predicciones por contenedor y las 8 caídas probadas | — |
| `GUION.md` | Guion de 8 minutos y respuestas a las preguntas tipo | — |
| `ALCANCE.md`, `ENUNCIADO.md`, `bitacora.md` | Documentos del proyecto | — |

## Variables (se cambian sin tocar código)

| Variable | Defecto | Nodo | Para qué |
|---|---|---|---|
| `RONDA` | `30` | workers | Segundos por ronda |
| `BONO` | `10` | juegos | Puntos extra para el ganador de la ronda |
| `PROCESO` | `2` | workers | Segundos que el worker "revisa" la partida. Da tiempo de ver el reparto y de matar un worker con la partida en la mano |
| `DEMORA_ACK` | `0` | workers | Segundos entre aplicar y confirmar, para provocar la reentrega (caso 7) |
| `EQUIPO` | `castro-osorio` | todos | Prefijo de los nombres lógicos `sd.<EQUIPO>.*` |

En PowerShell: `$env:RONDA="15"; docker compose up -d worker1 worker2`.
