# Delmonte: frontend

Aplicación web "Calculadora de horas": la pantalla que usa la oficina de la herrería para armar los cálculos, ver la estimación de horas, registrar las horas reales de cada obra y mantener los catálogos.

```
Navegador ──► Frontend (nginx, :8080) ──► /api ──► Backend (:8000)
```

## Qué hay en esta carpeta

Esta carpeta tiene la **versión compilada** de la aplicación (React + Vite), no su código fuente. La app la desarrolló el equipo de frontend del reto en un repositorio aparte; acá se incluye ya construida para que el sistema se pueda levantar completo con un solo `docker compose`.

| Archivo        | Contenido                                                                   |
| -------------- | --------------------------------------------------------------------------- |
| `dist/`        | La app compilada: `index.html`, el JavaScript y CSS en `assets/` y las fuentes |
| `nginx.conf`   | Sirve la app y reenvía todo lo que empieza con `/api/` al backend          |
| `Dockerfile`   | Imagen de nginx con la app y la configuración                              |

La app llama a la API con rutas relativas (`/api/v1/...`), así que no hay que configurarle ninguna URL: nginx hace de intermediario.

## Pantallas

- **Login:** cédula y contraseña.
- **Cálculos:** lista con filtros por estado (borrador, en curso, cerrado), fecha, tipo de trabajo y búsqueda; horas estimadas y reales de cada obra. Permite cargar cálculos históricos.
- **Nuevo cálculo:** asistente en cuatro pasos: datos de la obra, ítems, estimación y ajuste, y resumen de horas.
- **Detalle del cálculo:** horas sugeridas, ajustadas y reales por ítem, fotos de la obra y archivos adjuntos.
- **Post obra:** registro de avances de una obra en curso: grabar audio, subir fotos o cargar horas a mano, y comparar las horas estimadas con las reales.
- **Configuración:** personal (categorías de horas), tipos de trabajo, tareas y materiales.

## Cómo levantarla

Desde la raíz del repositorio, junto con el resto del sistema:

```bash
docker compose up -d --build
```

La app queda en http://localhost:8080. Para entrar hace falta un usuario: ver *Cómo correrlo* en el [README principal](../README.md).
