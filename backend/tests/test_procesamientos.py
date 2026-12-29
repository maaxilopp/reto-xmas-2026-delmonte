from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1 import router as api_v1_router
from app.api.v1.dependencias import get_current_user
from app.api.v1.procesamientos import get_repositorio
from app.application.procesamientos import ProcesamientoVista, RegistroHorasVista
from tests.conftest import usuario_de_prueba


class _RepoFalso:
    def __init__(self) -> None:
        self.calculos = {
            1: "en_curso",
            2: "aprobado",
            3: "terminado",
            4: "rechazado",
        }
        self.items = {1: {"id": 1, "calculo_id": 1}, 2: {"id": 2, "calculo_id": 2}}
        self.tareas = {1}
        self.roles = {1}
        self.procesamientos: dict[int, ProcesamientoVista] = {}
        self.registros: list[RegistroHorasVista] = []
        self._next_procesamiento = 1

    def obtener_estado_calculo(self, calculo_id: int) -> str | None:
        return self.calculos.get(calculo_id)

    def crear_procesamiento(
        self,
        *,
        calculo_id: int,
        archivo_id: int | None,
        tipo: str,
        estado: str = "pendiente",
        resultado: dict[str, object] | None = None,
    ) -> ProcesamientoVista:
        procesamiento_id = self._next_procesamiento
        self._next_procesamiento += 1
        ahora = datetime.now(UTC)
        vista = ProcesamientoVista(
            id=procesamiento_id,
            calculo_id=calculo_id,
            archivo_id=archivo_id,
            tipo=tipo,
            estado=estado,
            resultado=resultado,
            error=None,
            creado_en=ahora,
            terminado_en=ahora if estado == "listo" else None,
        )
        self.procesamientos[procesamiento_id] = vista
        return vista

    def listar_procesamientos_de_calculo(self, calculo_id: int) -> list[ProcesamientoVista]:
        return [p for p in self.procesamientos.values() if p.calculo_id == calculo_id]

    def obtener_procesamiento(
        self, procesamiento_id: int, *, bloquear: bool = False
    ) -> ProcesamientoVista | None:
        return self.procesamientos.get(procesamiento_id)

    def obtener_calculo_de_procesamiento(self, procesamiento_id: int) -> int | None:
        procesamiento = self.procesamientos.get(procesamiento_id)
        return procesamiento.calculo_id if procesamiento else None

    def obtener_item(self, item_id: int, *, bloquear: bool = False) -> dict[str, object] | None:
        item = self.items.get(item_id)
        if item is None:
            return None
        return {**item, "calculo_estado": self.calculos[int(item["calculo_id"])]}

    def existe_tarea(self, tarea_id: int) -> bool:
        return tarea_id in self.tareas

    def existe_rol(self, rol_id: int) -> bool:
        return rol_id in self.roles

    def catalogo_tareas_y_roles(self) -> tuple[dict[str, int], dict[str, int]]:
        return {"Soldadura": 1, "Pintura": 2}, {"Peón": 1}

    def crear_registro_horas(
        self,
        *,
        item_id: int,
        tarea_id: int | None,
        rol_id: int | None,
        horas: Decimal,
        fecha: date,
        notas: str | None,
    ) -> RegistroHorasVista:
        registro = RegistroHorasVista(
            item_id=item_id,
            nro_registro=sum(r.item_id == item_id for r in self.registros) + 1,
            tarea_id=tarea_id,
            rol_id=rol_id,
            horas=horas,
            fecha=fecha,
            fuente="audio",
            notas=notas,
        )
        self.registros.append(registro)
        return registro

    def marcar_confirmado(self, procesamiento_id: int) -> None:
        self.procesamientos[procesamiento_id] = replace(
            self.procesamientos[procesamiento_id],
            estado="confirmado",
            terminado_en=datetime.now(UTC),
        )

    def actualizar_resultado(
        self, procesamiento_id: int, resultado: dict[str, object]
    ) -> ProcesamientoVista:
        self.procesamientos[procesamiento_id] = replace(
            self.procesamientos[procesamiento_id], resultado=resultado
        )
        return self.procesamientos[procesamiento_id]

    def eliminar_procesamiento(self, procesamiento_id: int) -> None:
        del self.procesamientos[procesamiento_id]

    def commit(self) -> None:
        pass


