# Contexto del proyecto: Reto Herrería Del Monte (módulo IA / k-NN)

Contexto del cliente, decisiones de diseño y estado del módulo de IA. Fecha de corte: **10/12/2026**.

Convención de este documento: lo marcado **[HECHO]** salió de un documento o de dichos del cliente; **[DECISIÓN]** es algo acordado o implementado; **[SUPUESTO]** es una hipótesis que hay que validar; **[VERIFICAR]** son datos que cité de memoria de un documento y conviene chequear en el original.

---

## 1. El cliente y el problema

**Cliente:** Herrería Del Monte (también "Arq. DelMonte"). Herrería **de obra**: portones, rejas, escaleras, barandas, etc. Rubro artesanal y a medida (a diferencia de la carpintería de aluminio, más estandarizada), aunque hay trabajos y medidas que tienden a repetirse.

**Estructura:** 4 a 6 personas en el taller, 3 en la oficina. Una persona de arquitectura ayuda con los presupuestos. Dibujan en SketchUp o AutoCAD y de ahí sale el metraje de materiales.

**Cómo presupuestan hoy:** un Excel por proyecto con:
- Materiales (barras, planchuelas, chapa, caño, etc.).
- Insumos (electrodos por metro de soldadura, discos de corte, desbaste, pintura, antióxido, etc.).
- Tiempo de ejecución (horas de fabricación, del oficial, del peón que coloca/pule/pinta, traslado).
- Usan un **optimizador de cortes online** (Cutting Optimization Pro), que informa cantidad de cortes y largo total y exporta a Excel.
- Cada proyecto tiene una carpeta con Excel, dibujo y un Word con el presupuesto final.

**Dos modalidades:**
1. Cliente final sin documentación: el cliente va al lugar, toma medidas, vuelve, dibujan y cotizan.
2. Cliente con dibujos (calidad variable, a veces hay que redibujar detalles).

**Problema central [HECHO]:** el cuello de botella es la **presupuestación**, en especial **estimar las horas de mano de obra** de cada proyecto. Hoy las estima el cliente por experiencia. **Le pega bastante bien**, pero le lleva mucho trabajo y depende de él. Se busca una herramienta interna que estime las horas y permita **delegar** esa tarea en la persona que cotiza materiales.

**Qué pidió el cliente [HECHO]:**
- Transparencia: saber por qué se estima cierta carga horaria (al menos al principio).
- Algo práctico y de poca fricción. Imaginó entrenar un modelo con fotos de instalaciones y audios.
- Poder delegar la cotización de horas.
- Margen de error aceptable: **5 a 10 %** del tiempo estimado (puede ser ambicioso para un trabajo artesanal; validarlo con él).
- Registro post obra desde el celular (foto o video corto, audio con tiempo, cantidad de gente y duración).
- Cotización desde la computadora.
- Datos estadísticos de sus peones (pregunta abierta).

**Material histórico:** fotos y documentación de proyectos anteriores. Dice llevar control de materiales y tiempos (estimados y usados). El historial está en Excel, Word, dibujos y un **cuaderno de taller** (manuscrito, aún sin transcribir).

---

## 2. Segunda reunión con el cliente (notas)

### Tipologías
- Cada tipología tiene especificidades que influyen en las horas. Ej.: los **portones basculantes** llevan una base del mecanismo que otras tipologías no tienen.
- El cliente quedó en pasar la lista de categorías y subcategorías (después la entregó: ver sección 3).
- **Escaleras:** lo que más varía son las **barandas**, que pueden llevar tanto tiempo como la escalera en sí. Varían sobre todo en materiales.

### Proceso y datos que influyen en las horas
- Proceso fijo: **corte → armado (soldadura) → pulido → terminación**. Algunos materiales se perforan; las varillas se enderezan.
- Terminación: fondo antióxido o pintura, por lo general.
- **Metros de soldadura:** los saca de AutoCAD, así que es un dato factible de usar.
- Soldadura: usa **arco eléctrico y MIG** y toma **el mismo tiempo para ambas** (TIG no lo mencionó).
- **Corte:** se asocia al peso del material; también cantidad de piezas y peso.
- **Pulido y terminaciones** las hace el **peón**. El pulido está directamente relacionado con la soldadura.
- **Pintura:** se fija en la **superficie a pintar**, que saca del Excel (cantidad de piezas de cada tipo).
- **Herrajes:** cantidad y tipo influyen; ~**30 a 40 min por cerradura**.
- **Plegado de chapa, curvado y cilindrado:** a veces se hacen en el taller (plegadora), a veces se tercerizan. El cliente los suma como **adicional al costo final**, así que **no hay que modelarlos**.

### Instalación
- Varía más por la **mano de obra** que por el entorno.
- Parámetros que influyen: **tiempo de traslado** y **peso** (determina cuánta gente hace falta).

### Complejidad
- Se determina según la **cantidad de uniones y soldaduras**.

