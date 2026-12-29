from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.dependencias import UsuarioActual, token_de_acceso
from app.api.v1.procesamientos import get_repositorio
from app.api.v1.schemas.calculos_historicos import CalculoHistoricoIn, CalculoHistoricoOut
from app.api.v1.schemas.procesamientos import ProcesamientoOut
from app.application.calculos_historicos import DatosHistoricosInvalidos, cargar_calculos_historicos
from app.application.estimacion_retroactiva import generar_retroactiva
from app.application.importacion_historica import (
    catalogos_historicos,
    procesar_importacion_historica,
)
from app.application.importar_historicos import (
    CsvHistoricoInvalido,
    leer_historicos_lote,
)
from app.application.procesamientos import (
    RepositorioProcesamientos,
    crear_solicitud_importacion_historica,
)
from app.core.config import settings
from app.infrastructure.clientes.modulo_determinista import estimar as pedir_al_core
from app.infrastructure.db.models import Estimacion
from app.infrastructure.db.repositorios.calculo import CalculoRepositorio
from app.infrastructure.db.repositorios.procesamientos import RepositorioProcesamientosSQL
from app.infrastructure.db.session import SessionLocal, get_db

router = APIRouter(tags=["calculos"])
Db = Annotated[Session, Depends(get_db)]
Token = Annotated[str, Depends(token_de_acceso)]
ArchivoCsv = Annotated[UploadFile, File()]
ArchivoCsvOpcional = Annotated[UploadFile | None, File()]
MIME_CSV = {"text/csv", "application/csv", "application/vnd.ms-excel", "text/plain"}
ProcesarImportacion = Callable[[int, list[CalculoHistoricoIn], int, str, list[dict]], None]


def get_procesar_importacion_historica() -> ProcesarImportacion:
    def procesar(
        procesamiento_id: int,
        obras: list[CalculoHistoricoIn],
        usuario_id: int,
        token: str,
        errores: list[dict],
    ) -> None:
        with SessionLocal() as db:
            procesar_importacion_historica(
                RepositorioProcesamientosSQL(db),
                SessionLocal,
                procesamiento_id=procesamiento_id,
                obras=obras,
                errores_previos=errores,
                usuario_id=usuario_id,
                core=pedir_al_core,
                token=token,
            )

    return procesar


ProcesarImportacionDep = Annotated[ProcesarImportacion, Depends(get_procesar_importacion_historica)]
RepositorioDep = Annotated[RepositorioProcesamientos, Depends(get_repositorio)]


def _leer_csvs(entradas: tuple[tuple[str, UploadFile | None], ...]) -> dict[str, bytes]:
    archivos: dict[str, bytes] = {}
    limite = settings.almacenamiento_max_bytes
    for nombre, archivo in entradas:
        if archivo is None:
            continue
        if archivo.content_type not in MIME_CSV:
            raise HTTPException(status_code=415, detail=f"{nombre}: debe ser un CSV")
        contenido = archivo.file.read(limite + 1)
        if len(contenido) > limite:
            raise HTTPException(status_code=413, detail=f"{nombre}: supera {limite} bytes")
        archivos[nombre] = contenido
    return archivos


@router.post("/calculos/historicos", status_code=status.HTTP_201_CREATED)
def crear_calculo_historico(
    datos: CalculoHistoricoIn, usuario: UsuarioActual, db: Db, token: Token
) -> CalculoHistoricoOut:
    try:
        (calculo_id,) = cargar_calculos_historicos(db, [datos], usuario.id)
    except DatosHistoricosInvalidos as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return _estimar_historico(db, calculo_id, token)


@router.post(
    "/calculos/historicos/importar",
    response_model=ProcesamientoOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def importar_calculos_historicos(
    usuario: UsuarioActual,
    db: Db,
    token: Token,
    background_tasks: BackgroundTasks,
    repo: RepositorioDep,
    procesar: ProcesarImportacionDep,
    calculos: ArchivoCsv,
    items: ArchivoCsv,
    caracteristicas: ArchivoCsvOpcional = None,
    registro_horas: ArchivoCsvOpcional = None,
) -> ProcesamientoOut:
    archivos = _leer_csvs(
        (
            ("calculos.csv", calculos),
            ("items.csv", items),
            ("caracteristicas.csv", caracteristicas),
            ("registro_horas.csv", registro_horas),
        )
    )
    try:
        obras, errores = leer_historicos_lote(
            archivos,
            **catalogos_historicos(db),
            horas_por_jornada=settings.horas_por_jornada,
        )
    except (CsvHistoricoInvalido, DatosHistoricosInvalidos) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    procesamiento = crear_solicitud_importacion_historica(repo)
    background_tasks.add_task(procesar, procesamiento.id, obras, usuario.id, token, errores)
    return ProcesamientoOut.model_validate(procesamiento)


@router.post("/calculos/historicos/{calculo_id}/estimar")
def reintentar_estimacion_retroactiva(
    calculo_id: int, usuario: UsuarioActual, db: Db, token: Token
) -> CalculoHistoricoOut:
    """Reintenta la estimación retroactiva de un cálculo terminado que quedó pendiente.

    Sirve para obras históricas y para cálculos cerrados con `POST /calculos/{id}/realizar`.
    """
    del usuario  # solo exige sesión válida
    calculo = CalculoRepositorio(db).obtener(calculo_id)
    if calculo is None or calculo.estado != "terminado":
        raise HTTPException(status_code=404, detail="No existe un cálculo terminado con ese id")
    if db.scalar(
        select(Estimacion.id).where(
            Estimacion.calculo_id == calculo_id, Estimacion.tipo == "retroactiva"
        )
    ):
        raise HTTPException(status_code=409, detail="La obra ya tiene estimación retroactiva")
    return _estimar_historico(db, calculo_id, token)


def _estimar_historico(db: Session, calculo_id: int, token: str) -> CalculoHistoricoOut:
    estimacion_id = generar_retroactiva(
        db, calculo_id, lambda payload: pedir_al_core(payload, token)
    )
    if estimacion_id is None:
        return CalculoHistoricoOut(id=calculo_id)
    return CalculoHistoricoOut(
        id=calculo_id, estimacion_id=estimacion_id, estimacion_retroactiva="generada"
    )
