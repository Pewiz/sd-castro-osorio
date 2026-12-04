# evaluacion05, presentación de servicios cliente-servidor

Equipo Castro - Osorio · Felipe Castro, David Osorio · Viernes 04-12-2026, 14.15

Es el servicio de juegos (tabla de puntajes) de todo el semestre, ahora con las tres piezas del RA2
juntas: **Nginx + 2 FastAPI** (semana 7), **gRPC con deadline** (semana 11) y **RabbitMQ con cola
durable y ack manual** (semanas 13 y 14). No hay tema nuevo, solo se conectan las piezas.

| Carpeta o archivo | Para qué |
|---|---|
| `servicio/` | El sistema completo. Se levanta con `docker compose up -d --build` |
| `arquitectura.drawio` | Diagrama que se proyecta al inicio (se abre en app.diagrams.net) |
| `casos_falla.md` | Cada caída probada: qué esperábamos, qué se vio, por qué y cómo se recupera |
| `mejoras_ev4.md` | Correcciones desde la Evaluación 4 y la medición propia (D5) |

## Levantar en tres comandos

```bash
cd evaluacion05/servicio
docker compose up -d --build
docker compose exec cliente python cliente.py tabla
```

- Swagger por Nginx: http://localhost:8080/docs
- Consola de RabbitMQ: http://localhost:15672 (usuario y clave `guest`)

Antes de levantarlo, bajen cualquier otra semana con `docker compose down` (todas usan la red
`sd_net` y algunas el puerto 8080 o 15672).

## Nodos

| Servicio | Rol | Puerto | Habla con |
|---|---|---|---|
| `cliente` | `cliente.py` y `medir.py`. Solo conoce `http://nginx` | — | nginx (HTTP) |
| `nginx` | Entrada única, reparte por turnos entre api1 y api2 | 80 (publicado 8080) | api1, api2 (HTTP) |
| `api1`, `api2` | FastAPI sin estado. Traduce HTTP a gRPC o a un mensaje en la cola | 8000 | servidor (gRPC), rabbitmq (AMQP) |
| `servidor` | gRPC, **único nodo con estado**. Guarda la tabla en el volumen `datos` | 50051 | — |
| `rabbitmq` | Broker con la cola durable `partidas`. Guarda en el volumen `rabbit` | 5672 (consola 15672 publicada) | — |
| `worker1`, `worker2` | Sacan partidas de la cola y las aplican en el servidor | — | rabbitmq (AMQP), servidor (gRPC) |

## Qué va por gRPC y qué va por la cola (y por qué, con nuestro dominio)

| Operación | Ruta | Por qué |
|---|---|---|
| `GET /jugadores` (ver tabla) | **Síncrona**, REST → gRPC `Tabla` | El jugador quiere ver el marcador ahora. Si el servidor no está, es mejor un error rápido (503) que una respuesta vieja |
| `POST /jugadores` (unir) | **Síncrona**, REST → gRPC `Unir` | El juego necesita saber al tiro si el nombre ya existe (409) |
| `POST /jugadores/{j}/puntos` (anotar) | **Síncrona**, REST → gRPC `Anotar` | Es un punto durante la partida. El jugador espera ver su total al instante (p95 de 21 ms) |
| `POST /partidas` (cerrar una partida) | **Asíncrona**, REST → cola → worker → gRPC `AplicarPartida` | Al terminar una partida el juego manda todas las jugadas juntas. No necesita esperar el resultado y **no se puede perder** aunque el servidor esté caído: queda guardada en la cola y se aplica cuando vuelva |
| `GET /partidas/{tarea}` (resultado) | Síncrona, REST → gRPC `EstadoPartida` | Así el cliente consulta después: `pendiente`, `aplicada` o `rechazada` |

## Archivos de `servicio/`

| Archivo | Qué es | Viene de |
|---|---|---|
| `docker-compose.yml` | Los 8 contenedores, la red `sd_net` y los volúmenes `datos` y `rabbit` | semanas 7, 13 y 14 |
| `nginx.conf` | Balanceo por turnos, `max_fails=1 fail_timeout=10s`, `resolve` para que una réplica que vuelve entre al reparto | semana 7 |
| `api.py` | Puerta REST. Llama a gRPC con `timeout=DEADLINE` (2 s) y publica en la cola con confirmación | semana 7 |
| `proto/juegos.proto` | Contrato gRPC: `Tabla`, `Unir`, `Anotar` y las nuevas `AplicarPartida` y `EstadoPartida` | semana 11 |
| `servidor_grpc.py` | Servidor gRPC con deduplicación siempre activa y estado guardado en disco | semana 11 |
| `dominio.py` | Reglas del negocio, sin red. Igual a la semana 11 más `exportar()` e `importar()` | semana 11 |
| `cola.py` | Conexión a RabbitMQ, publicación persistente con confirmación | semanas 13 y 14 |
| `worker.py` | Consumidor con `prefetch=1` y ack manual. `nack` con reencolar si el servidor no está | semana 13 |
| `cliente.py` | Cliente HTTP (solo biblioteca estándar) | semana 7 |
| `medir.py` | Medición propia de la ruta síncrona y asíncrona | semanas 11 y 12 |
| `mediciones/mediciones.csv` | Resultado de `medir.py` (hora del contenedor, en UTC) | — |

Los stubs `juegos_pb2.py` y `juegos_pb2_grpc.py` se generan solos dentro de la imagen (`Dockerfile`).

## Variables para provocar fallas sin tocar código

| Variable | Defecto | Para qué |
|---|---|---|
| `DEMORA` (servidor) | `0` | Segundos que el servidor espera **después de aplicar** y antes de responder. Con `5` la API corta a los 2 s con 504 |
| `PROCESO` (workers) | `3` | Segundos que el worker "trabaja" la partida antes de aplicarla. Da tiempo de ver `pendiente` |
| `DEMORA_ACK` (workers) | `0` | Segundos entre aplicar y confirmar. Con `6` se puede matar al worker después de aplicar y antes del ack |

En PowerShell: `$env:DEMORA_ACK="6"; docker compose up -d worker1 worker2` y para volver
`$env:DEMORA_ACK="0"; docker compose up -d worker1 worker2`.

## Opcional del enunciado

No hicimos el topic exchange con suscriptor durable en esta entrega (está en `semana14/laboratorio`).