### Registro post obra
- Hoy: se saca **una foto** de registro (de ahí surgió la idea de pasarla a una IA para estimar horas).
- Lo suele hacer su **hermano**. No necesita roles distintos de privacidad.
- Está abierto a cambiar su sistema si le facilita el trabajo.
- El **audio** post obra lo pensó como forma de **alimentar el banco de datos** para mejorar el cálculo.

---

## 3. Clasificación de tipologías (PDF y Excel del cliente)

**Fuente:** `Tipologias_de_proyecto.pdf` y `Tipologias_de_proyecto.xlsx`. **Leer el Excel directamente**, tiene mucho más detalle que lo resumido acá.

### Del PDF [HECHO]
- **Portones:** movimiento (batiente, corredizo, basculante); cantidad de hojas; tipo de hoja (reja, ciega, celosía, francesa); herrajes (de movimiento, de cierre, de maniobra). Componentes: marco, borde de hoja, panel de hoja. Insumos: soldadura, electrodos, tornillería, discos, fletes.
- **Rejas fijas.**
- **Escaleras:** cantidad de tramos (ramas), de descansos, tipo de escalones, tipo de vigas zancas.
- **Barandas:** horizontales o inclinadas; tipo de panel (divisiones horizontales o verticales).
- **Aleros:** recto o curvo.
- **Cerramientos de jardín:** compuestos por reja fija, puerta reja, portones, alero, columna.
- **Mesas, pérgolas, chimeneas, parrillas, frentes de parrillero.**
- **Puertas** (1 o 2 hojas): batiente o corrediza; tipo de hoja: reja, ciega (chapa simple o doble), celosía (tipo subestación), francesa (con vidrio).
- Procesos con mano de obra: corte, enderezado, soldadura/armado, colocación de herrajes, pulido de soldaduras, terminaciones superficiales.

### Del Excel [VERIFICAR contra el archivo]
- Cada tipología tiene un **bloque común** de variables (ancho, alto, cantidad, proceso y cobertura de soldadura, terminación, tercerizadas, colocación, complejidad) y **bloques propios**.
- Columna **"¿Mueve las horas?"** (Sí / Poco / No), **"Cómo entra al modelo"** (tamaño base, multiplica, suma por unidad, derivada, solo colocación, no entra) y **"Etapas que afecta"** (corte, armado, pulido, pintura, colocación).
- La columna **"¿Validado?"** estaba vacía: todo lo propuesto está **sin validar por el cliente**.
- Está pensado sobre todo para el **sistema experto**; para el k-NN hay que elegir las variables que identifican qué trabajos son comparables.
- Hay variables **derivadas** (barrotes = ancho ÷ separación, parantes = largo ÷ separación).
- Aparecen tipologías en los proyectos que no están en la lista del cliente (regueras, rejillas, bancos, paños fijos).
- Los **cerramientos de jardín no tienen horas propias**: se estiman por elemento (la unidad de trabajo es el **ítem**).
- Tipos de trabajo: **16** (las 15 tipologías del Excel más "varios").

---

## 4. Informe de investigación y documento entregable del equipo IA

### Informe de investigación (Reto V, Equipo IA) [VERIFICAR detalles en el docx]
Evaluó 6 enfoques (A a F). Al equipo le tocó **A (reglas de tiempo por tarea / sistema experto)**. Datos de ese informe:
- El Excel de metraje existente ya da kg, metros por perfil y chapas, no hace falta sacarlos de planos.
- Los registros de horas son heterogéneos (unidades distintas, etapas faltantes, horas por equipo vs por persona, horas estimadas mezcladas con medidas, obras "sin pintar").
- Caso MVD Shopping (escaleras): colocación pesa ~46 % de las horas; el experto iba de 0,59 a 0,91 del real.
- Cuaderno con casos como 4 portones basculantes de ~75 h y registros de equipo ("2 personas, 36 h").
- Curva de aprendizaje de ~90 % al repetir unidades.
- El DWG no pudo abrirse con las herramientas disponibles.
- Los modelos multimodales fallan en planos técnicos (AECV-Bench: exactitud 0,40 a 0,55 contando puertas y ventanas).
- Se propuso FastAPI y un endpoint tipo `POST /cuaderno/digitalizar` para OCR del cuaderno.

### Documento entregable "Entrega informe del módulo de IA" (Dic 2026)

**Definición del problema:** estimar horas de mano de obra por pieza sin depender solo del dueño. Entradas disponibles: (1) dibujo y Excel de materiales (el peso se calcula desde los perfiles), (2) el optimizador de cortes (cantidad de cortes y largo total, exporta a Excel), (3) la experiencia del dueño, (4) el cuaderno de taller con horas reales. Salida: **horas estimadas por pieza** (rango o nivel de confianza: "por definir").

**Integración en el flujo:** antes de la obra se estiman las horas de cada pieza. Después de la obra se registran horas reales **por etapa** (corte, soldadura, pulido, pintado, montaje) junto con las estimadas; sirve para medir el error por etapa y suma al historial. Cada obra registrada mejora las estimaciones futuras. El registro debe ser simple, funcional y escalable.