def _crear_client(repo: _RepoFalso, *, autenticado: bool = True) -> TestClient:
    app = FastAPI()
    app.include_router(api_v1_router)
    app.dependency_overrides[get_repositorio] = lambda: repo
    if autenticado:
        app.dependency_overrides[get_current_user] = usuario_de_prueba
    return TestClient(app)


def _crear_procesamiento(
    client: TestClient, *, calculo_id: int = 1, texto: str = "Trabajé cuatro horas"
):
    return client.post(
        "/api/v1/procesamientos",
        json={"calculo_id": calculo_id, "texto": texto},
    )


def test_crear_procesamiento_json_guarda_texto_listo_y_devuelve_201():
    repo = _RepoFalso()
    client = _crear_client(repo)

    respuesta = _crear_procesamiento(client, texto="  Soldé el portón durante cuatro horas.  ")

    assert respuesta.status_code == 201
    datos = respuesta.json()
    assert datos["id"] == 1
    assert datos["calculo_id"] == 1
    assert datos["archivo_id"] is None
    assert datos["estado"] == "listo"
    assert datos["resultado"] == {
        "transcripcion": "Soldé el portón durante cuatro horas.",
        "datos_identificados": [
            {
                "tarea_id": 1,
                "rol_id": None,
                "horas": "4.0",
                "frase": "Soldé el portón durante cuatro horas",
            }
        ],
    }
    assert repo.registros == []


def test_datos_identificados_separa_tareas_unidas_por_y_en_post_y_get():
    client = _crear_client(_RepoFalso())
    creado = _crear_procesamiento(client, texto="4 horas soldando y 2 horas pintando").json()
    esperado = [
        {"tarea_id": 1, "rol_id": None, "horas": "4.0", "frase": "4 horas soldando"},
        {"tarea_id": 2, "rol_id": None, "horas": "2.0", "frase": "2 horas pintando"},
    ]
    assert creado["resultado"]["datos_identificados"] == esperado
    leido = client.get(f"/api/v1/procesamientos/{creado['id']}").json()
    assert leido["resultado"]["datos_identificados"] == esperado


def test_get_por_id_y_por_calculo_devuelven_el_texto():
    repo = _RepoFalso()
    client = _crear_client(repo)
    uno = _crear_procesamiento(client, texto="Primera jornada").json()["id"]
    dos = _crear_procesamiento(client, calculo_id=2, texto="Segunda jornada").json()["id"]

    por_id = client.get(f"/api/v1/procesamientos/{uno}")
    por_calculo = client.get("/api/v1/procesamientos", params={"calculo_id": 1})

    assert por_id.status_code == 200
    assert por_id.json()["resultado"]["transcripcion"] == "Primera jornada"
    assert por_calculo.status_code == 200
    assert [p["id"] for p in por_calculo.json()] == [uno]
    assert por_calculo.json()[0]["resultado"]["transcripcion"] == "Primera jornada"
    assert dos != uno


def test_calculo_inexistente_devuelve_404():
    client = _crear_client(_RepoFalso())

    respuesta = _crear_procesamiento(client, calculo_id=999)

    assert respuesta.status_code == 404


def test_texto_vacio_o_mayor_a_5000_caracteres_devuelve_422():
    client = _crear_client(_RepoFalso())

    vacio = _crear_procesamiento(client, texto="   ")
    largo = _crear_procesamiento(client, texto="x" * 5001)

    assert vacio.status_code == 422
    assert largo.status_code == 422


def test_sin_token_devuelve_401():
    client = _crear_client(_RepoFalso(), autenticado=False)

    respuesta = _crear_procesamiento(client)

    assert respuesta.status_code == 401


def test_calculo_terminado_o_rechazado_no_acepta_transcripciones():
    client = _crear_client(_RepoFalso())

    terminado = _crear_procesamiento(client, calculo_id=3)
    rechazado = _crear_procesamiento(client, calculo_id=4)

    assert terminado.status_code == 409
    assert rechazado.status_code == 409


