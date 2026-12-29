# Contrato con el módulo de IA (k-NN)

El backend pide un factor de analogía al módulo de IA por cada ítem con horas calculadas por
reglas. Envía el ítem y su historial en el pedido. La IA calcula el factor con esos datos.
Este contrato corresponde a `knn-1.1.0`, incorporado en el
[PR #3 del módulo de IA](https://github.com/ucudal/reto-xmas-2026-delmonte-estimation-ai-prediction-core/pull/3).

- Endpoint: `POST /api/v1/factor-analogia`, con cuerpo JSON y sin autenticación.
- En Kubernetes: `http://ai-prediction-core` (puerto 80 del servicio, dirigido al 8002).
- En Docker Compose con el perfil `ia`: `http://ia:8002` desde el backend.

## Pedido

- `item`: ítem a estimar. `tipo_trabajo` es el código compartido del tipo de trabajo (#41).
  Los campos de proceso, cordón y terminación admiten `null` cuando el dato se desconoce.
  La IA ignora los campos que no usa, como `superficie_m2`, `n_cortes` y `metros_soldadura`.
- `complejidad`: ordinal entero en el JSON, también para `historial[].item`. El backend
  convierte `sencillo` a `1`, `intermedio` a `2` y `complejo` a `3`, como quedó implementado
  en el [PR #91](https://github.com/ucudal/reto-xmas-2026-delmonte-backend/pull/91).
- `historial`: lista de candidatos. Cada entrada lleva `item`, `horas_reales` y `horas_reglas`.
  Las dos cantidades son horas-persona del ítem, sin margen. Las horas por reglas salen de la
  estimación retroactiva. El backend selecciona ítems completos de otras obras terminadas.

Cada entrada de `historial` admite tres campos adicionales:

| Campo | Uso en la IA |
| --- | --- |
| `registro_completo` | Booleano. Por defecto `true`. Con `false`, se descarta el ítem. |
| `es_medido` | Booleano. Por defecto `true`. Con `false`, se descarta el ítem. |
| `por_tarea` | Mapa de tarea a `{ "horas_reales": número, "horas_reglas": número }`. |

El backend envía los tres. `registro_completo` es el del ítem (siempre `true`, porque ya filtra por
él). `es_medido` es `false` si alguna hora registrada del ítem es una estimación a posteriori. La
clave de `por_tarea` es `Tarea.nombre` (la tabla `tarea` no tiene código). Las horas reales son la
suma de `registro_horas` de esa tarea y las horas por reglas son las del `detalle_estimacion` de la
retroactiva usada para `horas_reglas`. Solo van las tareas con ambas cantidades mayores que cero.
Si algún registro de horas del ítem no tiene tarea, el ítem va sin `por_tarea` (solo totales).

## Respuesta

| Campo | Significado |
| --- | --- |
| `usa_knn` | Indica si el módulo aplicó k-NN. |
| `factor_analogia` | Multiplicador de las horas por reglas. Si `usa_knn` es `false`, vale `1`. |
| `confianza` | `alta`, `media` o `baja`. Si `usa_knn` es `false`, es `baja`. |
| `comparables` | Cantidad de candidatos válidos después del filtro, antes de elegir vecinos. |
| `version_modelo` | Identificador de versión. Para este contrato, `knn-1.1.0`. |
| `referencias` | Vecinos usados. Incluye `item_historico_id`, `posicion`, `similitud` y `ratio` por vecino. |
| `factor_min`, `factor_max` | Límites del factor devueltos por la IA. Si `usa_knn` es `false`, ambos son `null`. |
| `factores_por_tarea` | Factores calculados por tarea cuando se dispone del desglose. |
| `motivo` | Texto que explica la decisión de la IA, tanto si aplica k-NN como si usa solo reglas. |

Un candidato cuenta en `comparables` si tiene el mismo `tipo_trabajo`, ambas horas son
mayores que cero, `registro_completo` es `true` y `es_medido` es `true`. Con menos de tres
comparables válidos, la IA devuelve `usa_knn: false` y una lista de referencias vacía.

En `knn-1.1.0`, `CONFIGURACIONES` define `k = 3`, un mínimo de tres comparables, ningún
umbral de distancia máxima y un factor de analogía acotado a `[0.5, 2]`. La configuración se
identifica por versión. Para [el issue #16](https://github.com/ucudal/reto-xmas-2026-delmonte-backend/issues/16),
`version_modelo` se guarda como el identificador devuelto cuando se aplica k-NN. El JSON de
respuesta no entrega `k` ni distancia máxima como campos para persistir.

Para cada fila (ítem, tarea, rol), el backend usa `factores_por_tarea[<Tarea.nombre>]` si existe
y, si no, el factor general. Con el factor `f`: `horas_sugeridas = horas_reglas × f × (1 + margen/100)`.
El rango sale de `factor_min` y `factor_max` del mismo origen, con el mismo margen:
`horas_min = horas_reglas × factor_min × (1 + margen/100)` y lo mismo para el máximo. Si vienen en
`null`, escala el rango de las reglas por el factor. El backend sigue enviando el `historial`: la IA
no accede a la base.

## Ejemplo con comparables válidos

Pedido y respuesta de `knn-1.1.0` con cuatro rejas comparables. La IA elige tres vecinos.
Los valores de los campos de catálogo se conservan tal como se enviaron en la prueba.

### Pedido

```json
{
  "item": {
    "id": 1,
    "tipo_trabajo": "Reja",
    "cantidad": 1,
    "ancho_m": 2.5,
    "alto_m": 1.8,
    "peso_kg": 80.0,
    "complejidad": 2,
    "proceso_soldadura": "MIG",
    "terminacion": "pintado",
    "tercerizado": [
      "plegado"
    ],
    "lleva_colocacion": true,
    "caracteristicas": {
      "k": 1
    },
    "proporcion_hueco": 0.0
  },
  "historial": [
    {
      "item": {
        "id": 10,
        "tipo_trabajo": "Reja",
        "cantidad": 1,
        "ancho_m": 2.5,
        "alto_m": 1.8,
        "peso_kg": 70.0,
        "complejidad": 1,
        "proceso_soldadura": "MIG",
        "terminacion": "pintado",
        "tercerizado": [
          "plegado"
        ],
        "lleva_colocacion": true,
        "caracteristicas": {
          "k": 1
        },
        "proporcion_hueco": 0.0
      },
      "horas_reales": 30.0,
      "horas_reglas": 26.0
    },
    {
      "item": {
        "id": 11,
        "tipo_trabajo": "Reja",
        "cantidad": 1,
        "ancho_m": 2.5,
        "alto_m": 1.8,
        "peso_kg": 85.0,
        "complejidad": 2,
        "proceso_soldadura": "MIG",
        "terminacion": "pintado",
        "tercerizado": [
          "plegado"
        ],
        "lleva_colocacion": true,
        "caracteristicas": {
          "k": 1
        },
        "proporcion_hueco": 0.0
      },
      "horas_reales": 40.0,
      "horas_reglas": 33.0
    },
    {
      "item": {
        "id": 12,
        "tipo_trabajo": "Reja",
        "cantidad": 1,
        "ancho_m": 2.5,
        "alto_m": 1.8,
        "peso_kg": 90.0,
        "complejidad": 3,
        "proceso_soldadura": "MIG",
        "terminacion": "pintado",
        "tercerizado": [
          "plegado"
        ],
        "lleva_colocacion": true,
        "caracteristicas": {
          "k": 1
        },
        "proporcion_hueco": 0.0
      },
      "horas_reales": 52.0,
      "horas_reglas": 40.0
    },
    {
      "item": {
        "id": 13,
        "tipo_trabajo": "Reja",
        "cantidad": 1,
        "ancho_m": 2.5,
        "alto_m": 1.8,
        "peso_kg": 78.0,
        "complejidad": 2,
        "proceso_soldadura": "MIG",
        "terminacion": "pintado",
        "tercerizado": [
          "plegado"
        ],
        "lleva_colocacion": true,
        "caracteristicas": {
          "k": 1
        },
        "proporcion_hueco": 0.0
      },
      "horas_reales": 36.0,
      "horas_reglas": 30.0
    }
  ]
}
```

### Respuesta

```json
{
  "usa_knn": true,
  "factor_analogia": 1.2121,
  "factor_min": 1.2,
  "factor_max": 1.3,
  "confianza": "media",
  "comparables": 4,
  "referencias": [
    {
      "item_historico_id": 13,
      "posicion": 1,
      "similitud": 0.9962,
      "ratio": 1.2
    },
    {
      "item_historico_id": 11,
      "posicion": 2,
      "similitud": 0.991,
      "ratio": 1.2121
    },
    {
      "item_historico_id": 12,
      "posicion": 3,
      "similitud": 0.9252,
      "ratio": 1.3
    }
  ],
  "factores_por_tarea": {},
  "motivo": "Corrección con los 3 ítems más parecidos de 4 comparables.",
  "version_modelo": "knn-1.1.0"
}
```

## Ejemplo con historial insuficiente

El mismo ítem se envía con un único candidato válido. La IA mantiene las horas por reglas.

### Pedido

```json
{
  "item": {
    "id": 1,
    "tipo_trabajo": "Reja",
    "cantidad": 1,
    "ancho_m": 2.5,
    "alto_m": 1.8,
    "peso_kg": 80.0,
    "complejidad": 2,
    "proceso_soldadura": "MIG",
    "terminacion": "pintado",
    "tercerizado": [
      "plegado"
    ],
    "lleva_colocacion": true,
    "caracteristicas": {
      "k": 1
    },
    "proporcion_hueco": 0.0
  },
  "historial": [
    {
      "item": {
        "id": 10,
        "tipo_trabajo": "Reja",
        "cantidad": 1,
        "ancho_m": 2.5,
        "alto_m": 1.8,
        "peso_kg": 70.0,
        "complejidad": 1,
        "proceso_soldadura": "MIG",
        "terminacion": "pintado",
        "tercerizado": [
          "plegado"
        ],
        "lleva_colocacion": true,
        "caracteristicas": {
          "k": 1
        },
        "proporcion_hueco": 0.0
      },
      "horas_reales": 30.0,
      "horas_reglas": 26.0
    }
  ]
}
```

### Respuesta

```json
{
  "usa_knn": false,
  "factor_analogia": 1.0,
  "factor_min": null,
  "factor_max": null,
  "confianza": "baja",
  "comparables": 1,
  "referencias": [],
  "factores_por_tarea": {},
  "motivo": "Solo 1 comparables; se necesitan 3 o más. Se usan solo las reglas.",
  "version_modelo": "knn-1.1.0"
}
```

El OK del equipo de IA se registra en
[el issue #28](https://github.com/ucudal/reto-xmas-2026-delmonte-backend/issues/28).
