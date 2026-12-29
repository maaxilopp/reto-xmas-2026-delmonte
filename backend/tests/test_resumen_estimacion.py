import uuid
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.application.resumen_estimacion import (
    DetalleResumenEntrada,
    generar_y_guardar_resumen_estimacion,
)
from app.core.config import settings
from app.domain.resumen_estimacion import (
    ErrorResumenEstimacion,
    NivelConfianza,
    calcular_resumen_estimacion,
)
from app.infrastructure.db.base import Base
from app.infrastructure.db.models.calculo import Calculo, Item, Usuario
from app.infrastructure.db.models.catalogo import Rol, Tarea, TipoTrabajo
from app.infrastructure.db.models.estimacion import DetalleEstimacion, Estimacion
from app.infrastructure.db.session import get_db
from app.main import app


class _RepoMemoria:
    def __init__(
        self,
        detalles_por_est: dict[int, list[DetalleResumenEntrada]],
        metodos_por_est: dict[int, str] | None = None,
    ) -> None:
        self.detalles_por_est = detalles_por_est
        self.metodos_por_est = metodos_por_est or {}
        self.guardados: dict[int, dict[str, object]] = {}

    def obtener_por_id(self, estimacion_id: int) -> dict[str, object] | None:
        if estimacion_id not in self.detalles_por_est:
            return None
        return {
            "id": estimacion_id,
            "calculo_id": 1,
            "metodo": self.metodos_por_est.get(estimacion_id, "reglas"),
        }

    def obtener_detalles_estimacion(self, estimacion_id: int) -> list[DetalleResumenEntrada]:
        return list(self.detalles_por_est.get(estimacion_id, []))

    def persistir_resumen_estimacion(
        self,
        *,
        estimacion_id: int,
        total_horas: Decimal,
        horas_min: Decimal | None,
        horas_max: Decimal | None,
        confianza: NivelConfianza,
    ) -> None:
        self.guardados[estimacion_id] = {
            "estimacion_id": estimacion_id,
            "total_horas": total_horas,
            "horas_min": horas_min,
            "horas_max": horas_max,
            "confianza": confianza,
        }


def test_rango_requiere_todos_los_detalles_con_limites() -> None:
    res_con_rango = calcular_resumen_estimacion(
        [
            DetalleResumenEntrada(
                rol="Oficial",
                horas=Decimal("10.00"),
                horas_min=Decimal("8.00"),
                horas_max=Decimal("12.00"),
            ),
            DetalleResumenEntrada(
                rol="Peón",
                horas=Decimal("5.00"),
                horas_min=Decimal("4.00"),
                horas_max=Decimal("6.00"),
            ),
        ]
    )
    assert res_con_rango.total_horas == Decimal("15.00")
    assert res_con_rango.horas_min == Decimal("12.00")
    assert res_con_rango.horas_max == Decimal("18.00")

    res_sin_rango_completo = calcular_resumen_estimacion(
        [
            DetalleResumenEntrada(
                rol="Oficial",
                horas=Decimal("10.00"),
                horas_min=Decimal("8.00"),
                horas_max=Decimal("12.00"),
            ),
            DetalleResumenEntrada(
                rol="Peón",
                horas=Decimal("5.00"),
                horas_min=None,
                horas_max=Decimal("6.00"),
            ),
        ]
    )
    assert res_sin_rango_completo.horas_min is None
    assert res_sin_rango_completo.horas_max is None


def test_conserva_confianza_knn_y_no_modifica_estimacion_anterior() -> None:
    repo = _RepoMemoria(
        {
            1: [
                DetalleResumenEntrada(
                    rol="Oficial",
                    horas=Decimal("10.00"),
                    uso_knn=False,
                )
            ],
            2: [
                DetalleResumenEntrada(
                    rol="Oficial",
                    horas=Decimal("25.00"),
                    uso_knn=True,
                    confianza_ia="alta",
                )
            ],
        },
        metodos_por_est={1: "reglas", 2: "reglas_knn"},
    )

    generar_y_guardar_resumen_estimacion(repo, estimacion_id=1)
    generar_y_guardar_resumen_estimacion(repo, estimacion_id=2, confianza_ia="alta")

    assert repo.guardados[1]["total_horas"] == Decimal("10.00")
    assert repo.guardados[1]["confianza"] == "por_parametros"
    assert repo.guardados[2]["total_horas"] == Decimal("25.00")
    assert repo.guardados[2]["confianza"] == "alta"


