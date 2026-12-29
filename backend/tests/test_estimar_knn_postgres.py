from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.api.v1 import estimar as api
from app.infrastructure.db.models import (
    Calculo,
    DetalleEstimacion,
    Estimacion,
    Item,
    Referencia,
    RegistroHoras,
)
from tests.test_estimar_postgres import RESPUESTA, TOKEN, db_y_cliente  # noqa: F401

CON_KNN = {
    "usa_knn": True,
    "factor_analogia": 1.5,
    "confianza": "alta",
    "comparables": 3,
    "version_modelo": "knn-1 k=3",
    "referencias": [
        {"item_historico_id": 11, "posicion": 1, "similitud": 0.9, "ratio": 1.4},
        {"item_historico_id": 21, "posicion": 2, "similitud": 0.8, "ratio": 1.6},
    ],
}


def _historial(sesiones):
    """Dos obras terminadas con su retroactiva (ítems 11 y 21), una sin registro completo (31)
    y una en curso (41): solo las dos primeras sirven para comparar."""
    with sesiones.begin() as db:
        for calculo_id, estado, item_id, completo in (
            (10, "terminado", 11, True),
            (20, "terminado", 21, True),
            (30, "terminado", 31, False),
            (40, "en_curso", 41, True),
        ):
            db.add(
                Calculo(
                    id=calculo_id,
                    usuario_id=1,
                    nombre="Vieja",
                    fecha=date(2026, 1, 1),
                    estado=estado,
                )
            )
            db.flush()
            db.add(
                Item(
                    id=item_id, calculo_id=calculo_id, nro_item=1, tipo_trabajo_id=1,
                    nombre="P", uniones=8, registro_completo=completo,
                )
            )  # fmt: skip
            db.flush()
            # Ítem 11: todo con tarea (30 h). Ítem 21: 25 h con tarea y 5 sin tarea (total 30)
            db.add_all(
                [
                    RegistroHoras(
                        item_id=item_id,
                        nro_registro=1,
                        tarea_id=7,
                        horas=25,
                        fecha=date(2026, 1, 2),
                    ),
                    RegistroHoras(
                        item_id=item_id,
                        nro_registro=2,
                        horas=5,
                        fecha=date(2026, 1, 2),
                        tarea_id=7 if item_id != 21 else None,
                    ),
                ]
            )
            retroactiva = Estimacion(
                calculo_id=calculo_id, tipo="retroactiva", margen_error_pct=0,
                version_reglas="v", total_horas=20,
            )  # fmt: skip
            retroactiva.detalles = [
                DetalleEstimacion(
                    item_id=item_id, tarea_id=7, rol_id=1, horas_reglas=20, horas_sugeridas=20
                )
            ]
            db.add(retroactiva)


def test_estima_con_knn_y_guarda_factor_metodo_y_vecinos(db_y_cliente, monkeypatch):  # noqa: F811
    sesiones, client = db_y_cliente
    _historial(sesiones)
    pedidos = []
    monkeypatch.setattr(api, "pedir_al_core", lambda p, token: RESPUESTA)
    monkeypatch.setattr(api.settings, "modulo_ia_url", "http://ia")
    monkeypatch.setattr(api, "factor_analogia", lambda p: pedidos.append(p) or CON_KNN)

    r = client.post("/api/v1/calculos/1/estimar", headers=TOKEN)

    assert r.status_code == 201
    cuerpo = r.json()
    assert cuerpo["metodo"] == "reglas_knn"
    assert cuerpo["confianza"] == "alta"
    assert len(pedidos) == 3  # una vez por ítem
    # Solo obras terminadas con registro completo (ítems 11 y 21): 30 h reales, 20 por reglas
    assert [h["item"]["id"] for h in pedidos[0]["historial"]] == [11, 21]
    assert pedidos[0]["historial"][0]["horas_reales"] == 30.0
    assert pedidos[0]["historial"][0]["horas_reglas"] == 20.0
    assert pedidos[0]["historial"][0]["por_tarea"] == {
        "soldadura": {"horas_reales": 30.0, "horas_reglas": 20.0}
    }
    assert "por_tarea" not in pedidos[0]["historial"][1]  # tiene un registro sin tarea
    assert pedidos[0]["historial"][1]["horas_reales"] == 30.0  # el total cuenta todo
    assert pedidos[0]["historial"][0]["es_medido"] is True
    # Ítem 1: soldadura 10 + 4 h (+ traslado 2 h) = 16 h por reglas -> × 1,5 × 1,10 de margen
    d = [x for x in cuerpo["detalles"] if x["item_id"] == 1 and x["rol_id"] == 1]
    assert {x["metodo"] for x in d} == {"reglas_knn"}
    assert sum(Decimal(str(x["horas_reglas"])) for x in d) == Decimal("12.00")  # 10 + 2
    assert sum(Decimal(str(x["horas_sugeridas"])) for x in d) == Decimal("19.80")  # 12 × 1,65
    with sesiones() as db:
        estimacion = db.get(Estimacion, cuerpo["id"])
        assert estimacion.version_modelo == "knn-1 k=3"
        detalle = db.scalars(
            select(DetalleEstimacion).where(
                DetalleEstimacion.estimacion_id == estimacion.id, DetalleEstimacion.item_id == 1
            )
        ).first()
        assert detalle.factor_analogia == Decimal("1.5")
        referencias = db.scalars(
            select(Referencia)
            .where(Referencia.estimacion_id == estimacion.id, Referencia.item_id == 1)
            .order_by(Referencia.posicion)
        ).all()
        assert [(x.item_historico_id, x.posicion) for x in referencias] == [(11, 1), (21, 2)]
        assert referencias[0].similitud == Decimal("0.9")
        assert referencias[0].ratio == Decimal("1.4")
        assert db.scalar(select(Referencia).where(Referencia.item_id == 2).limit(1)) is not None


def test_sin_ia_configurada_estima_por_reglas_y_avisa(db_y_cliente, monkeypatch):  # noqa: F811
    sesiones, client = db_y_cliente
    monkeypatch.setattr(api, "pedir_al_core", lambda p, token: RESPUESTA)
    monkeypatch.setattr(api.settings, "modulo_ia_url", "")

    r = client.post("/api/v1/calculos/1/estimar", headers=TOKEN)

    assert r.status_code == 201
    cuerpo = r.json()
    assert cuerpo["metodo"] == "reglas"
    assert cuerpo["confianza"] == "por_parametros"
    assert "Ítem 1: No se usó k-NN: el módulo de IA no respondió" in cuerpo["aviso"]
    with sesiones() as db:
        assert db.scalars(select(Referencia)).first() is None
