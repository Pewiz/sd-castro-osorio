# semana15, transacciones distribuidas (2PC y saga)

| Carpeta | Para qué |
|---|---|
| `demo/` | Demo de la clase del jueves 03-12 (`LEEME.md`). Dos bancos y un coordinador que mueven plata con commit en dos fases y con saga |
| `observaciones.md` | Lo que vimos en cada paso de la demo y las preguntas de la clase |

Esta semana no hubo guía de laboratorio, el viernes 04-12 fue la Evaluación 5.

```bash
cd semana15/demo
docker compose up -d banco_a banco_b
docker compose run --rm ver                          # terminal 2, se deja abierta
docker compose run --rm coordinador 2pc --monto 100
```

Los siete pasos están en `demo/LEEME.md`. Para bajar todo, `docker compose --profile herramientas down`.
