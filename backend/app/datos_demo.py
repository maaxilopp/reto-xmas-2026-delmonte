"""Carga cálculos inventados para mostrar el listado. Solo para desarrollo y demos.

    docker compose exec api uv run --no-dev python -m app.datos_demo

Se puede correr varias veces: si ya están cargados, no hace nada.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.infrastructure.db.models import (
    Calculo,
    DetalleEstimacion,
    Estimacion,
    Item,
    RegistroHoras,
    Rol,
    Tarea,
    TipoTrabajo,
    Usuario,
)
from app.infrastructure.db.session import SessionLocal

CEDULA = "12345672"  # válida, la misma que usa el front en su modo de prueba

# nombre, referencia, fecha, estado, distancia en km, tipo, horas estimadas de soldadura y
# pintura (None: todavía no se estimó), horas reales cargadas
CALCULOS = [
    ("Portón corredizo de garage", 1, date(2026, 12, 9), "en_cotizacion", 12, "porton", (22, 6), 0),
    ("Reja para ventanal", 2, date(2026, 12, 4), "en_cotizacion", 5, "reja", None, 0),
    ("Escalera recta con descanso", 3, date(2026, 11, 26), "aprobado", 18, "escalera", (48, 9), 0),
    ("Baranda de balcón", 4, date(2026, 11, 12), "en_curso", 8, "baranda", (16, 4), 9),
    (
        "Frente de parrillero",
        5,
        date(2026, 10, 30),
        "en_curso",
        22,
        "frente_parrillero",
        (14, 3),
        6,
    ),
    ("Puerta de chapa doble", 6, date(2026, 9, 15), "terminado", 3, "puerta", (18, 5), 27),
    ("Pérgola de jardín", 7, date(2026, 7, 2), "terminado", 30, "pergola", (30, 10), 37),
    ("Alero curvo de entrada", 8, date(2025, 11, 20), "rechazado", 15, "alero", (20, 5), 0),
]


def main() -> None:
    with SessionLocal() as db:
        if db.scalar(select(Usuario.id).where(Usuario.cedula == CEDULA)):
            print("Los datos de ejemplo ya estaban cargados.")
            return
        tipos = {t.codigo: t.id for t in db.scalars(select(TipoTrabajo))}
        tareas = {t.nombre: t.id for t in db.scalars(select(Tarea))}
        roles = {r.nombre: r.id for r in db.scalars(select(Rol))}
        # "!" no es un hash válido: con este usuario no se puede iniciar sesión.
        usuario = Usuario(nombre="Usuario demo", cedula=CEDULA, password_hash="!")
        db.add(usuario)
        db.flush()
        for nombre, nro, fecha, estado, km, tipo, estimadas, reales in CALCULOS:
            item = Item(nro_item=1, tipo_trabajo_id=tipos[tipo], nombre=nombre)
            calculo = Calculo(
                usuario_id=usuario.id,
                nombre=nombre,
                referencia=f"DEMO-{nro:03}",
                fecha=fecha,
                estado=estado,
                distancia_km=km,
                items=[item],
            )
            db.add(calculo)
            db.flush()
            if estimadas:
                soldadura, pintura = (Decimal(h) for h in estimadas)
                trabajos = [
                    ("soldadura", "oficial", soldadura),
                    ("pintura", "medio oficial", pintura),
                ]
                db.add(
                    Estimacion(
                        calculo_id=calculo.id,
                        margen_error_pct=10,
                        version_reglas="demo",
                        aviso="Horas inventadas para la demo.",
                        es_definitiva=estado != "en_cotizacion",
                        total_horas=soldadura + pintura,
                        detalles=[
                            DetalleEstimacion(
                                item_id=item.id,
                                tarea_id=tareas[tarea],
                                rol_id=roles[rol],
                                horas_reglas=horas / Decimal("1.1"),
                                horas_sugeridas=horas,
                            )
                            for tarea, rol, horas in trabajos
                        ],
                    )
                )
            if reales:
                db.add(
                    RegistroHoras(
                        item_id=item.id, nro_registro=1, horas=Decimal(reales), fecha=fecha
                    )
                )
        db.commit()
        print(f"Listo: {len(CALCULOS)} cálculos de ejemplo. Usuario demo: id {usuario.id}.")
        print(f"Para entrar con la cédula {CEDULA} hay que ponerle una contraseña: npm run usuario")


if __name__ == "__main__":
    main()
