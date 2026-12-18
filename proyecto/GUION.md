# Guion de la presentación · Evaluación 6 (8 + 3 minutos)

Reparto sugerido: **F** = Felipe, **D** = David. Los dos tienen que poder responder cualquier
pregunta, así que ensayen también con los papeles cambiados. Si falta tiempo, se corta
explicación, **nunca la caída**.

## Mientras presenta el equipo anterior (preparación)

```powershell
cd sd-castro-osorio/proyecto
docker compose down -v                  # tabla y cola limpias
docker compose up -d --build
function c { docker compose exec cliente python cliente.py @args }
c nombres                               # comprobar que están los 5 nombres
```

Dejar abierto:

| Ventana | Qué |
|---|---|
| T1 | Terminal para los comandos |
| T2 | `c ver` (monitor) |
| T3 | `docker compose logs -f --since 1s lobby worker1 worker2 juegos` |
| Navegador | `arquitectura.drawio` en app.diagrams.net y `casos_falla.md` (tabla de predicciones) |

## 1 · Arquitectura (1,5 min) · F

- Mostrar el diagrama. Siete contenedores en `sd_net`, `juegos` es el único con estado (volumen).
- Tres objetos remotos con nombre en nodos distintos: `Lobby` (lobby), `Juegos` (juegos),
  `Arbitro` (workers). Un objeto por referencia: `Partida`, vive en el lobby.
- Qué viaja por valor: la partida terminada (JSON a la cola), la tabla y las fotos de estado.
- T1: `docker compose ps` y `c nombres` → *no hay ninguna dirección en el código, todo por nombre*.

## 2 · Punta a punta (2 min) · D

```powershell
c unir ana                    # Lobby llama a Juegos: objeto a objeto entre nodos (ver log del lobby y de juegos)
c partida david:3 felipe:5
```

Ir diciendo lo que se ve:
1. *Recibí un Proxy, referencia, no copia* y su URI apunta a `@lobby` → **nace**.
2. `anotar` cambia el estado **en el lobby** → **se usa**.
3. `finalizar` → en T3 el lobby publica la partida **por valor** en la cola, un worker la toma,
   `juegos` la aplica → **muere**.
4. La última línea, `unknown object` → prueba de que murió.

```powershell
c rafaga 6                    # en T3: worker1 y worker2 se reparten 3 y 3
```

## 3 · Coordinación (1,5 min) · F

- Qué decide: el cierre de cada **ronda** de 30 s y el bono de 10 al ganador. Si lo hicieran los
  dos workers, el bono se pagaría dos veces. Por eso eligen un árbitro (Bully, gana el id mayor).
- T2 muestra *árbitro worker2, época N*. Esperar a que T3 muestre `RONDA k cerrada por worker2`.
- `c rondas` → historial con quién cerró y con qué época.
- Modo de falla y agregado: la **época** es un token de cerca. `c cerca` → Juegos rechaza un
  cierre con la época anterior. Así, un árbitro que estuvo congelado no puede cerrar.

## 4 · Nuestra caída (2 min) · D (predicción) y F (explicación)

**Primero la predicción, en voz alta:**
> "Vamos a matar a worker2, que es el árbitro, con partidas en la cola. Esperamos que no se
> pierda ninguna partida, que worker1 las procese todas, que en unos 3 segundos worker1 sea el
> árbitro con una época mayor, y que al volver worker2 recupere el puesto."

```powershell
c rafaga 6 ; docker compose kill worker2
```

Observar en T3: `(REENTREGADA)`, `el árbitro worker2 NO RESPONDE`, `SOY EL ÁRBITRO época N+1`.
T2: el árbitro cambia de nodo. Explicar: ack manual + idempotencia por id; Bully.

```powershell
docker compose start worker2       # recuperación: vuelve, gana la elección, worker1 se retira
c tabla                            # nada se perdió ni se duplicó
```

Variante si sobra tiempo: `docker compose pause worker2` / `unpause` (casos_falla.md, caso 2).

## 5 · Caída del profesor (1 min) · los dos

Abrir la tabla de predicciones de `casos_falla.md`. **Decir la predicción antes** de que el
profesor ejecute el comando. Comandos de recuperación: `docker compose start <servicio>`,
`unpause`, `docker network connect sd_net sd_<servicio>`.

## Preguntas tipo y respuestas cortas

1. **¿Qué viaja por valor y qué por referencia, y por qué?**
   `Partida` por referencia: su estado cambia durante el juego y tiene que estar en un solo lugar.
   El resultado al finalizar viaja por valor (JSON) porque ya no cambia, tiene que sobrevivir en
   la cola aunque el lobby caiga, y un objeto remoto no se guarda en una cola. Tabla, ronda y
   `ver()` por valor: son fotos para mostrar.

2. **¿Qué pasa con sus objetos si se reinicia el servidor de nombres?**
   Siguen vivos y atendiendo: los que ya tenían la URI (lobby → juegos, workers, árbitro) siguen
   hablando. Las búsquedas nuevas fallan. `nombres` vuelve vacío y cada nodo se vuelve a registrar
   en ≤ 5 s (`REREGISTRO`). Caso 4.

3. **¿Qué semántica de fallo tiene su reintento?**
   El reintento del lobby (1-2-4 s) es **al menos una vez**; solo se usa en consultas y en `unir`,
   que repetida responde *ya existe*. La cola entrega **al menos una vez** (ack manual), y como
   `Juegos.aplicar` recuerda el id de cada partida (en disco), el efecto en la tabla es **una sola
   vez**. Cerrar ronda también es idempotente por número de ronda.

4. **¿Por qué elección de líder y no exclusión mutua?**
   Porque es una tarea periódica que debe hacer uno solo, no un recurso que muchos usan por
   turnos. Con exclusión mutua cada worker pediría permiso cada segundo para ver si le toca. Y el
   estado ya está serializado en `juegos` con un candado; lo distribuido es quién decide.

5. **¿Qué parte prefiere disponibilidad y cuál consistencia?**
   Disponibilidad: terminar una partida (se acepta aunque `juegos` esté caído, queda en la cola) y
   la cola misma. Consistencia: `juegos` (un solo nodo con estado, si cae no se puede unir ni
   consultar, preferimos error a una tabla vieja) y el cierre de ronda (sin árbitro con época
   vigente no se cierra; preferimos una ronda que se alarga a un bono pagado dos veces).

6. **¿Qué cambiarían para llevarlo a la nube?**
   `restart: always` / Kubernetes con réplicas y sondas de salud (las caídas se reparan solas).
   El árbitro con etcd o el lease de Kubernetes en vez de Bully propio. RabbitMQ administrado (o
   SQS). El estado de `juegos` en una base de datos administrada en vez de un archivo, para tener
   réplicas. Logs, métricas y trazas centralizados. Las partidas abiertas en un almacén compartido
   para que el lobby pueda tener réplicas.

## Antes de dormir (checklist de la clínica)

- [ ] Prueba del clon limpio: `git clone https://github.com/Pewiz/sd-castro-osorio.git C:\tmp\prueba` y `docker compose up -d --build` en `C:\tmp\prueba\proyecto`
- [ ] Imágenes descargadas y build hecho en el computador que se lleva (`rabbitmq:4-management`, `python:3.12-slim`)
- [ ] Ensayo con cronómetro, dos veces
