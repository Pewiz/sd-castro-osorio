# Casos de falla del proyecto: predicción, caída, observación, explicación y recuperación

Todo se probó el 17-12-2026 sobre `proyecto/` tal como está en el repositorio. Las salidas son
reales; la hora es la del contenedor (UTC). Atajo usado en PowerShell:

```powershell
function c { docker compose exec cliente python cliente.py @args }
```

Antes de cada caída conviene dejar abierto el monitor en otra terminal (`c ver`) y los logs en
una tercera (`docker compose logs -f lobby worker1 worker2 juegos`).

## Tabla de predicciones por contenedor (para la caída que elija el profesor)

| Si cae | Comando | Qué predecimos | Por qué | Cómo se recupera |
|---|---|---|---|---|
| `worker1` | `docker compose kill worker1` | `worker2` toma todas las partidas. La que `worker1` tenía en la mano vuelve a la cola y se aplica **una** vez | Ack manual: sin ack el broker la reentrega. Juegos recuerda los ids aplicados | `docker compose start worker1`. Entra al reparto y acepta al árbitro que ya está |
| `worker2` (árbitro) | `docker compose kill worker2` | Lo mismo con la cola, y además `worker1` nota en ~1 s que el árbitro no responde, se proclama con una época nueva y sigue cerrando rondas (~3 s sin árbitro) | Bully: si nadie mayor contesta, se proclama. La ronda la mide Juegos, así el nuevo árbitro sigue la misma ronda | `docker compose start worker2`. Por ser mayor recupera el puesto (época nueva) y `worker1` se retira |
| `worker2` congelado | `docker compose pause worker2` | Igual que el anterior. Al hacer `unpause`, `worker2` se cree árbitro, pero su época es vieja: se entera, llama a elección y gana con época nueva. **Nunca** hay dos bonos para la misma ronda | Token de cerca: Juegos solo acepta la época vigente | `docker compose unpause worker2` |
| `juegos` | `docker compose stop juegos` | Unir y abrir partidas: el lobby reintenta 1-2-4 s y responde *juegos no está disponible*. Las partidas que terminan **sí** se aceptan (van a la cola) y los workers las devuelven a la cola hasta que vuelva. Las rondas se pausan | Juegos es el único nodo con estado. La cola desacopla en el tiempo | `docker compose start juegos`. Lee `/datos/estado.json`: tabla, rondas, ids y época intactos. Las partidas en cola se aplican una vez |
| `lobby` | `docker compose kill lobby` | Las partidas **abiertas** se pierden (vivían en la memoria del lobby) y no suman nada. Las ya finalizadas no se pierden (están en la cola). La tabla no cambia | La `Partida` es un objeto por referencia: su estado vive en el nodo que la creó | `docker compose start lobby`. Se registra de nuevo y se abren partidas nuevas |
| `nombres` | `docker compose kill nombres` | Lo ya resuelto sigue: workers, lobby, árbitro y el monitor siguen funcionando con las URIs que conocen. Las búsquedas nuevas fallan (`c tabla` da *Failed to locate the nameserver*) | El servidor de nombres solo se usa para encontrar, no para hablar | `docker compose start nombres`. Vuelve vacío y en ≤ 5 s cada nodo se registra otra vez |
| `rabbitmq` | `docker compose kill rabbitmq` | `finalizar()` falla con un error claro y la partida **sigue viva** (el cliente reintenta). Unir, consultas y rondas siguen. Los workers se reconectan solos | Cola durable, mensajes persistentes y volumen `rabbit` | `docker compose start rabbitmq`. Lo que estaba en la cola sigue ahí |
| Red de un worker | `docker network disconnect sd_net sd_worker2` | Si era el árbitro, `worker1` asume en ~3 s. La partida que el aislado tenía en la mano queda retenida hasta que el broker lo da por muerto (heartbeat de 10 s, unos 20 s) y la aplica el otro | El broker no ve un cierre de conexión, solo deja de recibir latidos | `docker network connect sd_net sd_worker2`. Si era árbitro, ve su época vieja y vuelve a ganar la elección |

---

## Caso 1 · Cae el árbitro (`worker2`) con partidas en la cola (nuestra caída)

**Provocar**

```powershell
c rafaga 6
docker compose kill worker2
c tabla
docker compose start worker2
```

**Predicción.** No se pierde ninguna partida. `worker1` las procesa todas y, a los pocos segundos,
es el nuevo árbitro con una época mayor. Cuando `worker2` vuelve, recupera el puesto.

**Qué se ve**

```text
00:38:37 [worker2] recibí partida 41177d74 {'ana': 2}, la reviso 2 s ...
                   ... docker compose kill worker2 ...
00:38:39 [worker1] recibí partida 41177d74 {'ana': 2} (REENTREGADA), la reviso 2 s ...
00:38:40 [worker1] el árbitro worker2 NO RESPONDE
00:38:40 [worker1] ELECCION, pregunto a los mayores ['worker2']
00:38:41 [juegos]  partida 41177d74 aplicada -> {'ana': 32}
00:38:48 [worker1] worker2 no responde
00:38:48 [juegos]  nueva época 2 para el árbitro worker1
00:38:48 [worker1] *** SOY EL ÁRBITRO *** época 2
00:38:54 [juegos]  RONDA 3 cerrada por worker1 (época 2): gana ana (+10), puntos {'david': 4, 'felipe': 6, 'ana': 17}
                   ... docker compose start worker2 ...
00:39:16 [juegos]  nueva época 3 para el árbitro worker2
00:39:16 [worker2] *** SOY EL ÁRBITRO *** época 3
00:39:16 [worker1] dejo de ser árbitro, worker2 es mayor
```

