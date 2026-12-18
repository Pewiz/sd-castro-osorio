# Bitácora del proyecto integrador

Una entrada por semana, la más reciente arriba. Cada entrada se sube a más tardar el jueves siguiente a las 18.00.

---

## Entrada 5, semanas 16 y 17, integración final (17-12-2026)

**Presentes** Felipe Castro, David Osorio

**Qué decidimos**
- El proyecto se arma como el diseño de referencia de la clínica, con nuestro dominio:
  `cliente → lobby (Lobby, Partida) → juegos (Juegos)`, y las partidas terminadas por la cola a
  `worker1` y `worker2`. Cada nodo tiene su script (`juegos.py`, `lobby.py`, `worker.py`).
- `Partida` se mueve del nodo servidor al nodo `lobby`. `Lobby` llama a `Juegos` para unir
  jugadores y validar una partida: es la llamada objeto a objeto entre nodos (requisito 2).
- `Partida.finalizar()` publica el resultado **por valor** (`{id, jugadas}`) en la cola y recién
  ahí la partida muere. Si la cola no está, la partida sigue viva y se puede volver a finalizar.
- Coordinación: **elección de líder (Bully) entre los workers**. El árbitro cierra cada ronda de
  30 s y da un bono de 10 a quien más sumó en ella. Agregados: **token de cerca** (época que
  `Juegos` entrega, guarda en disco y exige en `cerrar_ronda`) y **regreso del líder caído**.
- `Juegos` guarda todo su estado (tabla, rondas, ids aplicados, época) en el volumen `datos`
  antes de responder, igual que el servidor gRPC de la Evaluación 5.
- Ninguna dirección en el código: Pyro5 toma `PYRO_HOST` y `PYRO_NS_HOST` del compose, y cada
  nodo se vuelve a registrar en `nombres` cada 5 s.
- Se eliminan `publicador.py` (las partidas ahora las publica la `Partida`) y
  `topologia_colas.drawio` (lo reemplaza `arquitectura.drawio`, que coincide con el compose).
- `procesador` con `replicas: 2` pasa a ser `worker1` y `worker2` explícitos, para poder matar
  uno por nombre (`docker compose kill worker1`) y darles `MI_ID` distinto para la elección.

**Por qué lo decidimos y qué alternativa descartamos**
- Elección de líder y no exclusión mutua: cerrar la ronda es una tarea periódica de uno solo, no
  un recurso que muchos usan por turnos. Con el coordinador de exclusión mutua del laboratorio,
  cada worker pediría el permiso cada segundo solo para ver si le toca. Además el estado ya está
  serializado en `juegos` con un candado, así que un candado distribuido sobre la tabla no
  protegería nada nuevo (sería "una copia del laboratorio").
- La ronda la mide `juegos` con su propio reloj, no el árbitro. Así un árbitro nuevo sigue la
  misma ronda y no dependemos de que los relojes de los workers coincidan (semana 16, relojes).
- La época la entrega `juegos` y no el árbitro, porque `juegos` es quien tiene que rechazar al
  árbitro viejo (el recurso revisa el token, como el `recurso.py` del laboratorio con `CERCA=1`).
- Descartamos `PYRONAME:` dentro de los objetos: cada llamada buscaría de nuevo en `nombres` y
  se caería todo con él. `Remoto` (en `comun.py`) recuerda la URI y solo vuelve a preguntar si
  la llamada falla. Un proxy por llamada evita el error *not the owner of this proxy*.
- Descartamos guardar las partidas abiertas en disco: una partida no finalizada no prometió nada,
  y así el lobby no tiene estado que recuperar.

**Qué hicimos**
- `dominio.py` como clase `Marcador` (tabla, partidas todo o nada, rondas, exportar e importar).
- `juegos.py`, `lobby.py`, `arbitro.py`, `comun.py`, y `worker.py`, `cliente.py` reescritos.
- `docker-compose.yml` con 7 contenedores y volúmenes `datos` y `rabbit`.
- Ocho caídas probadas con predicción y salida real en `casos_falla.md`.
- `README.md`, `arquitectura.drawio` (por niveles, como el de la Evaluación 5, con su PNG), `GUION.md` y `ALCANCE.md` al día.

**Problemas encontrados y cómo los abordamos**
- Cada búsqueda en `nombres` tardaba 2,1 s. `locate_ns()` sin host prueba primero un broadcast
  UDP (3 x 0,7 s) y nuestro servidor de nombres corre con `-x`. Se usa `broadcast=False`.
