# semana14, flujos, multicast y pub/sub con RabbitMQ

| Carpeta | Para qué |
|---|---|
| `laboratorio/` | Laboratorio del viernes 27-11 (Guía N°6). Es `semana13/laboratorio` más un topic exchange con eventos del dominio y un flujo continuo con medición de latencia, jitter y pérdidas |

## Entregas

- `laboratorio/` con lo avanzado en `observaciones.md`, **viernes 27-11 antes de las 16.00**.
- Trabajo autónomo, **jueves 03-12 a las 18.00**

| Entrega | Dónde queda |
|---|---|
| `observaciones.md` completo, con las preguntas de cierre | `laboratorio/observaciones.md` |
| Mediciones del flujo | `laboratorio/mediciones/flujo.csv` |
| Captura de Exchanges, `eventos` con sus enlaces | `laboratorio/evidencia_exchange.png` |
| Bitácora del proyecto, con correcciones de la Ev4 | `proyecto/bitacora.md` |

El nombre del equipo se define una sola vez en `laboratorio/.env` (`EQUIPO=castro-osorio`, sin espacios).

Antes de levantar `semana14/`, bajen lo de la semana anterior con
`docker compose --profile herramientas down` dentro de `semana13/laboratorio/`, porque los nombres
de contenedor `sd_rabbitmq`, `sd_nombres`, `sd_servidor` y `sd_cliente` se repiten.