**Alternativas y decisión:**

| Alternativa | Decisión | Motivo |
|---|---|---|
| Sistema experto (reglas del dueño) | **Elegida** | Funciona desde el día 1, sin datos; explicable. No aprende sola. |
| k vecinos más cercanos (k-NN) | **Elegida** | Aprende de las obras registradas con los trabajos más parecidos. Sola no funciona sin datos. |
| Regresión paramétrica | Más adelante | Necesita decenas de trabajos registrados. |
| ML no lineal (random forest, gradient boosting) | Descartada | Necesita más de 100 proyectos, con al menos 5 por categoría. |
| LLM como estimador | Descartada para calcular | Su resultado no se basa en horas reales de la herrería, no es determinista, puede sonar convincente aunque esté mal, tiene costo. Puede servir de apoyo. |
| Visión por computadora sobre fotos y planos | Descartada | Necesita miles de ejemplos; las horas dependen de cosas que no se ven (soldadura, espesor, terminación). Las fotos solo se usan como registro. |

**Recomendación (MVP): sistema experto + k-NN.** Flujo del documento:
1. Para un proyecto nuevo, hallar sus k vecinos más cercanos (distancia euclidiana).
2. a) Si no hay suficientes vecinos: solo sistema experto. b) Si los hay: estimar con el experto; correr el experto sobre los k vecinos; calcular el desvío (real ÷ experto) de cada vecino; tomar la **mediana** de los factores; multiplicar la estimación experta por esa mediana.

---

## 5. Plan del equipo IA (8/12/2026, @Juan Diego Jacques)

### Qué cambió
- El equipo IA hace **solo el core k-NN**, en el repo `reto-xmas-2026-delmonte-estimation-ai-prediction-core`. El core determinista (reglas de tiempo) lo hace **backend**.
- El sistema devuelve **horas, no pesos** (fuera valor hora y costos).
- **16 tipos de trabajo.** Más tipos permiten comparar mejor.
- **k-NN compara ítems del mismo tipo y se activa con 3 comparables o más.**
- **Post obra en la web con audio**, sin WhatsApp ni bot.

### Qué hace el core IA
Corrige las horas de las reglas mirando cómo les fue a las reglas en obras parecidas ya terminadas. Si en esas obras se quedaron un 15 % cortas, devuelve factor 1,15 y el backend multiplica. Pasos por ítem:
1. Toma del historial los ítems del mismo tipo, de cálculos realizados.
2. Con menos de 3, no corrige: factor 1 y confianza baja.
3. Mide la distancia con las variables que mueven horas: medidas, peso, uniones, cantidad, soldadura, terminación, complejidad y las características del tipo.
4. Se queda con los 3 más cercanos.
5. Ratio de cada vecino = horas reales ÷ horas por reglas.
6. Factor = **mediana** de los ratios, con **topes 0,5 a 2**.
7. Devuelve factor, confianza y vecinos con similitud y ratio (para que la pantalla muestre en qué se basa, **HU12**).

Resuelve **HU10** (estimar con k-NN), **HU11** (activarse solo con historial suficiente) y la parte k-NN de **HU12**.

### Contrato con backend (propuesta del plan)
`POST /api/v1/factor-analogia`, una llamada por ítem, después de calcular las reglas. **El core no lee la base**: recibe todo en el pedido (función pura, testeable, clean architecture).

Pedido:
```json
{
  "item": {"id": 57, "tipo_trabajo": "porton", "cantidad": 1, "ancho_m": 3.5, "alto_m": 2.0, "...": "resto de campos de ITEM"},
  "historial": [
    {"item": {"id": 12, "tipo_trabajo": "porton", "...": "..."}, "horas_reales": 31.5, "horas_reglas": 26.0}
  ]
}
```
Respuesta del plan:
```json
{"usa_knn": true, "factor_analogia": 1.15, "confianza": "media", "comparables": 5,
 "referencias": [{"item_historico_id": 12, "posicion": 1, "similitud": 0.82, "ratio": 1.21}]}
```
Con menos de 3 comparables: `usa_knn: false`, factor 1, confianza baja, sin referencias. El backend multiplica, guarda en `DETALLE_ESTIMACION` y guarda las referencias en `REFERENCIA`. Si prefieren que el core lea la base, la lógica no cambia.

### Lo que el equipo IA le pasa a backend
Carpeta `delmonte_ia` (con tests): `modelos.py` (cálculo, ítem, regla, registro de horas y detalle con nombres del MER), `reglas.py` (lee y evalúa condiciones como `tipo_trabajo=porton; proceso_soldadura=mig`), `cargar.py` (carga y valida historial desde CSV, **HU05**), `catalogos/` (tipos de trabajo, tareas con rubro, roles, parámetros), `Delmonte_MER_propuesta.drawio`. El paquete k-NN se hizo en forma independiente y se adaptó después a esas clases.

