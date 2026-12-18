# Demos de la semana 16

## Relojes de Lamport (sin Docker)

```bash
python3 lamport.py
```

Muestra dos tablas. En la primera, con los relojes físicos de cada proceso, los
mensajes m3 y m4 "llegan antes de salir". En la segunda, con las reglas de
Lamport, m3 llega en 61 y m4 sale en 69 y llega en 70, como en la figura del
capítulo 6 de Tanenbaum y Van Steen.

Para experimentar, cambien `RITMO` o `MENSAJES` al comienzo del archivo y
vuelvan a correrlo.

## etcd y Raft (opcional, para el nivel destacado)

Tres nodos etcd, el almacén que usa Kubernetes para guardar el estado del
clúster. Eligen líder con Raft y ofrecen candados y elecciones listas para usar.
La primera vez se descarga la imagen, así que necesitan internet.

```bash
cd etcd
docker compose up -d
docker compose exec etcd1 /usr/local/bin/etcdctl --endpoints=etcd1:2379,etcd2:2379,etcd3:2379 endpoint status -w table
```

La columna `IS LEADER` dice quién es el líder y `RAFT TERM` en qué "mandato" va.

1. **Matar al líder.** Si el líder es `etcd2`, ejecuten `docker compose stop etcd2` y repitan el
   `endpoint status` desde un nodo vivo. Habrá error para `etcd2`, otro nodo será líder y el
   `RAFT TERM` subió.
2. **Escribir con dos de tres.** Desde un nodo vivo, por ejemplo
   `docker compose exec etcd1 /usr/local/bin/etcdctl put saludo hola`. Funciona, porque dos de
   tres nodos son mayoría.
3. **Perder la mayoría.** Detengan otro nodo más (no el que usan para escribir) y repitan el `put`.
   Ahora falla por tiempo, porque un nodo solo no es mayoría y Raft prefiere no responder antes
   que arriesgar datos inconsistentes (CP en el teorema CAP). Vuelvan a levantar todo con `docker compose start`.
4. **Candado distribuido.** En una terminal
   `docker compose exec etcd1 /usr/local/bin/etcdctl lock micandado` (lo toma y lo sostiene).
   En otra terminal, lo mismo con `etcd2`. La segunda queda esperando hasta que cierren la
   primera con Ctrl+C.
5. **Elección de líder.** En una terminal
   `docker compose exec etcd1 /usr/local/bin/etcdctl elect miservicio nodoA` y en otra
   `docker compose exec etcd2 /usr/local/bin/etcdctl elect miservicio nodoB`. Solo uno gana. Cierren
   al ganador con Ctrl+C y el otro asume.

Al terminar, `docker compose down -v`.
