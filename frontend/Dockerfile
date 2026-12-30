# Imagen del frontend: nginx con la app ya compilada. Escucha en el puerto 80.
FROM nginx:1.29-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY dist/ /usr/share/nginx/html/