Cambios al MER propuestos en el plan: (1) sacar costos, `total_horas` derivado; (2) `caracteristicas` JSONB en ITEM (movimiento y cantidad_hojas pasan ahí); (3) peso_kg, metros_perfil, cantidad_barras, m2_chapa, cant_herrajes dejan de ser derivados; (4) `es_medido` en REGISTRO_HORAS y `version_reglas` en ESTIMACION; (5) `condicion` de REGLA_TIEMPO con formato fijo.

### Lo que necesita de backend
- Que acepten el contrato o propongan cambios.
- Que al cargar un cálculo histórico (HU05) **le corran las reglas y guarden el resultado**. Sin `horas_reglas` de obras viejas no hay ratio y el k-NN no corrige nada.
- Que el endpoint del core quede en el **Docker Compose, puerto 8002**.

### Plan día por día
| Día | Qué | Listo cuando |
|---|---|---|
| Mar 8/12 | Pasar a backend plan, contrato y `delmonte_ia`. Decidir quién transcribe el cuaderno | Backend aceptó o propuso cambios |
| Mié 9/12 | Lógica del k-NN (distancia, vecinos, factor, confianza), tests con dataset ficticio; empezar a pasar cuaderno y 3 proyectos a CSV | Tests en verde; un ítem ficticio devuelve factor y vecinos |
| **Jue 10/12** | **Endpoint FastAPI `/factor-analogia` en el repo, con Docker. Integración con backend** | Backend llama al core y recibe la respuesta |
| Vie 11/12 | Lo que necesite la pantalla de estimación para mostrar vecinos (HU12). Prueba de punta a punta | Se ve una estimación con sus vecinos en la web |
| Sáb 12/12 | Cargar historial real. Primera medición de error: reglas solas vs reglas + k-NN | Tabla de error con datos reales |
| Dom 13 y Lun 14/12 | Ayudar con transcripción de audio (HU16) si backend lo necesita; si no, ajustar el k-NN con datos reales | Lo que se acuerde |
| Mar 15/12 | Pruebas integradas, README del core, demo (un caso con k-NN activo y uno sin) | Demo ensayada |
| Mié 16/12 | Demo y entrega | Entregado |

**Hoy (10/12) es el día de integración.** El endpoint de `api.py` está escrito pero **no probado**.

### Reparto sugerido (cuatro frentes, nombres a definir por el equipo)
Integración (contrato, endpoint, Docker); lógica del k-NN; datos (pasar cuaderno y los 3 proyectos MVD Shopping, Benito Lamas, San Lúcar a CSV y revisarlos con `cargar`); medición y demo. Frente de datos: el más manual y el que más pesa (sin historial cargado, el k-NN nunca se activa).

### Riesgos y decisiones abiertas del plan
- **Pocos datos:** con 3 proyectos y el cuaderno sin transcribir casi ningún tipo tendrá 3 comparables. La demo necesita un caso con k-NN activo: se arma con el dataset ficticio, **marcado como ficticio**.
- **Reglas gruesas:** los minutos por unión están pendientes de preguntar al cliente; las primeras reglas salen del cuaderno (por m², por escalón, por unidad).
- **Ratios viejos:** si cambian las reglas, los ratios del historial dejan de valer → `version_reglas` y recalcular las horas por reglas del historial.
- Abiertas: ¿backend acepta recibir el historial en el pedido o prefiere que el core lea la base? ¿quién carga las reglas iniciales (HU04)? ¿el equipo IA ayuda con la transcripción de audio (HU16)? ¿factor por ítem completo (MVP) o por rubro más adelante? Preguntar al cliente cuántas obras tiene en el cuaderno y cómo pasa de pesos a horas.

---

## 6. Modelo de datos (MER de backend)

### MER v2 original (notación Chen)
Entidades principales:
- **USUARIO** (id, nombre, email, password_hash, activo).
- **CALCULO** (id, nombre, referencia, fecha, estado, origen, distancia_km, creado_en, total_mano_obra derivado). Creado por un usuario; compuesto por ítems; adjunta archivos; tiene estimaciones.
- **ARCHIVO** (id, tipo, storage_key, nombre_original, mime, tamano_bytes, subido_en) y **PROCESAMIENTO** (id, tipo, estado, resultado, error, creado_en, terminado_en).
- **ITEM** (nro_item, nombre, cantidad, subtipo, movimiento, cantidad_hojas, ancho_m, alto_m, complejidad, proceso_soldadura, tipo_cordon, terminacion, tercerizado, lleva_colocacion, altura_colocacion_m, anclajes, uniones; derivados: peso_kg, metros_perfil, cantidad_barras, m2_chapa, superficie_m2, cant_herrajes). Clasificado por **TIPO_TRABAJO**; relación N:M con **MATERIAL** (con `cantidad`).
- **MATERIAL** (id, nombre, familia, subfamilia, unidad, peso_kg_m, largo_barra_m, actualizado_en), **TAREA** (id, nombre, rubro), **ROL** (id, nombre, valor_hora), **REGLA_TIEMPO** (id, operacion, se_cuenta_por, condicion, preparacion_min, min_oficial, min_peon, min_medio_oficial, activa; define una tarea), **PARAMETRO** (clave, valor).
- **REGISTRO_HORAS** (entidad débil de ITEM: nro_registro, fecha_trabajo, horas, fuente, registrado_en; de una tarea y un rol; tarea nula = horas sin separar).
- **ESTIMACION** (id, fecha, margen_aplicado) de un cálculo, compuesta por **DETALLE_ESTIMACION** (horas_reglas, factor_analogia, horas_sugeridas, horas_ajustadas, motivo_ajuste, confianza, valor_hora_snapshot, costo_snapshot), que es de un ítem, una tarea y un rol.
- **REFERENCIA** (similitud, ratio, posicion): relación entre un ítem estimado y los ítems históricos usados como vecinos.

