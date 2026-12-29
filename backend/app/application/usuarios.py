"""Casos de uso para la administración de usuarios de la oficina."""

import secrets

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.application import auth
from app.application.errores import Conflicto, DatosInvalidos, NoEncontrado
from app.core.seguridad import hashear_password
from app.domain.cedula import normalizar_cedula
from app.infrastructure.db.models import Usuario

# Alfabeto sin I, L ni O para reducir confusiones al dictar la clave.
_ALFABETO_PASSWORD = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_LARGO_PASSWORD_TEMPORAL = 12


def generar_password_temporal() -> str:
    return "".join(secrets.choice(_ALFABETO_PASSWORD) for _ in range(_LARGO_PASSWORD_TEMPORAL))


def listar(db: Session, page: int, size: int) -> dict:
    total = db.scalar(select(func.count()).select_from(Usuario)) or 0
    items = db.scalars(
        select(Usuario).order_by(Usuario.id).offset((page - 1) * size).limit(size)
    ).all()
    return {"items": items, "total": total, "page": page, "size": size}


def crear(db: Session, cedula: str, nombre: str) -> tuple[Usuario, str]:
    try:
        cedula = normalizar_cedula(cedula)
    except ValueError as e:
        raise DatosInvalidos(str(e)) from None
    if db.scalar(select(Usuario.id).where(Usuario.cedula == cedula)) is not None:
        raise Conflicto("Ya existe un usuario con esa cédula")

    password_temporal = generar_password_temporal()
    usuario = Usuario(
        cedula=cedula,
        nombre=nombre,
        password_hash=hashear_password(password_temporal),
        activo=True,
        es_admin=False,
        debe_cambiar_password=True,
    )
    db.add(usuario)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.scalar(select(Usuario.id).where(Usuario.cedula == cedula)) is not None:
            raise Conflicto("Ya existe un usuario con esa cédula") from None
        raise
    db.refresh(usuario)
    return usuario, password_temporal


def cambiar_estado(db: Session, usuario_id: int, activo: bool, admin_id: int) -> Usuario:
    usuario = db.get(Usuario, usuario_id)
    if usuario is None:
        raise NoEncontrado("Usuario no encontrado")
    if usuario_id == admin_id and not activo:
        raise Conflicto("No puedes desactivar tu propio usuario")
    usuario.activo = activo
    db.commit()
    db.refresh(usuario)
    return usuario


def nueva_password(db: Session, usuario_id: int) -> tuple[Usuario, str]:
    usuario = db.get(Usuario, usuario_id)
    if usuario is None:
        raise NoEncontrado("Usuario no encontrado")
    password_temporal = generar_password_temporal()
    usuario.password_hash = hashear_password(password_temporal)
    usuario.debe_cambiar_password = True
    db.commit()
    auth.limpiar_intentos_fallidos(usuario.cedula)
    db.refresh(usuario)
    return usuario, password_temporal