En esta corrida pasaron 8 s sin árbitro (00:38:40 a 00:38:48). Después del arreglo de abajo, la
misma caída tomó 2 s:

```text
00:40:43 [worker1] el árbitro worker2 NO RESPONDE
00:40:45 [worker1] *** SOY EL ÁRBITRO *** época 5
```

**Por qué.** La partida `41177d74` estaba en manos de `worker2` sin ack. Al morir, su conexión AMQP
se cerró y el broker la reentregó a `worker1`. Bully: `worker1` le pregunta al único mayor, no
contesta, se proclama. El tiempo de la ronda lo cuenta Juegos, así que la ronda en curso siguió.

**Problema que encontramos y arreglamos.** El cambio de árbitro tardaba 8 s: la
llamada a `worker2` se quedaba resolviendo el nombre de un contenedor que ya no existe (el DNS de
Docker reenvía la consulta al anfitrión) y el timeout de Pyro5 no cubre esa espera. Se arregló con
`dns_opt: [timeout:1, attempts:1]` y `PYRO_PREFER_IP_VERSION=4` en `docker-compose.yml`.

---

## Caso 2 · El árbitro se congela y vuelve creyéndose árbitro (token de cerca)

**Provocar**

```powershell
docker compose pause worker2
# esperar ~5 s
docker compose unpause worker2
c cerca
```

**Predicción.** `worker1` asume con época nueva. Al despertar, `worker2` no puede cerrar rondas
con su época vieja: se da cuenta, llama a elección y gana (es mayor) con una época aún más nueva.

**Qué se ve**

```text
[worker1] el árbitro worker2 NO RESPONDE
[juegos]  nueva época 8 para el árbitro worker1
[worker1] *** SOY EL ÁRBITRO *** época 8
          ... docker compose unpause worker2 ...
[worker2] la época vigente es 8 (worker1) y la mía 7. Ya no soy árbitro, llamo a elección
[juegos]  nueva época 9 para el árbitro worker2
[worker2] *** SOY EL ÁRBITRO *** época 9
[worker1] dejo de ser árbitro, worker2 es mayor
[juegos]  RONDA 9 cerrada por worker2 (época 9): sin ganador, puntos {}

$ c cerca
época vigente 9 (worker2). Intento cerrar la ronda 10 con la época 8
respuesta de Juegos {'cerrada': False, 'motivo': 'epoca', 'vigente': 9, 'lider': 'worker2'}
[juegos]  RECHAZO cerrar ronda 10 de arbitro-viejo: trae época 8 y la vigente es 9 (worker2). Token de cerca viejo
```

**Por qué.** Un proceso congelado (pausa del recolector de basura, máquina virtual detenida) no
sabe que el tiempo pasó. Juegos guarda la última época entregada y rechaza cualquier cierre con
otra. Hay dos defensas: la **época** (solo decide el árbitro vigente) y el **número de ronda** (un
reintento del mismo árbitro no cierra dos veces). `c cerca` muestra el rechazo de forma
determinista, porque en vivo es difícil congelar justo entre leer y cerrar la ronda.

---

## Caso 3 · Cae `juegos` con una partida en curso

**Provocar**

```powershell
c partida david:4 felipe:1 --esperar 8     # en otra terminal
docker compose stop juegos                 # durante la espera
c unir beto                                # error claro tras reintentar
docker compose start juegos
c tabla
```

**Predicción.** Unir falla con error claro tras 1 + 2 s de reintentos. La partida sí se finaliza
(queda en la cola) y se aplica una vez cuando Juegos vuelve, con la tabla anterior intacta.

**Qué se ve**

```text
[lobby]   juegos.unir intento 1/3 falló (CommunicationError), espero 1 s
[lobby]   juegos.unir intento 2/3 falló (CommunicationError), espero 2 s
[lobby]   juegos.unir falló 3 veces, me rindo
ERROR, servicio no disponible: juegos no está disponible, intenta en un rato
[lobby]   partida 52a9a970 publicada en la cola 'partidas' por valor {'david': 4, 'felipe': 1}
[worker2] juegos no disponible (CommunicationError), partida 52a9a970 vuelve a la cola en 2 s
[worker1] recibí partida 52a9a970 {'david': 4, 'felipe': 1} (REENTREGADA), la reviso 2 s ...
          ... docker compose start juegos ...
[juegos]  estado recuperado de disco: tabla {'david': 21, 'felipe': 35, 'ana': 52}, ronda 12, 13 partidas aplicadas, época 12 (worker2)
[juegos]  partida 52a9a970 aplicada -> {'david': 25, 'felipe': 36}
[worker1] juegos cambió de dirección, ahora PYRO:juegos@juegos:44347
[juegos]  RONDA 12 cerrada por worker2 (época 12): gana david (+10), puntos {'david': 4, 'felipe': 1}
```

