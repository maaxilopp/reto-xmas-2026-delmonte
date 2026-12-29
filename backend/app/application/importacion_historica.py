"""Importación en segundo plano de obras históricas."""

import json
import logging
from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.schemas.calculos_historicos import CalculoHistoricoIn
from app.application.calculos_historicos import DatosHistoricosInvalidos, cargar_calculos_historicos
from app.application.estimacion_retroactiva import generar_retroactiva
from app.application.procesamientos import RepositorioProcesamientos
from app.infrastructure.db.models import Rol, Tarea, TipoTrabajo

logger = logging.getLogger(__name__)


def _resumen(cargadas: list[dict[str, Any]], errores: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "obras_cargadas": len(cargadas),
        "obras_fallidas": len(errores),
        "cargadas": cargadas,
        "errores": errores,
    }


def procesar_importacion_historica(
    repo: RepositorioProcesamientos,
    session_factory: sessionmaker[Session],
    *,
    procesamiento_id: int,
    obras: list[CalculoHistoricoIn],
    errores_previos: list[dict[str, Any]] | None = None,
    usuario_id: int,
    core: Callable[[dict, str], dict],
    token: str,
) -> None:
    """Carga obras históricas una por una y registra el resumen en el procesamiento."""
    procesamiento = repo.obtener_procesamiento(procesamiento_id)
    if procesamiento is None or procesamiento.estado != "pendiente":
        return

    repo.marcar_procesando(procesamiento_id)
    repo.commit()

    try:
        cargadas: list[dict[str, Any]] = []
        errores: list[dict[str, Any]] = list(errores_previos or [])
        for indice, obra in enumerate(obras, start=1):
            nombre = obra.nombre
            try:
                with session_factory() as db:
                    (calculo_id,) = cargar_calculos_historicos(db, [obra], usuario_id)
                    estimacion_id = generar_retroactiva(
                        db, calculo_id, lambda payload, t=token: core(payload, t)
                    )
                cargadas.append(
                    {
                        "fila": indice,
                        "nombre": nombre,
                        "calculo_id": calculo_id,
                        "estimacion_id": estimacion_id,
                        "estimacion_retroactiva": (
                            "generada" if estimacion_id is not None else "pendiente"
                        ),
                    }
                )
            except DatosHistoricosInvalidos as exc:
                errores.append({"fila": indice, "nombre": nombre, "error": str(exc)})
            except Exception:
                logger.exception("Error importando obra histórica %s (%s)", indice, nombre)
                errores.append(
                    {
                        "fila": indice,
                        "nombre": nombre,
                        "error": "Error interno al importar la obra",
                    }
                )

        resultado = json.loads(json.dumps(_resumen(cargadas, errores)))
        repo.marcar_listo(procesamiento_id, resultado)
        repo.commit()
    except Exception:
        logger.exception("Falló la importación histórica %s", procesamiento_id)
        repo.rollback()
        repo.marcar_error(procesamiento_id, "Error interno al importar las obras")
        repo.commit()


def catalogos_historicos(db: Session) -> dict[str, dict[str, int]]:
    """Mapas de código normalizado -> id para resolver referencias del CSV."""
    from app.application.importar_historicos import codigo_catalogo

    return {
        "tipos": {
            codigo_catalogo(codigo): identificador
            for codigo, identificador in db.execute(select(TipoTrabajo.codigo, TipoTrabajo.id))
        },
        "roles": {
            codigo_catalogo(nombre): identificador
            for nombre, identificador in db.execute(select(Rol.nombre, Rol.id))
        },
        "tareas": {
            codigo_catalogo(nombre): identificador
            for nombre, identificador in db.execute(select(Tarea.nombre, Tarea.id))
        },
    }
