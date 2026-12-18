# Alcance del proyecto integrador

**Equipo** Castro - Osorio
**Integrantes** Felipe Castro, David Osorio
**Dominio** Juegos multijugador (tabla de puntajes por rondas)

## 1. Qué problema resuelve la aplicación

Los jugadores se unen al juego, juegan partidas de uno o varios jugadores y sus puntos se suman a
una tabla común. El juego va por rondas: al cerrar cada ronda, quien más sumó en ella recibe un
bono. Ninguna partida terminada se pierde ni se cuenta dos veces aunque se caiga un nodo.

## 2. Objetos remotos

| Clase | Nodo donde vive | ¿Tiene estado propio? | Métodos principales |
|---|---|---|---|
| `Juegos` | `juegos` | Sí: tabla, rondas, ids aplicados, época (en disco) | `tabla`, `unir`, `faltantes`, `aplicar`, `ronda`, `historial`, `nueva_epoca`, `cerrar_ronda` |
| `Lobby` | `lobby` | No (solo la lista de partidas vivas) | `unir`, `abrir_partida`, `partidas_vivas` |
| `Partida` | `lobby` | Sí: puntos de la partida en curso | `anotar`, `ver`, `finalizar`, `cancelar` |
| `Arbitro` | `worker1`, `worker2` | Sí: quién es el árbitro y su época | `ping`, `eleccion`, `coordinador`, `estado` |

Objeto que viaja por referencia y su ciclo de vida: **`Partida`**. Nace en `Lobby.abrir_partida()`,
que la registra en el daemon del lobby y la devuelve como proxy. El cliente la usa con `anotar()` y
`ver()`; su estado está en el lobby. Muere en `finalizar()` (publica el resultado por valor en la
cola y se saca del daemon) o en `cancelar()`. Una llamada posterior responde `unknown object`.

## 3. Nodos

| Nodo (servicio de compose) | Rol | Se comunica con |
|---|---|---|
| `nombres` | Servidor de nombres | todos |
| `lobby` | Entrada para jugar, fábrica de partidas | `juegos`, `rabbitmq` |
| `juegos` | Marcador, único nodo con estado | — (lo llaman lobby, workers y cliente) |
| `rabbitmq` | Cola durable `partidas` | `lobby`, workers |
| `worker1`, `worker2` | Aplican las partidas; eligen árbitro | `rabbitmq`, `juegos`, entre ellos |
| `cliente` | Línea de comandos del jugador | `lobby`, `juegos` |

## 4. Cola y coordinación

Qué trabajo se reparte por cola entre workers: las **partidas terminadas**. El jugador no espera
a que se sumen a la tabla, y la partida no se pierde si el marcador está caído.

Qué decisión necesita coordinación: el **cierre de cada ronda** y la entrega del bono, que debe
hacerlo un solo nodo. Elección de líder (Bully) entre los workers, con token de cerca (época) que
`Juegos` verifica.

## 5. Falla que demostramos el 18-12

Cae el árbitro (`docker compose kill worker2`) con partidas en la cola. El jugador no nota nada:
`worker1` procesa todas las partidas (la que `worker2` tenía en la mano se reentrega y se aplica
una vez) y en unos 3 s es el nuevo árbitro, así que las rondas siguen cerrándose. Al volver,
`worker2` recupera el puesto. Las demás caídas están en `casos_falla.md`.

## 6. Fuera de alcance

- Interfaz gráfica o web: el cliente es de línea de comandos.
- Réplicas de `juegos` o del `lobby`: son un solo nodo cada uno.
- Guardar las partidas abiertas: si cae el lobby, se pierden (no prometieron nada todavía).
- Autenticación de jugadores.

## 7. Riesgos

| Riesgo | Qué haremos si ocurre |
|---|---|
| El computador del laboratorio no descarga las imágenes | Build hecho el día antes en el notebook que se lleva |
| Choque de nombres de contenedor con otra semana | `docker compose down` en la otra carpeta antes de levantar |
| `juegos` es punto único de falla | Está documentado (caso 3): las partidas terminadas esperan en la cola y el estado vuelve del disco |

---

**Aprobación docente**

Fecha                Aprobado / Aprobado con cambios / Rehacer

Observaciones