**Por qué.** El reintento del lobby es **al menos una vez** y solo se usa en operaciones que se
pueden repetir (consultas y `unir`, que la segunda vez dice *ya existe*). El worker hace
`basic_nack(requeue=True)`. Juegos vuelve con otro puerto; `Remoto` lo nota, pregunta de nuevo al
servidor de nombres y sigue. El estado se escribe a disco **antes** de responder.

---

## Caso 4 · Cae `nombres`

**Qué se ve**

```text
$ c tabla
ERROR de nombres, no encuentro el objeto: Failed to locate the nameserver
[worker1] el servidor de nombres NO RESPONDE, sigo con las direcciones que ya conocía
[lobby]   el servidor de nombres NO RESPONDE, sigo atendiendo con mi dirección de siempre
c ver (abierto desde antes de la caída):
00:46:18   ronda  17 lleva 30 s, ... época vigente 20 (worker2)   árbitro worker2, época 20, cerró 0 rondas
00:46:25   ronda  18 lleva 4 s, ...  época vigente 20 (worker2)   árbitro worker2, época 20, cerró 1 rondas
          ... docker compose start nombres ...
[worker1] el servidor de nombres no me tenía, me registré otra vez como ['worker.1']
[juegos]  el servidor de nombres no me tenía, me registré otra vez como ['juegos']
[lobby]   el servidor de nombres no me tenía, me registré otra vez como ['lobby']
```

Con `nombres` caído se cerró una ronda: el árbitro ya conocía la URI de Juegos. El servidor de
nombres de Pyro5 guarda su lista en memoria; por eso cada nodo se vuelve a registrar cada 5 s
(lección de la falla de la semana 12).

---

## Caso 5 · Cae `rabbitmq` con una partida abierta

**Qué se ve**

```text
no se pudo finalizar: la cola no está disponible, la partida sigue abierta: vuelve a llamar finalizar()
la partida SIGUE VIVA en el lobby, reintento cada 3 s durante 60 s
[worker1] se perdió la conexión con el broker (StreamLostError), me reconecto
          ... docker compose start rabbitmq ...
finalizar -> {'partida': 'ebde588e', 'estado': 'en_cola', 'jugadas': {'felipe': 7}}
[worker1] partida ebde588e aplicada -> {'felipe': 43}
```

`finalizar()` solo mata la partida después de que el broker confirmó la publicación
(`confirm_delivery`). Si se publicara dos veces, el `id` de la partida evita que sume dos veces.

---

## Caso 6 · Cae `lobby` con una partida abierta

```text
espero 6 s antes de finalizar (momento para provocar una falla)
el lobby no responde (ConnectionClosedError). La partida vivía en su memoria: se perdió y no se sumó nada a la tabla
```

Es el costo de que la partida sea un objeto por referencia: su estado vive en un solo nodo. Lo
aceptamos porque una partida no finalizada no promete nada (como desconectarse a mitad de un
juego), y así el lobby no necesita disco. Mejora posible: guardar las partidas abiertas.

---

## Caso 7 · Un worker muere después de aplicar y antes del ack

```powershell
$env:DEMORA_ACK="6"; docker compose up -d worker1 worker2
c partida ana:10
docker compose kill worker1        # el que dice "espero 6 s antes del ack"
$env:DEMORA_ACK="0"; docker compose up -d worker1 worker2
```

```text
[worker1] partida 0a66a8ac aplicada, espero 6 s antes del ack ...
[worker2] recibí partida 0a66a8ac {'ana': 10} (REENTREGADA), la reviso 2 s ...
[juegos]  partida 0a66a8ac REPETIDA, no se suma de nuevo
tabla: ana 52 -> 62      (y no 72)
```

At-least-once del broker + idempotencia en Juegos = efecto una sola vez.

---

## Caso 8 · Se aísla de la red al árbitro

```powershell
docker network disconnect sd_net sd_worker2
c rafaga 4
docker network connect sd_net sd_worker2
```

```text
[worker1] recibí partida eaebc6ff ... ae0c5ca0 ... ea327613          (3 de 4 las toma worker1)
[worker1] el árbitro worker2 NO RESPONDE
[worker1] *** SOY EL ÁRBITRO *** época 24
[juegos]  RONDA 23 cerrada por worker1 (época 24): gana david (+10)
[worker1] recibí partida f56030bd {'felipe': 2} (REENTREGADA)         (22 s después)
[worker2] se perdió la conexión con el broker (AMQPHeartbeatTimeout), me reconecto
          ... docker network connect ...
[worker2] la época vigente es 24 (worker1) y la mía 23. Ya no soy árbitro, llamo a elección
[worker2] *** SOY EL ÁRBITRO *** época 25
```

La cuarta partida quedó retenida en el worker aislado hasta que el broker lo dio por muerto
(heartbeat). Bajamos el heartbeat de 30 a 10 s en `cola.py` para acortar esa espera.