### Cambios que backend aplicó tras el pedido del equipo IA
1. **Sin costos.** Se van valor_hora, valor_hora_snapshot, costo_snapshot y total_mano_obra; entra `total_horas` (derivado), con desglose por rol (ej.: "96 h: 60 de oficial y 36 de peón").
2. **ITEM:** `caracteristicas` (JSON) con las preguntas propias de cada tipo (ej. escalera: `{"escalones": 18, "descansos": 1, "tipo_zanca": "pnc"}`); `movimiento` y `cantidad_hojas` pasan ahí. `peso_kg`, `metros_perfil`, `cantidad_barras`, `m2_chapa` y `cant_herrajes` pasan a **guardarse** (obras viejas sin lista de materiales también los tienen y no cambian si se actualiza el catálogo). `metros_soldadura` y `n_cortes`, **opcionales**. `registro_completo` marca si se registraron todas las etapas (una obra "sin pintar" no la usa el k-NN).
3. **ESTIMACION:** `version_reglas`, `version_modelo`, `es_definitiva`, `tipo` (**original** o **retroactiva**). La original definitiva sirve para mostrarle el desvío al cliente al cerrar. La **retroactiva, calculada con las reglas de hoy, es la que usa el k-NN**. Ejemplo: portón estimado en 20 h con reglas v1, llevó 25 h (desvío 25 %); con reglas v2 da 23 h, el k-NN usa 25 ÷ 23 = **1,09**.
4. **DETALLE_ESTIMACION:** `horas_min`, `horas_max`, `metodo` (ej.: "Armado, oficial: 12 h (entre 10 y 14), con reglas y k-NN").
5. **REGISTRO_HORAS:** `es_medido` (anotado en el cuaderno = sí; sacado de pesos del presupuesto = no).
6. **Valores cerrados:** `proceso_soldadura`, `tipo_cordon`, `terminacion`, `tercerizado` y las características solo aceptan valores de una lista (no existen "Corredizo" y "corrediza", solo `corredizo`). La `condicion` de REGLA_TIEMPO tiene formato evaluable por código (ej.: `tipo_trabajo=porton; proceso_soldadura=mig|tig`).

**Descartado por backend por ahora:** REFERENCIA por tarea y rol (muchas obras viejas solo tienen total); `cantidad_personas` (todo se registra en **horas-persona**); `largo_corte_m` (el tiempo depende de cuántos cortes hay, no del largo); `k` y `distancia_max` como columnas (quedan registrados con la `version_modelo`).

### Consecuencias para el k-NN
- Se trabaja con **total de horas por ítem** (un factor por ítem, aplicado a todas las filas del detalle). Versión por etapa: mejora futura.
- El factor de cada vecino sale de **horas reales ÷ estimación retroactiva**.
- Un vecino es elegible si: mismo tipo de trabajo, `registro_completo`, horas `es_medido`, y tiene estimación retroactiva con la **versión de reglas vigente**.
- Todo en **horas-persona**: quien registra (audio) convierte "2 personas × 6 h" a 12 h.
- El core debe llevar su propio **registro de configuraciones** por `version_modelo` (k, distancia máxima, pesos, variables), porque backend no guarda esos parámetros.
- Preguntas aún sin respuesta enviadas a backend: qué significa `origen` en CALCULO (¿modalidad o fuente del dato?), qué indica `tercerizado` (¿qué tarea?), y si `medio oficial` es un rol más en ROL y en el registro.

---

## 7. El algoritmo implementado (paquete `delmonte_knn`)

Hecho **independiente de `delmonte_ia`**. Solo biblioteca estándar. Estructura:

```
delmonte_knn/
├── __init__.py
├── knn.py          # algoritmo (función pura)
├── api.py          # endpoint FastAPI (NO PROBADO)
├── evaluar.py      # evaluación leave-one-out
├── sinteticos.py   # historial ficticio
└── tests/
    ├── __init__.py
    └── test_knn.py # 24 tests (unittest), todos pasan
```