- Al matar al árbitro, el otro tardaba 8 s en reemplazarlo: el nombre del contenedor muerto
  tardaba en dar "no existe" en el DNS de Docker y el timeout de Pyro5 no cubre la resolución.
  Con `dns_opt: [timeout:1, attempts:1]` y `PYRO_PREFER_IP_VERSION=4` bajó a 2 s.
- Al partir, el árbitro pedía dos épocas: el bucle de rondas veía "soy árbitro sin época" mientras
  la proclamación todavía la estaba pidiendo. Ahora primero se pide la época y después se declara.
- Al partir los dos workers a la vez, `worker2` se proclamaba dos veces (la ELECCION de `worker1`
  llegaba justo al terminar la suya). Si ya es árbitro con época, solo repite el anuncio.
- Un árbitro congelado (`docker compose pause`) que despertaba casi nunca alcanzaba a mandar un
  cierre con época vieja, así que el rechazo no se veía. El árbitro ahora compara su época con la
  vigente cada segundo y `c cerca` muestra el rechazo de `Juegos` de forma determinista.
- Con la red cortada (`docker network disconnect`), una partida quedaba retenida en el worker
  aislado hasta el timeout de heartbeat. Lo bajamos de 30 a 10 s.

**Próximo paso y responsable**

| Tarea | Responsable | Para cuándo |
|---|---|---|
| Prueba del clon limpio y build en el computador que se lleva | David Osorio | 15-12 noche |
| Ensayo del guion con cronómetro, dos veces | Equipo | 15-12 noche |

---

## Entrada 4, semana 15 y Evaluación 5 (04-12-2026)

**Presentes** Felipe Castro, David Osorio

**Qué decidimos**
- Para la Evaluación 5 armamos el servicio completo en `evaluacion05/servicio/`: Nginx con dos
  FastAPI sin estado, un servidor gRPC (el único con estado) con deadline de 2 s, y la cola
  durable `partidas` con dos workers.
- Qué va síncrono y qué por la cola: ver la tabla, unir y anotar van por gRPC, porque el jugador
  espera la respuesta al tiro. Cerrar una partida va por la cola, porque el juego no necesita
  esperar y la partida no se puede perder aunque el servidor esté caído.
- El servidor guarda tabla, ids aplicados y partidas en `/datos/estado.json` (volumen `datos`), en
  una sola escritura y **antes** de responder. Escribe un temporal y lo renombra.
- La deduplicación queda **siempre** activa. Con la Ev4 había que prenderla a mano (`DEDUP=0`).
- Para nuestro dominio elegimos "avanzar y reparar" (estilo saga) y no "detenerse para no
  equivocarse" (2PC). El cierre de una partida escribe en dos lugares (aplicar en el servidor y
  ack en RabbitMQ), y lo resolvemos con un consumidor idempotente en vez de una transacción
  distribuida.

**Por qué lo decidimos y qué alternativa descartamos**
- Deadline de 2 s: medimos `sync_anotar` con p95 de 21,4 ms. 2 s no corta llamadas sanas y sí
  corta un servidor colgado (504 a los 2029 ms). Descartamos un deadline muy corto, como 20 ms,
  porque cortaría llamadas normales.
