# Coordinación con front: administración de usuarios

Todos los endpoints usan el prefijo `/api/v1/usuarios` y requieren una sesión de un administrador.
Un usuario autenticado sin permisos recibe `403`; sin token válido recibe `401`.

## Listar usuarios

`GET /api/v1/usuarios?page=1&size=20`

Devuelve usuarios ordenados por id. `page` empieza en 1 y `size` admite de 1 a 100.

```json
{
  "items": [
    {
      "id": 8,
      "nombre": "Ana Pérez",
      "cedula": "12345672",
      "activo": true,
      "es_admin": false
    }
  ],
  "total": 1,
  "page": 1,
  "size": 20
}
```

Las respuestas nunca incluyen el hash de contraseña.

## Crear usuario

`POST /api/v1/usuarios`

```json
{
  "cedula": "1.234.567-2",
  "nombre": "Ana Pérez"
}
```

Responde `201` con el usuario y una contraseña temporal. La contraseña se muestra solo en esta
respuesta; el front debe permitir copiarla o mostrarla para que el administrador se la comunique a
la persona. El usuario debe cambiarla al ingresar por primera vez.

```json
{
  "id": 8,
  "nombre": "Ana Pérez",
  "cedula": "12345672",
  "activo": true,
  "es_admin": false,
  "password_temporal": "M8F3K7Q2W5Z9"
}
```

La cédula se normaliza y se valida con su dígito verificador. Una cédula repetida devuelve `409`;
una cédula inválida devuelve `422`.

## Activar o desactivar

`PATCH /api/v1/usuarios/{id}`

```json
{
  "activo": false
}
```

Devuelve el usuario actualizado. No se borra el usuario. El administrador no puede desactivarse a sí
mismo (`409`); un id inexistente devuelve `404`.

## Restablecer contraseña

`POST /api/v1/usuarios/{id}/nueva-password`

Devuelve el usuario y una nueva `password_temporal`, visible solo en esa respuesta. El usuario deberá
cambiarla al ingresar. El restablecimiento quita el bloqueo temporal por intentos fallidos. Un id
inexistente devuelve `404`.

## Cambiar la contraseña propia

`POST /api/v1/auth/cambiar-password`. Lo puede usar cualquier usuario con sesión, no hace falta ser
administrador.

```json
{
  "password_actual": "M8F3K7Q2W5Z9",
  "password_nueva": "mi-clave-nueva"
}
```

Responde `204` sin cuerpo. El token que ya tenía sigue
sirviendo: no hace falta volver a iniciar sesión.

| Caso | Respuesta |
| --- | --- |
| Sin token o token vencido | `401` |
| `password_actual` incorrecta | `401` "La contraseña actual es incorrecta" |
| `password_nueva` con menos de 8 o más de 128 caracteres, o igual a la actual | `422` |
| Demasiados intentos con la actual incorrecta (cuentan junto con los del login) | `429` con `Retry-After` |

El `422` nunca incluye las contraseñas que se mandaron.