### Uso
```python
from delmonte_knn.knn import estimar_factor, Config

resultado = estimar_factor(item, historial, Config())
```
- `item`: dict con campos de ITEM (incluye `caracteristicas`). Obligatorio `tipo_trabajo`.
- `historial`: lista de `{item, horas_reales, horas_reglas, registro_completo?, es_medido?}` (los dos flags opcionales, por defecto "sí").
- Importante: `horas_reglas` del historial debe ser el **cálculo retroactivo con las reglas vigentes**.

### Cómo funciona por dentro
1. **Elegibilidad:** mismo `tipo_trabajo`; no es el mismo ítem (importante para evaluar); `registro_completo` y `es_medido` no en "no"; horas reales y de reglas > 0 (evita dividir por cero); cobertura suficiente.
2. **Distancia tipo Gower** (variables mixtas y faltantes): promedio ponderado de las variables con valor en **ambos** ítems. Categórica: 0 si igual, 1 si no. Numérica: diferencia relativa `|a−b| / max(a,b)`. Complejidad (escala 1 a 3): `|a−b| / 2`. Las claves de `caracteristicas` se aplanan como `caracteristicas.<clave>` con peso por defecto 1,0. **Similitud = 1 − distancia.** Elegida en vez de `StandardScaler` + euclidiana porque con 3 a 10 ítems por tipo las medias y desvíos son inestables y esta maneja faltantes y categorías sin one-hot.
3. **Cobertura mínima 0,5:** las variables comparadas deben representar ≥ 50 % del peso de las del ítem nuevo.
4. **Activación:** con menos de `min_comparables` (3) → `usa_knn: false`, factor 1, confianza baja, `factor_min/max` en `null` (poner el valor de las reglas daría falsa certeza), con `motivo`.
5. **Vecinos:** ordena por distancia (desempate por id, reproducible) y toma los **k = 3** más cercanos.
6. **Factor:** ratio = reales ÷ reglas por vecino; factor = **mediana**, acotada a **[0,5; 2]**. `factor_min` y `factor_max` = mínimo y máximo de los ratios (acotados), sirven para `horas_min/horas_max`.
7. **Confianza:** *alta* si ≥ 5 comparables, similitud media ≥ 0,75 y dispersión ≤ 20 %; *media* si similitud media ≥ 0,60 y dispersión ≤ 50 %; *baja* en el resto. Dispersión = `(factor_max − factor_min) / factor`. Todos los umbrales están en `Config` (son un punto de partida).

Pesos iniciales (en `PESOS_POR_DEFECTO`, **suposición a afinar con datos reales**): peso_kg 2, uniones 2, metros_soldadura 2, ancho_m 1,5, alto_m 1,5, complejidad 1,5, lleva_colocacion 1,5, cantidad 1, n_cortes 1, superficie_m2 1, cant_herrajes 1, proceso_soldadura 1, tipo_cordon 1, terminacion 1, tercerizado 1, metros_perfil 0,5, cantidad_barras 0,5, m2_chapa 0,5, altura_colocacion_m 0,5, anclajes 0,5. Los derivados del metraje pesan poco porque están correlacionados con el peso.

### Salida
```json
{
  "usa_knn": true,
  "factor_analogia": 1.0593,
  "factor_min": 1.0173,
  "factor_max": 1.0623,
  "confianza": "alta",
  "comparables": 39,
  "referencias": [
    {"item_historico_id": 40, "posicion": 1, "similitud": 0.9248, "ratio": 1.0623}
  ],
  "motivo": "Corrección con los 3 ítems más parecidos de 39 comparables.",
  "version_modelo": "knn-1.0.0"
}
```
Campos **agregados respecto al contrato del plan** (hay que acordarlos con backend): `factor_min`, `factor_max`, `version_modelo`, `motivo`, y los flags opcionales `registro_completo`/`es_medido` en el historial.

### Cómo se conecta con backend
Backend calcula `horas_reglas` del ítem → arma el pedido (ítem + historial del mismo tipo, de cálculos realizados, con `horas_reglas` **retroactivas** y los flags) → llama al core → recibe factor → guarda en `DETALLE_ESTIMACION`: `horas_reglas × factor` (se asume que va a `horas_sugeridas`; `horas_ajustadas` sería la corrección del cotizador, **[SUPUESTO] confirmar**), `horas_min/max = horas_reglas × factor_min/max`, `metodo` según `usa_knn`, `version_modelo` y las `referencias` a `REFERENCIA`. Frontend muestra la estimación y los vecinos (HU12).

### `api.py`
FastAPI + pydantic. Modelos con `extra="allow"` (el ITEM aún puede cambiar). `POST /api/v1/factor-analogia` y `GET /salud`. Correr: `uvicorn delmonte_knn.api:app --port 8002`. **Nunca se ejecutó** (el sandbox no tenía FastAPI ni red). Primera tarea: instalar `fastapi uvicorn httpx`, probarlo con `TestClient` y agregar un test.

