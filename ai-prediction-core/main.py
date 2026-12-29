"""Hello world del módulo de predicción con IA. Reemplazar cuando haya código real."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/health", "/api/v1/health"):
            body = {"status": "ok"}
        else:
            body = {"mensaje": "Hola mundo desde el módulo de IA de Delmonte"}
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    print("Escuchando en el puerto 8002", flush=True)
    HTTPServer(("0.0.0.0", 8002), Handler).serve_forever()