@pytest.fixture
def sesion_factory():
    """Esquema temporal con todas las tablas: no toca los datos reales."""
    esquema = f"test_resumen_{uuid.uuid4().hex[:12]}"
    admin = create_engine(settings.database_url)
    with admin.begin() as c:
        c.execute(text(f'CREATE SCHEMA "{esquema}"'))
    engine = create_engine(settings.database_url)

    @event.listens_for(engine, "connect")
    def _esquema(dbapi, _):
        cur = dbapi.cursor()
        cur.execute(f'SET search_path TO "{esquema}"')
        cur.close()

    Base.metadata.create_all(engine)
    try:
        yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    finally:
        engine.dispose()
        with admin.begin() as c:
            c.execute(text(f'DROP SCHEMA IF EXISTS "{esquema}" CASCADE'))
        admin.dispose()


@pytest.fixture
def sesion_test_aislada(sesion_factory):
    with sesion_factory() as db:
        yield db


def test_integracion_persiste_resumen_y_respeta_version_anterior_en_bd(
    sesion_test_aislada: Session,
) -> None:
    db = sesion_test_aislada

    usuario = Usuario(
        nombre="Operador Test",
        cedula="12345672",
        password_hash="hash_test",
        activo=True,
    )
    db.add(usuario)
    db.flush()

    tipo = db.scalar(select(TipoTrabajo).where(TipoTrabajo.codigo == "PORTON_TEST"))
    if tipo is None:
        tipo = TipoTrabajo(codigo="PORTON_TEST", nombre="Portón test", activo=True)
        db.add(tipo)

    tarea = db.scalar(select(Tarea).where(Tarea.nombre == "Soldadura test"))
    if tarea is None:
        tarea = Tarea(nombre="Soldadura test", rubro="taller", activa=True)
        db.add(tarea)

    rol_of = db.scalar(select(Rol).where(Rol.nombre == "Oficial"))
    if rol_of is None:
        rol_of = Rol(nombre="Oficial", activo=True)
        db.add(rol_of)

    rol_mo = db.scalar(select(Rol).where(Rol.nombre == "Medio oficial"))
    if rol_mo is None:
        rol_mo = Rol(nombre="Medio oficial", activo=True)
        db.add(rol_mo)

    rol_pe = db.scalar(select(Rol).where(Rol.nombre == "Peón"))
    if rol_pe is None:
        rol_pe = Rol(nombre="Peón", activo=True)
        db.add(rol_pe)

    db.flush()

    calculo = Calculo(
        usuario_id=usuario.id,
        nombre="Obra HU14",
        fecha=date(2026, 12, 10),
        estado="en_cotizacion",
        origen="manual",
    )
    db.add(calculo)
    db.flush()

    item = Item(
        calculo_id=calculo.id,
        nro_item=1,
        tipo_trabajo_id=tipo.id,
        nombre="Portón",
        cantidad=1,
        complejidad="intermedio",
    )
    db.add(item)
    db.flush()

    est_v1 = Estimacion(
        calculo_id=calculo.id,
        metodo="reglas",
        version_reglas="v1",
        margen_error_pct=Decimal("10.00"),
        confianza="por_parametros",
        total_horas=Decimal("12.00"),
    )
    db.add(est_v1)
    db.flush()

    db.add(
        DetalleEstimacion(
            estimacion_id=est_v1.id,
            item_id=item.id,
            tarea_id=tarea.id,
            rol_id=rol_of.id,
            horas_reglas=Decimal("12.00"),
            horas_sugeridas=Decimal("12.00"),
        )
    )
    db.flush()

    est_v2 = Estimacion(
        calculo_id=calculo.id,
        metodo="reglas_knn",
        version_reglas="v1",
        margen_error_pct=Decimal("10.00"),
        confianza="media",
        total_horas=Decimal("0.00"),
    )
    db.add(est_v2)
    db.flush()

    db.add_all(
        [
            DetalleEstimacion(
                estimacion_id=est_v2.id,
                item_id=item.id,
                tarea_id=tarea.id,
                rol_id=rol_of.id,
                horas_reglas=Decimal("10.00"),
                factor_analogia=Decimal("1.20"),
                horas_sugeridas=Decimal("10.00"),
                horas_ajustadas=Decimal("12.00"),
                motivo_ajuste="Ajuste test k-NN",
                horas_min=Decimal("10.00"),
                horas_max=Decimal("14.00"),
            ),
            DetalleEstimacion(
                estimacion_id=est_v2.id,
                item_id=item.id,
                tarea_id=tarea.id,
                rol_id=rol_mo.id,
                horas_reglas=Decimal("6.00"),
                factor_analogia=Decimal("1.20"),
                horas_sugeridas=Decimal("6.00"),
                horas_min=Decimal("5.00"),
                horas_max=Decimal("7.00"),
            ),
            DetalleEstimacion(
                estimacion_id=est_v2.id,
                item_id=item.id,
                tarea_id=tarea.id,
                rol_id=rol_pe.id,
                horas_reglas=Decimal("4.00"),
                factor_analogia=Decimal("1.20"),
                horas_sugeridas=Decimal("4.00"),
                horas_min=Decimal("3.00"),
                horas_max=Decimal("5.00"),
            ),
        ]
    )
    db.flush()

    from app.infrastructure.db.repositorios.resumen_estimacion_repositorio import (
        ResumenEstimacionRepositorio,
    )

    repo = ResumenEstimacionRepositorio(db)
    salida = generar_y_guardar_resumen_estimacion(repo, estimacion_id=est_v2.id)

    assert salida.total_horas == Decimal("22.00")
    assert salida.horas_por_rol == {
        "oficial": Decimal("12.00"),
        "medio_oficial": Decimal("6.00"),
        "peon": Decimal("4.00"),
    }
    assert salida.horas_min == Decimal("18.00")
    assert salida.horas_max == Decimal("26.00")
    assert salida.confianza == "media"

    db.refresh(est_v1)
    assert est_v1.total_horas == Decimal("12.00")
    assert est_v1.confianza == "por_parametros"


