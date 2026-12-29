from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.dependencias import token_de_acceso
from app.api.v1.errores import errores_http
from app.api.v1.schemas import IdPath
from app.api.v1.schemas.cierre import CierreOut, DesvioItemOut, DesvioOut, DesvioRolOut
from app.application.estimacion_retroactiva import generar_retroactiva
from app.application.finalizar_calculo import ResultadoCierre, finalizar_calculo
from app.infrastructure.clientes.modulo_determinista import estimar as pedir_al_core
from app.infrastructure.db.repositorios.cierre import CierreRepositorio
from app.infrastructure.db.session import get_db

router = APIRouter(tags=["calculos"])


def _armar_respuesta(resultado: ResultadoCierre, nombres_de_roles: dict[int, str]) -> CierreOut:
    return CierreOut(
        calculo_id=resultado.calculo_id,
        estado=resultado.estado,
        estimacion_id=resultado.estimacion_id,
        total=DesvioOut(**asdict(resultado.total)),
        items=[
            DesvioItemOut(
                item_id=i.item_id,
                nro_item=i.nro_item,
                nombre=i.nombre,
                **asdict(i.desvio),
                por_rol=[
                    DesvioRolOut(
                        rol_id=r.rol_id,
                        rol=nombres_de_roles.get(r.rol_id, "Sin rol"),
                        **asdict(r.desvio),
                    )
                    for r in i.por_rol
                ],
            )
            for i in resultado.items
        ],
    )


@router.post(
    "/calculos/{calculo_id}/realizar",
    response_model=CierreOut,
    responses={
        404: {"description": "Cálculo inexistente"},
        409: {"description": "Sin horas reales, sin estimación, o ya terminado o rechazado"},
    },
)
def realizar(
    calculo_id: IdPath,
    db: Annotated[Session, Depends(get_db)],
    token: Annotated[str, Depends(token_de_acceso)],
) -> CierreOut:
    repo = CierreRepositorio(db)
    with errores_http():  # NoEncontrado -> 404, Conflicto -> 409
        resultado = finalizar_calculo(calculo_id, repo)
        db.commit()  # un solo commit, al final
    respuesta = _armar_respuesta(resultado, repo.nombres_de_roles())
    # El cierre ya está confirmado: si el Core falla, queda "pendiente" y se reintenta aparte.
    retroactiva_id = generar_retroactiva(
        db, calculo_id, lambda payload: pedir_al_core(payload, token)
    )
    if retroactiva_id is not None:
        respuesta.estimacion_retroactiva = "generada"
        respuesta.estimacion_retroactiva_id = retroactiva_id
    return respuesta