### Evaluación (`evaluar.py`)
**Leave-one-out:** para cada ítem, se lo saca, se estima con los demás y se compara con lo real. Métrica: **MAPE** (error porcentual medio). Reporta error sobre todos los ítems y solo donde el k-NN actuó (no mezclar). Con 40 portones y 20 escaleras **ficticios** (con sesgo sistemático del experto por tipo): MAPE reglas 12,33 % → con k-NN 8,44 %; k = 5 y 7 dieron 8,66 % y 8,60 %. Solo prueba que el mecanismo corrige un sesgo existente, **no dice nada del rendimiento real**.

### Cómo correrlo
Desde la carpeta que **contiene** `delmonte_knn/` (la carpeta no puede tener espacios; en el equipo estaba como "Knn claudie" y hay que renombrarla):
```
python -m unittest discover -s delmonte_knn/tests -t .
python -m delmonte_knn.evaluar
```
Errores típicos: `No module named 'delmonte_knn'` (se ejecutó desde la carpeta equivocada); `attempted relative import...` (se corrió un archivo directo en vez de `python -m`).

---

## 8. Decisiones de diseño y puntos a revisar

- **[SUPUESTO] Variables de similitud:** para el k-NN importan las variables que identifican qué trabajos son comparables, no todas las del experto. La idea: dos tipologías son "cercanas" para el algoritmo si el experto se equivoca de forma parecida en ambas (el factor de una sirve para la otra). Pregunta útil para el cliente: *"¿en qué tipologías tus estimaciones suelen errar en el mismo sentido?"*
- **Cercanía entre categorías:** con categorías 0/1 todas están a igual distancia. Alternativas discutidas: separar en atributos (tipología, movimiento, tipo de hoja, cada uno con peso) ← **lo implementado**; tabla manual de distancias validada con el cliente; aprender las cercanías con muchos datos (embeddings / metric learning, para el futuro).
- **k = 3 con min_comparables = 3:** con exactamente 3 comparables se usan todos, sin selección real. Considerar k = 5 cuando haya más historial.
- **Sin distancia máxima por defecto:** el plan no la prevé, así que el k-NN puede activarse con 3 vecinos lejanos. `distancia_maxima` existe como parámetro (apagado); decidir cuando haya datos reales.
- **Fuga de datos / evaluación optimista:** si las reglas iniciales (HU04) se calibran con el mismo cuaderno que luego es el historial, el error se ve mejor de lo real y el k-NN tiene poco que corregir. Medir con obras que no se usaron para armar las reglas, y coordinar con quien arma las reglas qué datos usa cada uno.
- **Pocos comparables con 16 tipos:** casi ningún tipo llegará a 3. Mejora futura: si un tipo no alcanza, comparar con tipos de la misma familia (aberturas con hoja, circulación, etc.).
- **Factor por ítem total:** si las reglas fallan distinto en taller que en colocación, el factor promedia ambos. Versión por rubro/etapa para después (alineado con backend, que descartó REFERENCIA por tarea).
- **Alcance mezclado:** si la estimación incluye colocación pero el registro de un vecino solo tiene taller, el factor sale distorsionado. `registro_completo` ayuda; revisar con casos reales.
- **Variables opcionales con muchos vacíos** (`metros_soldadura`, `n_cortes`): el algoritmo las ignora cuando falta en alguno de los dos ítems, pero hay que mirar qué tanta cobertura hay en los datos reales.
- **Recalcular retroactivas** al cambiar las reglas es una dependencia entre equipos (backend / equipo de reglas).
- **Margen de error del cliente (5 a 10 %):** el benchmark real es el **error histórico del cliente** (estimación original definitiva vs real). Hay que igualarlo o mejorarlo.

---

## 9. Tareas pendientes (lista priorizada)

**Urgente (hoy, 10/12 — integración):**
- [ ] Instalar dependencias y **probar `api.py`** (FastAPI + TestClient); agregar test del endpoint.
- [ ] Adaptar la entrada/salida a las clases de `delmonte_ia` (`modelos.py`) si el repo ya las usa; ubicar el paquete en el repo `reto-xmas-2026-delmonte-estimation-ai-prediction-core`.
- [ ] Agregar el servicio al **Docker Compose en el puerto 8002**.
- [ ] Acordar con backend: campos nuevos de la respuesta (`factor_min`, `factor_max`, `version_modelo`, `motivo`); flags del historial; que `horas_reglas` del historial sea retroactiva; mapeo a `DETALLE_ESTIMACION`.

**Siguiente:**
- [ ] Confirmar con backend el **catálogo de valores cerrados** y las **claves del JSON `caracteristicas`** por tipología; valores de `metodo` (propuesta: `reglas` y `reglas_knn`).
- [ ] Política para `metros_soldadura` / `n_cortes` vacíos (hoy se ignoran si faltan en alguno de los dos).
- [ ] Registro de configuraciones por `version_modelo`.
- [ ] Datos: pasar el cuaderno y los 3 proyectos (MVD Shopping, Benito Lamas, San Lúcar) a CSV y validarlos con `cargar.py`.
- [ ] Primera medición real (sáb 12/12): reglas solas vs reglas + k-NN con `evaluar_loo`; comparar contra el error original del cliente.
- [ ] Afinar `k`, pesos, cobertura y distancia máxima con datos reales.
- [ ] README del core y demo (un caso con k-NN activo, marcado como ficticio si hace falta, y uno sin).
- [ ] Más adelante: factor por etapa/rubro; fallback por familia de tipos.