def _det(rol="Oficial", horas="10", knn=False, conf=None, rango=(None, None)):
    return DetalleResumenEntrada(
        rol=rol,
        horas=Decimal(horas),
        horas_min=rango[0],
        horas_max=rango[1],
        uso_knn=knn,
        confianza_ia=conf,
    )


def test_confianza_sin_knn_es_por_parametros_aunque_llegue_otra():
    r = calcular_resumen_estimacion([_det(), _det("Peón")], confianza_ia="alta")
    assert r.confianza == "por_parametros"


def test_confianza_mezcla_de_knn_y_reglas_es_baja():
    r = calcular_resumen_estimacion([_det(knn=True, conf="alta"), _det("Peón")])
    assert r.confianza == "baja"


def test_confianza_todos_knn_es_la_mas_baja():
    detalles = [_det(knn=True, conf="alta"), _det("Peón", knn=True, conf="media")]
    assert calcular_resumen_estimacion(detalles).confianza == "media"
    assert calcular_resumen_estimacion(detalles, confianza_ia="baja").confianza == "baja"


def test_todos_knn_sin_confianza_valida_falla():
    with pytest.raises(ErrorResumenEstimacion):
        calcular_resumen_estimacion([_det(knn=True, conf="por_parametros")])


def test_rol_desconocido_falla_y_rango_parcial_es_nulo_no_cero():
    with pytest.raises(ErrorResumenEstimacion):
        calcular_resumen_estimacion([_det("Capataz")])
    r = calcular_resumen_estimacion(
        [_det(rango=(Decimal("8"), Decimal("12"))), _det("Peón", "5", rango=(None, None))]
    )
    assert (r.horas_min, r.horas_max, r.total_horas) == (None, None, Decimal("15.00"))


