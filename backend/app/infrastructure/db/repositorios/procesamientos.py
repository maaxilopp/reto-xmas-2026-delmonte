"""Consultas de archivos, procesamientos y horas reales confirmadas."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application.procesamientos import ProcesamientoVista, RegistroHorasVista
from app.infrastructure.db.models.archivo import Procesamiento
from app.infrastructure.db.models.calculo import Calculo, Item, RegistroHoras
from app.infrastructure.db.models.catalogo import Rol, Tarea


def _vista_procesamiento(procesamiento: Procesamiento) -> ProcesamientoVista:
    return ProcesamientoVista(
        id=procesamiento.id,
        calculo_id=procesamiento.calculo_id,
        archivo_id=procesamiento.archivo_id,
        tipo=procesamiento.tipo,
        estado=procesamiento.estado,
        resultado=procesamiento.resultado,
        error=procesamiento.error,
        creado_en=procesamiento.creado_en,
        terminado_en=procesamiento.terminado_en,
    )


def _vista_registro(registro: RegistroHoras) -> RegistroHorasVista:
    return RegistroHorasVista(
        item_id=registro.item_id,
        nro_registro=registro.nro_registro,
        tarea_id=registro.tarea_id,
        rol_id=registro.rol_id,
        horas=registro.horas,
        fecha=registro.fecha,
        fuente=registro.fuente,
        notas=registro.notas,
    )


class RepositorioProcesamientosSQL:
    def __init__(self, db: Session) -> None:
        self.db = db

    def obtener_estado_calculo(self, calculo_id: int) -> str | None:
        calculo = self.db.get(Calculo, calculo_id)
        return calculo.estado if calculo else None

    def crear_procesamiento(
        self,
        *,
        calculo_id: int | None,
        archivo_id: int | None,
        tipo: str,
        estado: str = "pendiente",
        resultado: dict[str, Any] | None = None,
    ) -> ProcesamientoVista:
        procesamiento = Procesamiento(
            calculo_id=calculo_id,
            archivo_id=archivo_id,
            tipo=tipo,
            estado=estado,
            resultado=resultado,
            terminado_en=datetime.now(UTC) if estado == "listo" else None,
        )
        self.db.add(procesamiento)
        self.db.flush()
        self.db.refresh(procesamiento)
        return _vista_procesamiento(procesamiento)

    def listar_procesamientos_de_calculo(self, calculo_id: int) -> list[ProcesamientoVista]:
        consulta = (
            select(Procesamiento)
            .where(Procesamiento.calculo_id == calculo_id)
            .order_by(Procesamiento.creado_en.desc(), Procesamiento.id.desc())
        )
        return [_vista_procesamiento(p) for p in self.db.scalars(consulta).all()]

    def obtener_procesamiento(
        self, procesamiento_id: int, *, bloquear: bool = False
    ) -> ProcesamientoVista | None:
        procesamiento = self.db.get(Procesamiento, procesamiento_id, with_for_update=bloquear)
        return _vista_procesamiento(procesamiento) if procesamiento else None

    def obtener_calculo_de_procesamiento(self, procesamiento_id: int) -> int | None:
        procesamiento = self.db.get(Procesamiento, procesamiento_id)
        return procesamiento.calculo_id if procesamiento else None

    def obtener_item(self, item_id: int, *, bloquear: bool = False) -> dict[str, Any] | None:
        item = self.db.get(Item, item_id, with_for_update=bloquear)
        if item is None:
            return None
        calculo = self.db.get(Calculo, item.calculo_id)
        return {
            "id": item.id,
            "calculo_id": item.calculo_id,
            "calculo_estado": calculo.estado if calculo else None,
        }

    def existe_tarea(self, tarea_id: int) -> bool:
        return self.db.get(Tarea, tarea_id) is not None

    def existe_rol(self, rol_id: int) -> bool:
        return self.db.get(Rol, rol_id) is not None

    def catalogo_tareas_y_roles(self) -> tuple[dict[str, int], dict[str, int]]:
        tareas = self.db.execute(select(Tarea.nombre, Tarea.id).where(Tarea.activa))
        roles = self.db.execute(select(Rol.nombre, Rol.id).where(Rol.activo))
        return {n: i for n, i in tareas}, {n: i for n, i in roles}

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
        ultimo_nro = self.db.scalar(
            select(func.max(RegistroHoras.nro_registro)).where(RegistroHoras.item_id == item_id)
        )
        registro = RegistroHoras(
            item_id=item_id,
            nro_registro=int(ultimo_nro or 0) + 1,
            tarea_id=tarea_id,
            rol_id=rol_id,
            horas=horas,
            fecha=fecha,
            fuente="audio",
            es_medido=True,
            notas=notas,
        )
        self.db.add(registro)
        self.db.flush()
        return _vista_registro(registro)

    def marcar_procesando(self, procesamiento_id: int) -> None:
        procesamiento = self.db.get(Procesamiento, procesamiento_id)
        if procesamiento is not None:
            procesamiento.estado = "procesando"

    def marcar_listo(self, procesamiento_id: int, resultado: dict[str, Any]) -> None:
        procesamiento = self.db.get(Procesamiento, procesamiento_id)
        if procesamiento is not None:
            procesamiento.estado = "listo"
            procesamiento.resultado = resultado
            procesamiento.terminado_en = datetime.now(UTC)

    def marcar_error(self, procesamiento_id: int, mensaje: str) -> None:
        procesamiento = self.db.get(Procesamiento, procesamiento_id)
        if procesamiento is not None:
            procesamiento.estado = "error"
            procesamiento.error = mensaje
            procesamiento.terminado_en = datetime.now(UTC)

    def marcar_confirmado(self, procesamiento_id: int) -> None:
        procesamiento = self.db.get(Procesamiento, procesamiento_id)
        if procesamiento is not None:
            procesamiento.estado = "confirmado"
            procesamiento.terminado_en = datetime.now(UTC)

    def actualizar_resultado(
        self, procesamiento_id: int, resultado: dict[str, Any]
    ) -> ProcesamientoVista:
        procesamiento = self.db.get_one(Procesamiento, procesamiento_id)
        procesamiento.resultado = resultado
        self.db.flush()
        self.db.refresh(procesamiento)
        return _vista_procesamiento(procesamiento)

    def eliminar_procesamiento(self, procesamiento_id: int) -> None:
        self.db.delete(self.db.get_one(Procesamiento, procesamiento_id))

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()
