# Laboratorio N°7 · Observaciones (semana 16)

Equipo
Integrantes

## Paso 1 y 2 · Con coordinador y sin exclusión mutua

| Corrida | SIN_LOCK | CERCA | CONGELAR_EN | Valor final | Esperado | Rechazadas | Arriendos vencidos |
|---|---|---|---|---|---|---|---|
| 1 · con coordinador | 0 | 0 | 0 |  | 60 |  |  |
| 2 · sin exclusión mutua | 1 | 0 | 0 |  | 60 |  |  |

Por qué en la corrida 2 se pierden actualizaciones, en sus palabras y con una línea del log de `recurso` que lo muestre.

>

En qué se parece y en qué se diferencia de la carrera entre hilos de la semana 6.

>

## Paso 3 · Fallas en la exclusión mutua

| Corrida | SIN_LOCK | CERCA | CONGELAR_EN | Valor final | Esperado | Rechazadas | Arriendos vencidos |
|---|---|---|---|---|---|---|---|
| 3 · congelado sin cerca | 0 | 0 | 5 |  | 60 |  |  |
| 4 · congelado con cerca | 0 | 1 | 5 |  | 60 |  |  |

Predicción antes de la corrida 3 (qué creían que iba a pasar).

>

Qué pasó realmente. Peguen las líneas de `worker_1` y de `recurso` que lo muestran.

```
```

Caída del coordinador. Predicción, segundos que el sistema estuvo detenido y qué vieron los workers.

>

¿Por qué el token siguió creciendo después de reiniciar el coordinador? ¿Qué pasaría si partiera de nuevo en 1?

>

## Paso 4 · Elección de líder (Bully)

Predicción. Quién es líder al partir, quién después de matar `nodo3` y qué pasa cuando `nodo3` vuelve.

>

Segundos sin líder que midió `cliente_lider.py`

Líneas del log que muestran la elección (de `nodo1` o `nodo2`)

```
```

¿Qué pasa si además matan `nodo2` y queda solo `nodo1`? ¿Y si matan `nombres`?

>

## Paso 5 · Integración en el proyecto

Mecanismo elegido (exclusión mutua centralizada o elección de líder) y por qué.

>

Qué recurso u operación de su dominio protege, o qué hace el líder que no puede hacer más de un nodo a la vez.

>

Falla que mostrarán en la Evaluación 6, qué esperan ver y cómo se recupera el sistema.

>