**Preguntas abiertas** (al cliente o al equipo): tipologías no listadas (regueras, rejillas, bancos, paños fijos); si "cantidad de hojas" puede ser mayor que 2 en portones; en qué tipologías el experto se equivoca en el mismo sentido; cuántas obras hay en el cuaderno y cómo pasa de pesos a horas; fecha y cantidad de proyectos digitalizados; los minutos por unión; quién carga las reglas iniciales (HU04); quién transcribe el cuaderno; si el equipo IA ayuda con HU16 (transcripción de audio).

---

## 10. Marco conceptual

- **Sistema experto (basado en reglas):** reglas escritas por un humano (ej.: `horas_soldadura = 0,15 h/m × metros`). Determinista y explicable. No aprende. En Python alcanza con una tabla de parámetros más una función; no hace falta Prolog/CLIPS (lenguajes históricos de sistemas expertos) porque las reglas son sobre todo aritmética.
- **Calibración:** ajustar los parámetros de las reglas con datos históricos (mínimos cuadrados). Se acerca a una regresión; es el puente entre reglas y aprendizaje.
- **k-NN / razonamiento por casos:** no aprende una fórmula; busca los casos más parecidos y los usa. Muy transparente (se muestran los proyectos), funciona con pocos datos, depende de cómo se defina "parecido", no extrapola.
- **Esta solución híbrida:** las reglas dan el número desde el día 1; el k-NN solo **corrige el sesgo de las reglas** mirando obras parecidas, por eso funciona con pocos datos.
- **Normalizar** variables (para que los kg no pesen más que la cantidad de hojas por tener números más grandes); **one-hot** (una columna 0/1 por categoría); **Gower** (distancia para variables mixtas con faltantes).
- **Evaluación:** MAPE; **leave-one-out** (esconder cada proyecto y estimarlo con los demás); comparar siempre contra un baseline (las reglas solas y el error del cliente).
- **LLM:** malo para cálculos numéricos precisos, bueno para extraer datos estructurados de textos (Word, notas), convertir audio a texto (Whisper) y extraerlo a campos, y redactar explicaciones. En este proyecto el LLM no calcula horas.
- **Visión por computadora:** extrae información de imágenes. Estimar horas desde una foto está mal planteado porque lo que determina las horas (tipo y metros de soldadura, espesor, terminación, repeticiones) no se ve en la imagen. Sí sirve para OCR del cuaderno, describir trabajos, buscar fotos parecidas (embeddings) y documentar. Leer planos: mejor parsear CAD/PDF vectorial que usar visión; los metros de soldadura casi nunca están dibujados.
- **Datos para metrar desde planos:** el metraje ya lo hace el Excel; lo que el Excel no trae (metros de soldadura) el cliente lo saca de AutoCAD. Leer planos automáticamente queda como línea futura.
- **Post obra:** el audio (en la web, no WhatsApp) se pasa a texto y luego a campos (horas, personas, tarea); siempre con pantalla de confirmación por errores de transcripción. Las horas se guardan en horas-persona.


---

## 11. Actualización 11/12/2026: factor por tarea

- **Problema:** con un solo factor por ítem, si las reglas aciertan en dos tareas y fallan en una, el factor corrige las tres por igual. Las tareas que estaban bien quedan mal y la que fallaba queda corta.
- **Decisión:** factor **por tarea** cuando al menos `min_comparables` (3) vecinos registraron esa tarea por separado, y factor **del ítem** como respaldo para las demás. Versión `knn-1.1.0`.
- **Contrato:**
  - Cada entrada del historial puede traer `por_tarea: {tarea: {horas_reales, horas_reglas}}`, sumando los roles.
  - La respuesta agrega `factores_por_tarea`. El backend usa el factor de la tarea si está, y si no, `factor_analogia`.
- **Registros incompletos:** una tarea registrada sirve aunque la obra tenga `registro_completo: false`. El total de esa obra no sirve, porque está corto.
- **Resultado con datos ficticios** (leave-one-out, `npm run evaluar`):
  - En el error por tarea, el factor del ítem empeora el reparto respecto a las reglas solas (17,6 % contra 15,6 %). El factor por tarea lo mejora (15,1 %).
  - En el total, los dos quedan parecidos (9,0 % y 9,3 %, contra 9,9 % de las reglas solas).
  - Los datos son ficticios: prueban el mecanismo, no el rendimiento real.
- **Pendiente:** factor por rol. Por ahora, la tarea suma todos los roles.