def _sembrar_estimacion(sesion_factory, estado="en_cotizacion", metodo="reglas", detalle_knn=False):
    with sesion_factory() as db:
        usuario = Usuario(nombre="U", cedula="23456781", password_hash="x")
        tipo = TipoTrabajo(codigo="reja", nombre="Reja")
        tarea = Tarea(nombre="Soldadura", rubro="taller")
        rol = Rol(nombre="Oficial")
        db.add_all([usuario, tipo, tarea, rol])
        db.flush()
        calculo = Calculo(
            usuario_id=usuario.id, nombre="Obra", fecha=date(2026, 12, 10), estado=estado
        )
        db.add(calculo)
        db.flush()
        item = Item(calculo_id=calculo.id, nro_item=1, tipo_trabajo_id=tipo.id, nombre="Reja")
        db.add(item)
        db.flush()
        est = Estimacion(
            calculo_id=calculo.id,
            metodo=metodo,
            version_reglas="v1",
            margen_error_pct=Decimal("10"),
            total_horas=Decimal("0"),
            confianza="media" if detalle_knn else "por_parametros",
        )
        db.add(est)
        db.flush()
        db.add(
            DetalleEstimacion(
                estimacion_id=est.id,
                item_id=item.id,
                tarea_id=tarea.id,
                rol_id=rol.id,
                horas_reglas=Decimal("8"),
                horas_sugeridas=Decimal("8"),
                horas_ajustadas=Decimal("9") if detalle_knn else None,
                motivo_ajuste="x" if detalle_knn else None,
                factor_analogia=Decimal("1.1") if detalle_knn else None,
                metodo="reglas_knn" if detalle_knn else "reglas",
            )
        )
        db.commit()
        return est.id


@pytest.fixture
def cliente(sesion_factory):
    def override():
        with sesion_factory() as db:
            yield db

    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()


def test_endpoint_resumen_guarda_total_rango_nulo_y_confianza(cliente, sesion_factory):
    est_id = _sembrar_estimacion(sesion_factory)
    r = cliente.post(f"/api/v1/estimaciones/{est_id}/resumen")
    assert r.status_code == 200, r.text
    d = r.json()
    assert (Decimal(d["total_horas"]), d["confianza"]) == (8, "por_parametros")
    assert Decimal(d["horas_por_rol"]["oficial"]) == 8 and Decimal(d["horas_por_rol"]["peon"]) == 0
    assert d["horas_min"] is None and d["horas_max"] is None
    with sesion_factory() as db:
        est = db.get(Estimacion, est_id)
        assert (est.total_horas, est.horas_min, est.horas_max) == (Decimal("8"), None, None)


def test_endpoint_resumen_knn_usa_horas_ajustadas_y_la_confianza_guardada(cliente, sesion_factory):
    est_id = _sembrar_estimacion(sesion_factory, metodo="reglas_knn", detalle_knn=True)
    d = cliente.post(f"/api/v1/estimaciones/{est_id}/resumen").json()
    assert (Decimal(d["total_horas"]), d["confianza"]) == (9, "media")
    d = cliente.post(f"/api/v1/estimaciones/{est_id}/resumen", json={"confianza_ia": "baja"}).json()
    assert d["confianza"] == "baja"


def test_endpoint_resumen_errores(cliente, sesion_factory):
    est_id = _sembrar_estimacion(sesion_factory)
    assert cliente.post("/api/v1/estimaciones/99999/resumen").status_code == 404
    assert cliente.post(f"/api/v1/estimaciones/{2**40}/resumen").status_code == 422
    assert cliente.post("/api/v1/estimaciones/0/resumen").status_code == 422
    r = cliente.post(f"/api/v1/estimaciones/{est_id}/resumen", json={"confianza_ia": "x"})
    assert r.status_code == 422


@pytest.mark.parametrize("estado", ["terminado", "rechazado"])
def test_endpoint_resumen_calculo_cerrado_409(cliente, sesion_factory, estado):
    est_id = _sembrar_estimacion(sesion_factory, estado=estado)
    assert cliente.post(f"/api/v1/estimaciones/{est_id}/resumen").status_code == 409
