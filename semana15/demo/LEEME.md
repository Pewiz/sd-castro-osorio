# Semana 15, demos del jueves 03-12-2026 (uso del docente)

Dos bancos y un coordinador. `banco_a` tiene la cuenta `ana` con 1000 y `banco_b` tiene la
cuenta `beto` con 500. La suma es 1500 y no debería cambiar nunca.

Antes de la clase, con internet, descargar la imagen con `docker compose pull banco_a`.
No hay nada que construir.

## Preparación

```bash
docker compose up -d banco_a banco_b
docker compose run --rm ver          # terminal 2, se deja abierta toda la demo
```

## Demo A, commit en dos fases

```bash
# 1. caso feliz, ana 900 y beto 600
docker compose run --rm coordinador 2pc --monto 100

# 2. falla 1, un participante vota que no (saldo insuficiente). Nada cambia
docker compose run --rm coordinador 2pc --monto 5000

# 3. falla 2, el coordinador muere con los votos en la mano
docker compose run --rm --name sd_coordinador -e PAUSA=30 coordinador 2pc --monto 100
docker kill sd_coordinador           # terminal 3, durante la pausa
#    en la terminal de ver aparecen BLOQUEADAS ana y beto

# 4. con las cuentas bloqueadas, otra transferencia no puede avanzar
docker compose run --rm coordinador 2pc --monto 50

# 5. el coordinador vuelve, lee su bitácora y resuelve
docker compose run --rm coordinador recuperar
```

## Demo B, saga

```bash
# 6. caso feliz. Durante 6 segundos el total baja a 1400, plata en el aire
docker compose run --rm -e PAUSA=6 coordinador saga --monto 100

# 7. falla, el destino no existe. El paso 1 se compensa y el total vuelve a 1500
docker compose run --rm -e PAUSA=4 coordinador saga --monto 100 --a banco_b:nadie
```

En PowerShell los comandos son iguales, porque las variables van con `-e` dentro del comando.

## Volver al estado inicial

```bash
docker compose restart banco_a banco_b
docker compose run --rm --entrypoint rm coordinador -f /datos/coordinador.log
```

Los bancos guardan todo en memoria, así que el reinicio los deja con los saldos iniciales. La
bitácora se borra desde un contenedor porque en Linux el archivo queda a nombre de root.

## Si un banco no responde

Cuando el coordinador no recibe el acuse de un banco al enviar la decisión o la compensación,
no cierra la transacción. Queda pendiente en la bitácora y `coordinador recuperar` la reenvía
cuando el banco vuelve.

## Limpieza

```bash
docker compose --profile herramientas down
```

## Resultado probado

| Paso | Qué muestra `ver` |
|---|---|
| 1 | ana 900, beto 600, total 1500 |
| 2 | sin cambios |
| 3 | sin cambios, BLOQUEADAS ana y beto |
| 4 | los dos bancos votan NO porque la cuenta está bloqueada |
| 5 | bloqueos liberados, sin cambios en los saldos |
| 6 | total 1400 durante la pausa, después 1500 |
| 7 | total 1400 durante la pausa, después 1500 con los saldos que había antes del paso |

Los scripts se probaron como procesos locales. El compose se validó con `docker compose config`.