def test_confirmar_crea_horas_solo_tras_confirmacion_y_preserva_transcripcion():
    repo = _RepoFalso()
    client = _crear_client(repo)
    creado = _crear_procesamiento(client, texto="Soldé cuatro horas").json()
    assert repo.registros == []

    respuesta = client.post(
        f"/api/v1/procesamientos/{creado['id']}/confirmar",
        json={"item_id": 1, "horas": "4.00", "fecha": "2026-12-14"},
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["procesamiento"]["estado"] == "confirmado"
    assert respuesta.json()["procesamiento"]["resultado"]["transcripcion"] == "Soldé cuatro horas"
    assert respuesta.json()["registro"]["horas"] == "4.00"
    assert len(repo.registros) == 1


def test_confirmacion_de_item_de_otro_calculo_sigue_rechazada():
    client = _crear_client(_RepoFalso())
    procesamiento_id = _crear_procesamiento(client, calculo_id=1).json()["id"]

    respuesta = client.post(
        f"/api/v1/procesamientos/{procesamiento_id}/confirmar",
        json={"item_id": 2, "horas": "1.00", "fecha": "2026-12-14"},
    )

    assert respuesta.status_code == 422


def test_listar_procesamientos_de_calculo_inexistente_devuelve_404():
    client = _crear_client(_RepoFalso())

    respuesta = client.get("/api/v1/procesamientos", params={"calculo_id": 999})

    assert respuesta.status_code == 404


def _confirmar(client: TestClient, procesamiento_id: int):
    return client.post(
        f"/api/v1/procesamientos/{procesamiento_id}/confirmar",
        json={"item_id": 1, "horas": "4.00", "fecha": "2026-12-14"},
    )


def test_put_cambia_texto_y_regenera_datos_identificados():
    client = _crear_client(_RepoFalso())
    creado = _crear_procesamiento(client, texto="Soldé cuatro horas").json()

    respuesta = client.put(
        f"/api/v1/procesamientos/{creado['id']}", json={"texto": "  Pinté dos horas  "}
    )

    assert respuesta.status_code == 200
    resultado = respuesta.json()["resultado"]
    assert resultado["transcripcion"] == "Pinté dos horas"
    assert resultado["datos_identificados"][0]["tarea_id"] == 2
    assert resultado["datos_identificados"][0]["horas"] == "2.0"
    assert client.get(f"/api/v1/procesamientos/{creado['id']}").json() == respuesta.json()


def test_delete_borra_la_nota_y_devuelve_204():
    client = _crear_client(_RepoFalso())
    creado = _crear_procesamiento(client).json()

    respuesta = client.delete(f"/api/v1/procesamientos/{creado['id']}")

    assert respuesta.status_code == 204
    assert client.get(f"/api/v1/procesamientos/{creado['id']}").status_code == 404


def test_put_y_delete_de_nota_inexistente_devuelven_404():
    client = _crear_client(_RepoFalso())

    assert client.put("/api/v1/procesamientos/99", json={"texto": "hola"}).status_code == 404
    assert client.delete("/api/v1/procesamientos/99").status_code == 404


def test_put_y_delete_de_nota_confirmada_devuelven_409():
    repo = _RepoFalso()
    client = _crear_client(repo)
    procesamiento_id = _crear_procesamiento(client).json()["id"]
    assert _confirmar(client, procesamiento_id).status_code == 200

    put = client.put(f"/api/v1/procesamientos/{procesamiento_id}", json={"texto": "otro"})
    delete = client.delete(f"/api/v1/procesamientos/{procesamiento_id}")

    assert put.status_code == 409
    assert delete.status_code == 409
    assert procesamiento_id in repo.procesamientos


def test_put_con_texto_vacio_devuelve_422():
    client = _crear_client(_RepoFalso())
    procesamiento_id = _crear_procesamiento(client).json()["id"]

    respuesta = client.put(f"/api/v1/procesamientos/{procesamiento_id}", json={"texto": "   "})

    assert respuesta.status_code == 422


def test_put_y_delete_sin_token_devuelven_401():
    client = _crear_client(_RepoFalso(), autenticado=False)

    assert client.put("/api/v1/procesamientos/1", json={"texto": "hola"}).status_code == 401
    assert client.delete("/api/v1/procesamientos/1").status_code == 401
