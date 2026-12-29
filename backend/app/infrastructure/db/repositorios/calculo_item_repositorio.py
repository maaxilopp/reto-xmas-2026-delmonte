from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.infrastructure.db.models.calculo import Calculo, Item, Lleva
from app.infrastructure.db.models.catalogo import Material, TipoTrabajo


class CalculoItemRepositorio:
    def __init__(self, db: Session) -> None:
        self.db = db

    def obtener_calculo(self, calculo_id: int) -> Calculo | None:
        return self.db.scalar(select(Calculo).where(Calculo.id == calculo_id).with_for_update())

    def obtener_tipo_trabajo(self, tipo_trabajo_id: int) -> TipoTrabajo | None:
        return self.db.scalar(select(TipoTrabajo).where(TipoTrabajo.id == tipo_trabajo_id))

    def obtener_material(self, material_id: int) -> Material | None:
        return self.db.scalar(select(Material).where(Material.id == material_id))

    def obtener_item_en_calculo(self, calculo_id: int, item_id: int) -> Item | None:
        stmt = (
            select(Item)
            .options(selectinload(Item.materiales))
            .where(Item.id == item_id, Item.calculo_id == calculo_id)
        )
        item = self.db.scalar(stmt)
        if item is not None and item.materiales:
            material_ids = [m.material_id for m in item.materiales]
            materiales_db = {
                mat.id: mat
                for mat in self.db.scalars(select(Material).where(Material.id.in_(material_ids)))
            }
            for asoc in item.materiales:
                if asoc.material_id in materiales_db:
                    asoc.material = materiales_db[asoc.material_id]
        return item

    def siguiente_nro_item(self, calculo_id: int) -> int:
        max_nro = self.db.scalar(
            select(func.max(Item.nro_item)).where(Item.calculo_id == calculo_id)
        )
        return (max_nro or 0) + 1

    def crear_item(
        self,
        *,
        calculo_id: int,
        tipo_trabajo_id: int,
        nombre: str,
        cantidad: int,
        complejidad: str = "intermedio",
        ancho_m: Decimal | None = None,
        alto_m: Decimal | None = None,
        proceso_soldadura: str | None = None,
        tipo_cordon: str | None = None,
        terminacion: str | None = None,
        tercerizado: list[str] | None = None,
        caracteristicas: dict[str, Any] | None = None,
        lleva_colocacion: bool = False,
        altura_colocacion_m: Decimal | None = None,
        peso_kg: Decimal | None = None,
        metros_perfil: Decimal | None = None,
        cantidad_barras: int | None = None,
        m2_chapa: Decimal | None = None,
        superficie_m2: Decimal | None = None,
        n_cortes: int | None = None,
        perforaciones: int | None = None,
        uniones: int | None = None,
        metros_soldadura: Decimal | None = None,
        cant_herrajes: int | None = None,
        anclajes: int | None = None,
        registro_completo: bool = False,
        uniones_manual: bool = False,
    ) -> Item:
        item = Item(
            calculo_id=calculo_id,
            nro_item=self.siguiente_nro_item(calculo_id),
            tipo_trabajo_id=tipo_trabajo_id,
            nombre=nombre,
            cantidad=cantidad,
            complejidad=complejidad,
            ancho_m=ancho_m,
            alto_m=alto_m,
            proceso_soldadura=proceso_soldadura,
            tipo_cordon=tipo_cordon,
            terminacion=terminacion,
            tercerizado=list(tercerizado or []),
            caracteristicas=dict(caracteristicas or {}),
            lleva_colocacion=lleva_colocacion,
            altura_colocacion_m=altura_colocacion_m,
            peso_kg=peso_kg,
            metros_perfil=metros_perfil,
            cantidad_barras=cantidad_barras,
            m2_chapa=m2_chapa,
            superficie_m2=superficie_m2,
            n_cortes=n_cortes,
            perforaciones=perforaciones,
            uniones=uniones,
            metros_soldadura=metros_soldadura,
            cant_herrajes=cant_herrajes,
            anclajes=anclajes,
            registro_completo=registro_completo,
            uniones_manual=uniones_manual,
        )
        self.db.add(item)
        self.db.commit()
        item_creado = self.obtener_item_en_calculo(calculo_id, item.id)
        assert item_creado is not None
        return item_creado

    def asociar_o_actualizar_material(
        self, item: Item, material_id: int, cantidad: Decimal
    ) -> Lleva:
        existente = next((m for m in item.materiales if m.material_id == material_id), None)
        if existente is not None:
            existente.cantidad = cantidad
            self.db.flush()
            return existente

        asociacion = Lleva(
            item_id=item.id,
            material_id=material_id,
            cantidad=cantidad,
        )
        self.db.add(asociacion)
        self.db.flush()
        self.db.refresh(item)
        return asociacion

    def guardar_derivados(self, item: Item, valores: dict[str, Any]) -> Item:
        for campo, valor in valores.items():
            setattr(item, campo, valor)
        self.db.commit()
        item_guardado = self.obtener_item_en_calculo(item.calculo_id, item.id)
        assert item_guardado is not None
        return item_guardado