- Persistencia: era lo que el informe de la Ev4 dejó pendiente ("la persistencia es lo que nos
  falta"). Sin ella, la tabla volvía a `{david: 0, felipe: 0}` tras cada caída.
- Descartamos 2PC para el puntaje. En la demo de la semana 15, con el coordinador muerto, las
  cuentas quedaron bloqueadas 16 s y no se podía mover nada. En un juego es peor que nadie pueda
  jugar a que un puntaje se vea unos segundos atrasado. Para un banco sí elegiríamos 2PC.
- Descartamos hacer el ack antes de aplicar: si el worker cae entre los dos pasos, la partida se
  pierde. Con ack después de aplicar, la reentrega llega al otro worker y el servidor la reconoce
  por su `tarea`.

**Qué hicimos**
- Semana 15: demo de 2PC y saga en `semana15/demo/` con las 7 predicciones en
  `semana15/observaciones.md` (acertamos las 7).
- Evaluación 5: `evaluacion05/servicio/` (8 contenedores), `arquitectura.drawio` y su PNG,
  `casos_falla.md` con 8 caídas probadas y `mejoras_ev4.md` con la medición propia
  (`medir.py`, n = 100).

**Problemas encontrados y cómo los abordamos**
- El worker moría cuando RabbitMQ caía con él conectado: el error de DNS (`socket.gaierror`) no es
  un error de pika. Se agregó `OSError` al `except` en `cola.py` y `worker.py`.
- Con RabbitMQ caído, el 503 tardaba unos 4 s, porque el nombre `rabbitmq` deja de existir en el
  DNS de Docker y la resolución tarda en fallar. Quedó como error controlado.
- Un timeout no dice si la operación se hizo (semántica *maybe*, caso 6): el servidor aplicó el
  cambio, pero la API respondió 504. Como la API genera un id nuevo por petición, un reintento del
  cliente sería otra operación. Queda pendiente que el id lo genere el cliente.
- Nginx es punto único de falla (caso 5). No lo resolvimos.
- Todo esto quedó en `evaluacion05/`. `proyecto/` siguió igual que en la semana 13.

**Próximo paso y responsable**

| Tarea | Responsable | Para cuándo |
|---|---|---|
| Llevar a `proyecto/` la persistencia y la deduplicación de la Ev5 | Equipo | 17-12 |
| Que el id de cada operación se genere una sola vez y se reuse en los reintentos | Equipo | 17-12 |
| Segunda clase de objeto remoto en otro nodo que llame a `Juegos` | Equipo | 17-12 |
| Mecanismo de coordinación (laboratorio de la semana 16) | Equipo | 11-12 |

---

## Entrada 3, semana 14 (27-11-2026)

**Presentes** Felipe Castro, David Osorio

**Qué decidimos**
- Los eventos del juego se nombran `juegos.<accion>.<jugador>` (por ejemplo
  `juegos.anotar.david`) y se publican en el topic exchange `eventos`.
- Tres suscriptores de prueba: `auditoria` con `#` y cola **durable**; `marcador` con
  `juegos.anotar.*` y `david` con `juegos.*.david`, los dos con cola temporal.
- En nuestro dominio, cada jugada es un **mensaje** (cada una importa) y la tabla en pantalla es un
  **flujo** (solo importa la más nueva). Por eso las jugadas siguen por una cola durable con ack
  manual, y la tabla se consulta directo, sin cola.
- No integramos el topic exchange al proyecto ni a la Ev5. El proyecto necesita repartir trabajo
  entre workers (cola), no avisar a varios interesados.

**Por qué lo decidimos y qué alternativa descartamos**
- La auditoría tiene que ser durable: en el paso 3, con los suscriptores apagados, `auditoria`
  recibió los 3 eventos al volver y `marcador` (temporal) perdió sus 2. Es la diferencia entre
  comunicación persistente y transiente (Tanenbaum, cap. 4).
- Para la tabla en pantalla preferimos datos frescos a datos completos. Con el monitor pausado 5 s y
  `FRESCURA_MS=500` se botaron 92 lecturas viejas, pero el p95 bajó de 3709,9 ms a 2,4 ms. Una
  tabla de hace 5 s no le sirve a nadie.
- Descartamos que el publicador conozca a sus consumidores: con pub/sub, un consumidor nuevo solo
  se suscribe a sus claves y el publicador no cambia.

**Qué hicimos**
- Laboratorio en `semana14/laboratorio/` (Guía N°6), a partir de la carpeta de la semana 13: topic
  exchange con eventos del dominio y un flujo continuo de 20 lecturas por segundo durante 30 s.
- `semana14/laboratorio/observaciones.md` con los cinco pasos. Acertamos las 12 predicciones de
  quién recibe cada evento. Mediciones del flujo en `mediciones/flujo.csv` (línea base: 600
  recibidas, 0 perdidas, p95 de 2,1 ms).

**Problemas encontrados y cómo los abordamos**
- A nuestro `cola.py` le faltaban funciones que usa la guía (`leer()`, `env_bool()` y
  `nombre_nodo()`). Las agregamos.
- Un evento publicado cuando nadie estaba suscrito se perdió sin aviso. `evento.py` lo detecta
  publicando con `mandatory=True`: el broker devuelve los mensajes que no puede enrutar.
- Con el límite de frescura, la latencia máxima casi no bajó (5126 a 5113 ms). El límite solo bota
  lecturas que siguen en la cola, y una ya la tenía el monitor cuando se pausó.
- Los pendientes de la entrada 2 (persistencia, segunda clase remota, `ALCANCE.md`) no avanzaron
  en `proyecto/` esta semana. La persistencia se hizo para la Ev5 (entrada 4).

**Próximo paso y responsable**

| Tarea | Responsable | Para cuándo |
|---|---|---|
| Servicio completo de la Evaluación 5 (Nginx, gRPC, cola y workers) | Equipo | 04-12 |
| Guardar la tabla y los ids aplicados en disco | Equipo | 04-12 |
| Entregar `observaciones.md` de la semana 14 | Equipo | 03-12 |

---

## Entrada 2, semana 13 (27-11-2026)

**Presentes** Felipe Castro, David Osorio

**Qué decidimos**
- Las jugadas que cambian estado (`UNIR`, `ANOTAR`) entran al proyecto por una cola durable de
  RabbitMQ (`operaciones`). El juego las publica y sigue, y dos procesadores sin estado las aplican
  en el servidor real llamando a `Juegos.aplicar()` por Pyro5.
- Las consultas (`tabla`) y las partidas (`Partida`) siguen siendo llamadas directas por Pyro5.
- Cada mensaje lleva un `id_solicitud` y el **servidor** recuerda los ids aplicados, así una
  reentrega no suma dos veces (ack manual + idempotencia).
- Ack recién después de que el servidor responde. Si el servidor no está, `nack` con reencolar.
  Si el dominio rechaza la jugada, `reject` sin reencolar.
- `REREGISTRO=5` por defecto en el servidor, por la falla del servidor de nombres de la semana 12.

**Por qué lo decidimos y qué alternativa descartamos**
- La cola desacopla al juego del servidor en el tiempo: en la prueba, con el servidor detenido, las
  3 jugadas esperaron en la cola y se aplicaron al volver. Con la llamada directa de la semana 12
  esas jugadas se habrían perdido con un `CommunicationError`.
- Descartamos `auto_ack`. En el laboratorio perdimos 4 de 12 mensajes al matar una réplica
  (at-most-once). Con ack manual no se perdió ninguno.
- Descartamos deduplicar en el procesador. Son réplicas sin estado y la reentrega puede llegar a
  la otra réplica, así que la memoria de ids tiene que estar donde vive el estado, en el servidor.
- Descartamos pasar `TABLA` por la cola, porque quien publica no recibe respuesta.
- Dejamos 2 procesadores y no más: el análisis de speedup mostró que pasados los núcleos físicos
  más réplicas no ayudan, y aquí el cuello de botella es el único servidor.

**Qué hicimos**
- Laboratorio completo en `semana13/laboratorio/` (broker, cola durable, reentrega, `auto_ack`,
  master-worker de 1 a 4 workers y gráfico de speedup).
- `semana13/laboratorio/analisis_speedup.md` con dos experimentos propios (1 a 12 workers y 4 a
  4000 trozos) y tres causas con evidencia: núcleos físicos compartidos, comunicación por trozo y
  desbalance.
- Cola integrada en `proyecto/` (`publicador.py`, `procesador.py`, `Juegos.aplicar()`,
  `docker-compose.yml`) y la topología en `proyecto/topologia_colas.drawio`.
- Tres pruebas del proyecto, descritas en `proyecto/README.md`: camino normal, procesador muerto
  entre aplicar y confirmar (la reentrega no duplicó, `felipe` quedó en 4 y no en 5) y servidor
  caído (ninguna jugada perdida).

**Problemas encontrados y cómo los abordamos**
- `docker compose build` no reconstruye los servicios con `profiles`, y el master siguió con el
  código viejo. Se resuelve con `docker compose --profile herramientas build`, y quedó anotado en
  los README.
- El procesador partía antes de que RabbitMQ aceptara conexiones AMQP, aunque el healthcheck ya
  decía `healthy`. `conectar()` reintenta hasta 30 veces y el procesador se conecta solo.
- Con el servidor caído, cada intento demora unos 8 s en fallar (resolver el nombre `servidor`)
  más los 2 s de espera. Funciona, pero hace lenta la recuperación.
- Al volver el servidor, la tabla parte de cero porque vive en memoria. Las jugadas en cola no
  se pierden, pero el estado anterior sí.

**Próximo paso y responsable**

| Tarea | Responsable | Para cuándo |
|---|---|---|
| Guardar la tabla y los ids aplicados fuera de la memoria del servidor (archivo o base de datos) | Equipo | 04-12 |
| Segunda clase de objeto remoto en otro nodo que llame a `Juegos` (requisito 2 del enunciado) | Equipo | 04-12 |
| Completar y subir `ALCANCE.md` con lo aprobado en clase | Equipo | 04-12 |
| Mecanismo de coordinación (semana 16) | Equipo | 11-12 |

---

## Entrada 1, semana 12 (13-11-2026)

**Presentes** Felipe Castro, David Osorio

**Qué decidimos**
- El proyecto sigue con el dominio de todo el semestre, la tabla de puntajes de un juego
  multijugador, y el mismo `dominio.py` de la semana 11 sin cambios. Solo cambia cómo se expone:
  de funciones sueltas (JSON-RPC, gRPC) a **objetos remotos** de Pyro5.
- Dos clases. `Juegos` es el objeto de entrada: tiene nombre en el servidor de nombres
  (`sd.castro-osorio.juegos`), delega `tabla`, `unir` y `anotar` en el dominio y fabrica
  partidas. `Partida` es el objeto con estado (el jugador y los puntos de la partida en curso).
- `Partida` viaja **por referencia** y tiene ciclo de vida explícito: nace en
  `Juegos.abrir_partida()`, que la registra en el daemon; se usa con `sumar()` y `ver()`; y muere
  en `finalizar()` (aplica los puntos a la tabla) o en `cancelar()`, que la sacan del daemon.
- `Juegos` en modo de instancia `single`. La tabla no vive en la instancia, vive en `dominio.py`.
- El cliente busca el objeto por nombre (`PYRONAME:`), nunca por dirección. El daemon se anuncia
  como `servidor` (`SERVIDOR_HOST`) y no como `localhost`.

**Por qué lo decidimos y qué alternativa descartamos**
- `Partida` por referencia y no por valor: los puntos de la partida tienen que estar en un solo
  lugar mientras se juega. Lo probamos con `POR_VALOR=1`: sin registrar en el daemon, Pyro5 intenta
  mandar la partida serializada y el cliente la rechaza con
  `unsupported serialized class: objetos.Partida`.
- `single` y no `session` para `Juegos`: el objeto de entrada no guarda nada de cada cliente. En
  `session` cada proxy recibe su propia instancia (lo vimos con `quien_soy()`, instancia 1 y 2).
  Eso solo serviría para guardar estado por cliente, y ese estado se pierde cuando se cierra el
  proxy. La tabla da lo mismo en los dos modos porque vive en el módulo `dominio.py`.
- La partida aplica los puntos a la tabla recién al finalizar y no en cada `sumar()`. Así una
  partida cancelada no toca la tabla.
- Descartamos que `Partida` tuviera nombre propio en el servidor de nombres. Solo la usa quien la
  abrió, y basta con la URI que le devuelve `abrir_partida()`.

**Qué hicimos**
- Taller completo en `semana12/laboratorio/`: `objetos.py` (`Juegos` y `Partida`),
  `servidor_pyro.py`, `cliente_pyro.py` y `docker-compose.yml` con `nombres`, `servidor` y
  `cliente` en `sd_net`.
- `semana12/laboratorio/observaciones.md` con los cinco pasos: URI y sus partes, operaciones
  expuestas, paso por referencia, modos de instancia y falla en tres tiempos.
- Copiamos a `proyecto/` el enunciado y las plantillas de `ALCANCE.md` y `bitacora.md`. El código
  del laboratorio pasó a `proyecto/` en la semana 13, como base del proyecto.

**Problemas encontrados y cómo los abordamos**
- Al matar el `servidor` se perdió todo: `ana` con sus 10 puntos y la partida de `david` con 5.
  Al volver, la tabla era `{'david': 0, 'felipe': 0}` y la partida respondía `unknown object`
  (referencia colgante). La tabla y las partidas viven en la memoria del proceso. Queda como
  pendiente guardar el estado fuera de la memoria.
- Al matar y levantar `nombres`, los clientes que ya tenían el proxy siguieron funcionando, pero un
  cliente nuevo recibía `unknown name`: el servidor de nombres vuelve vacío. Solo funcionó otra vez
  después de reiniciar el servidor, y eso borró la tabla. Se resolvió con `REREGISTRO`: con
  `REREGISTRO=5` el servidor se vuelve a registrar solo y no hay que reiniciarlo.
- Las excepciones del dominio (`ErrorDominio`, `ErrorParametros`) no llegaban al cliente con su
  nombre, porque Pyro5 solo sabe reconstruir las de Python. Se registran en el cliente con
  `register_dict_to_class`.
- Con el servidor muerto, el servidor de nombres todavía entregaba la URI vieja y el cliente
  fallaba con `cannot connect to ('servidor', 9100)`. El servidor de nombres no sabe si el objeto
  sigue vivo.

**Próximo paso y responsable**

| Tarea | Responsable | Para cuándo |
|---|---|---|
| Terminar los pasos 4 y 5 de `observaciones.md` (modos de instancia y falla) | David Osorio | 19-11 |
| Dejar `REREGISTRO` activado por defecto en el proyecto | Equipo | 26-11 |
| Integrar la cola de mensajes al proyecto (semana 13) | Equipo | 26-11 |
| Guardar la tabla fuera de la memoria del servidor | Equipo | por definir |
