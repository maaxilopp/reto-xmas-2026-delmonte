"""Casos de uso de transcripciones y horas reales confirmadas."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Protocol

from app.application.errores import Conflicto, NoEncontrado
from app.domain.transcripcion import identificar_horas


class CalculoNoEncontradoError(Exception):
    """El cálculo al que se quiere asociar la transcripción no existe."""


class ProcesamientoNoEncontradoError(Exception):
    """No existe el procesamiento solicitado."""


class EstadoProcesamientoInvalidoError(Exception):
    """El procesamiento no está en un estado que permita confirmar horas."""


class CalculoCerradoError(Exception):
    """El cálculo está terminado o rechazado y no admite horas nuevas."""


class ItemNoEncontradoError(Exception):
    """El ítem indicado no existe."""


class ItemNoPerteneceAlCalculoError(Exception):
    """El ítem no pertenece al cálculo asociado al procesamiento."""


class TareaNoEncontradaError(Exception):
    """La tarea indicada no existe."""


class RolNoEncontradoError(Exception):
    """El rol indicado no existe."""


@dataclass(frozen=True)
class ProcesamientoVista:
    id: int
    calculo_id: int | None
    archivo_id: int | None
    tipo: str
    estado: str
    resultado: dict[str, Any] | None
    error: str | None
    creado_en: datetime
    terminado_en: datetime | None


@dataclass(frozen=True)
class RegistroHorasVista:
    item_id: int
    nro_registro: int
    tarea_id: int | None
    rol_id: int | None
    horas: Decimal
    fecha: date
    fuente: str
    notas: str | None


class RepositorioProcesamientos(Protocol):
    def obtener_estado_calculo(self, calculo_id: int) -> str | None: ...

    def crear_procesamiento(
        self,
        *,
        calculo_id: int | None,
        archivo_id: int | None,
        tipo: str,
        estado: str,
        resultado: dict[str, Any] | None,
    ) -> ProcesamientoVista: ...

    def listar_procesamientos_de_calculo(self, calculo_id: int) -> list[ProcesamientoVista]: ...

    def obtener_procesamiento(
        self, procesamiento_id: int, *, bloquear: bool = False
    ) -> ProcesamientoVista | None: ...

    def obtener_calculo_de_procesamiento(self, procesamiento_id: int) -> int | None: ...

    def obtener_item(self, item_id: int, *, bloquear: bool = False) -> dict[str, Any] | None: ...

    def existe_tarea(self, tarea_id: int) -> bool: ...

    def existe_rol(self, rol_id: int) -> bool: ...

    def catalogo_tareas_y_roles(self) -> tuple[dict[str, int], dict[str, int]]:
        """Nombres de tareas y roles activos como {nombre: id}."""
        ...

    def crear_registro_horas(
        self,
        *,
        item_id: int,
        tarea_id: int | None,
        rol_id: int | None,
        horas: Decimal,
        fecha: date,
        notas: str | None,
    ) -> RegistroHorasVista: ...

    def marcar_procesando(self, procesamiento_id: int) -> None: ...

    def marcar_listo(self, procesamiento_id: int, resultado: dict[str, Any]) -> None: ...

    def marcar_error(self, procesamiento_id: int, mensaje: str) -> None: ...

    def marcar_confirmado(self, procesamiento_id: int) -> None: ...

    def actualizar_resultado(
        self, procesamiento_id: int, resultado: dict[str, Any]
    ) -> ProcesamientoVista: ...

    def eliminar_procesamiento(self, procesamiento_id: int) -> None: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...


def _resultado_texto(repo: RepositorioProcesamientos, texto: str) -> dict[str, Any]:
    try:
        tareas, roles = repo.catalogo_tareas_y_roles()
        datos = identificar_horas(texto, tareas, roles)
    except Exception:  # la propuesta es opcional: sin ella la oficina carga las horas a mano
        datos = []
    return {"transcripcion": texto, "datos_identificados": datos}


def _nota_editable(repo: RepositorioProcesamientos, procesamiento_id: int) -> ProcesamientoVista:
    nota = repo.obtener_procesamiento(procesamiento_id, bloquear=True)
    if nota is None or nota.tipo != "transcripcion_audio":
        raise NoEncontrado("El procesamiento no existe")
    if nota.estado == "confirmado":
        raise Conflicto("El procesamiento ya fue confirmado y no se puede modificar")
    return nota


def editar_procesamiento_texto(
    repo: RepositorioProcesamientos, procesamiento_id: int, texto: str
) -> ProcesamientoVista:
    """Reemplaza el texto de una nota no confirmada y regenera la propuesta de horas."""
    _nota_editable(repo, procesamiento_id)
    nota = repo.actualizar_resultado(procesamiento_id, _resultado_texto(repo, texto))
    repo.commit()
    return nota


def borrar_procesamiento(repo: RepositorioProcesamientos, procesamiento_id: int) -> None:
    _nota_editable(repo, procesamiento_id)
    repo.eliminar_procesamiento(procesamiento_id)
    repo.commit()


def crear_procesamiento_texto(
    repo: RepositorioProcesamientos, *, calculo_id: int, texto: str
) -> ProcesamientoVista:
    """Guarda como listo el texto ya transcripto por el navegador."""
    estado_calculo = repo.obtener_estado_calculo(calculo_id)
    if estado_calculo is None:
        raise CalculoNoEncontradoError(f"No existe el cálculo con id={calculo_id}")
    if estado_calculo in {"terminado", "rechazado"}:
        raise CalculoCerradoError(f"No se pueden agregar horas a un cálculo {estado_calculo}")
    procesamiento = repo.crear_procesamiento(
        calculo_id=calculo_id,
        archivo_id=None,
        tipo="transcripcion_audio",
        estado="listo",
        resultado=_resultado_texto(repo, texto),
    )
    repo.commit()
    return procesamiento


def crear_solicitud_importacion_historica(
    repo: RepositorioProcesamientos,
) -> ProcesamientoVista:
    """Crea un procesamiento pendiente para importar obras históricas (sin cálculo ni archivo)."""
    procesamiento = repo.crear_procesamiento(
        calculo_id=None,
        archivo_id=None,
        tipo="importacion_historica",
        estado="pendiente",
        resultado=None,
    )
    repo.commit()
    return procesamiento


def obtener_procesamiento(
    repo: RepositorioProcesamientos, procesamiento_id: int
) -> ProcesamientoVista | None:
    return repo.obtener_procesamiento(procesamiento_id)


def listar_procesamientos_de_calculo(
    repo: RepositorioProcesamientos, calculo_id: int
) -> list[ProcesamientoVista]:
    if repo.obtener_estado_calculo(calculo_id) is None:
        raise CalculoNoEncontradoError(f"No existe el cálculo con id={calculo_id}")
    return repo.listar_procesamientos_de_calculo(calculo_id)


def confirmar_procesamiento(
    repo: RepositorioProcesamientos,
    *,
    procesamiento_id: int,
    item_id: int,
    horas: Decimal,
    fecha: date,
    tarea_id: int | None = None,
    rol_id: int | None = None,
    notas: str | None = None,
) -> RegistroHorasVista:
    """Registra las horas reales confirmadas por el usuario recién en este paso."""
    # Se bloquea la fila: dos confirmaciones simultáneas no pueden crear dos registros.
    procesamiento = repo.obtener_procesamiento(procesamiento_id, bloquear=True)
    if procesamiento is None:
        raise ProcesamientoNoEncontradoError(
            f"No existe el procesamiento con id={procesamiento_id}"
        )
    if procesamiento.estado != "listo":
        raise EstadoProcesamientoInvalidoError(
            f"El procesamiento está en estado '{procesamiento.estado}'; se requiere 'listo'"
        )

    calculo_id = repo.obtener_calculo_de_procesamiento(procesamiento_id)
    # Se bloquea el ítem: serializa la asignación de nro_registro.
    item = repo.obtener_item(item_id, bloquear=True)
    if item is None:
        raise ItemNoEncontradoError(f"No existe el ítem con id={item_id}")
    if calculo_id is None or item.get("calculo_id") != calculo_id:
        raise ItemNoPerteneceAlCalculoError(
            "El ítem no pertenece al cálculo asociado al procesamiento"
        )
    if item.get("calculo_estado") in {"terminado", "rechazado"}:
        raise CalculoCerradoError(
            f"No se pueden agregar horas a un cálculo {item['calculo_estado']}"
        )

    if tarea_id is not None and not repo.existe_tarea(tarea_id):
        raise TareaNoEncontradaError(f"No existe la tarea con id={tarea_id}")
    if rol_id is not None and not repo.existe_rol(rol_id):
        raise RolNoEncontradoError(f"No existe el rol con id={rol_id}")

    registro = repo.crear_registro_horas(
        item_id=item_id,
        tarea_id=tarea_id,
        rol_id=rol_id,
        horas=horas,
        fecha=fecha,
        notas=notas,
    )
    repo.marcar_confirmado(procesamiento_id)
    repo.commit()
    return registro
