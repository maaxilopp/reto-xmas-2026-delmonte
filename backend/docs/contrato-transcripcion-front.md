# Coordinación con front: HU78, transcripción Web Speech API

La transcripción se hace en el navegador. El backend recibe JSON y no acepta ni guarda audio.

## Crear un procesamiento

`POST /api/v1/procesamientos` requiere sesión y recibe:

```json
{
  "calculo_id": 12,
  "texto": "Hoy estuvimos 4 horas soldando..."
}
```

`calculo_id` debe ser un entero positivo y `texto` debe tener de 1 a 5000 caracteres. La respuesta
es `201 Created`; incluye `id`, `calculo_id`, `estado: "listo"` y
`resultado: {"transcripcion": "..."}`. Texto vacío o inválido devuelve `422`, cálculo inexistente
`404` y cálculo terminado o rechazado `409`.

## Consultar

- `GET /api/v1/procesamientos/{id}` devuelve el procesamiento y su transcripción.
- `GET /api/v1/procesamientos?calculo_id=12` lista los procesamientos asociados a la obra; cada
  elemento incluye su `resultado.transcripcion`.

Las horas, tareas y roles propuestos a partir del texto corresponden al parser de HU79. El front no
manda horas estructuradas. La oficina revisa la propuesta y solo guarda horas con
`POST /api/v1/procesamientos/{id}/confirmar`.

La Web Speech API funciona en Chrome y Edge y requiere HTTPS para usar el reconocimiento de voz.
