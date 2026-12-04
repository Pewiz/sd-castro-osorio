# Mejoras desde la Evaluación 4 y medición propia (D5)

El informe de la Ev4 (`docs/informe/informe.md`, sección 6) y la bitácora (`proyecto/bitacora.md`,
entrada 2) dejaron pendientes concretos. Estos son los que quedaron corregidos y dónde se ven.

> Si la retroalimentación escrita del profesor pidió otra cosa, agréguenla aquí con el archivo
> donde se corrigió.

| # | Qué estaba mal o pendiente en la Ev4 | Qué hicimos | Dónde se ve |
|---|---|---|---|
| 1 | "La persistencia es lo que nos falta para que la garantía sobreviva a una caída del servidor" (informe, sección 6). La tabla volvía a `{david:0, felipe:0}` | El servidor guarda tabla, ids aplicados y partidas **juntos** en `/datos/estado.json` (volumen `datos`), escribiendo un temporal y renombrándolo. Al arrancar lo lee | `servicio/servidor_grpc.py` (`guardar()`, `cargar()`), `servicio/docker-compose.yml` (volumen `datos`), `casos_falla.md` caso 1 |
| 2 | "Por defecto (`DEDUP=0`, `REINTENTOS=0`): *maybe*" (informe, sección 6). La deduplicación había que prenderla a mano | La deduplicación está **siempre activa** y cubre también la ruta asíncrona: la `tarea` de cada partida es su clave. Con ack manual en la cola, el efecto es una sola vez | `servicio/servidor_grpc.py` (`_modificar()`, `AplicarPartida()`), `casos_falla.md` casos 2 y 4 |
| 3 | "Para un marcador web habría que poner un proxy gRPC-Web o una puerta REST como la de la semana 7" (informe, sección 4) | Nginx + api1 + api2 delante de gRPC. El cliente solo habla HTTP | `servicio/api.py`, `servicio/nginx.conf` |
| 4 | El diagrama de la Ev4 mostraba dos despliegues separados que no corrían juntos | Un solo diagrama que coincide con el compose (nodos, red, puertos y protocolos) | `arquitectura.drawio` |

## Medición propia

`servicio/medir.py`, corrido desde el contenedor `cliente`, todo pasando por Nginx. n = 100 para
las rutas cortas y n = 10 para `async_total`. Datos en `servicio/mediciones/mediciones.csv`.

```powershell
docker compose exec cliente python medir.py --n 100 --n-async 10
docker compose cp cliente:/app/mediciones.csv mediciones/mediciones.csv
```

| Medición | Qué mide | n | p50 ms | p95 ms | máx ms |
|---|---|---|---|---|---|
| `sync_tabla` | GET /jugadores → gRPC `Tabla` | 100 | 5,4 | 6,1 | 6,7 |
| `sync_anotar` | POST /jugadores/david/puntos → gRPC `Anotar` | 100 | 17,7 | 21,4 | 24,3 |
| `async_aceptar` | POST /partidas hasta el 202 | 100 | 16,7 | 28,5 | 31,4 |
| `async_total` | POST /partidas hasta que el estado dice `aplicada` | 10 | 3052,9 | 3092,5 | 3642,9 |

**Qué decisiones respalda**

1. **El deadline de 2 s.** La llamada síncrona más lenta tiene p95 de 21,4 ms. 2 s es casi 100
   veces eso: no corta llamadas normales, y sí corta un servidor colgado (caso 6: 504 a los
   2029 ms). Un deadline mucho más corto, por ejemplo 20 ms, cortaría llamadas sanas.
2. **Anotar va por gRPC y cerrar partida por la cola.** Anotar responde en ~18 ms con el total
   nuevo: es instantáneo para un jugador, no vale la pena hacerlo esperar en una cola. Cerrar una
   partida tarda ~3 s en procesarse (`async_total`), pero el juego recibe el 202 en 17 ms
   (`async_aceptar`) y sigue. Además el 202 se recibe aunque el servidor esté caído.
3. **Lo que cuesta guardar en disco.** `sync_anotar` (escribe y hace `fsync`) es ~12 ms más lento
   que `sync_tabla` (solo lee). Es el precio de no perder la tabla, y para un marcador es aceptable.
4. **Cuántos workers.** En una primera corrida medimos `async_total` **después** de encolar 100
   partidas y la última tardó 151 s: 100 partidas × 3 s / 2 workers ≈ 150 s. La cola no pierde
   nada, pero el tiempo de espera crece con la fila. Si en un juego real se cierran más partidas
   por segundo de las que 2 workers aguantan (≈ 0,67 por segundo), hay que agregar workers.
