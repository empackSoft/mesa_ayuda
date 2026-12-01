from sqlalchemy.orm import Session
from fastapi import HTTPException

from services.notifyGroupService import validate_category_group

from models.incidencia import Incidencia
from models.subincidencia import Subincidencia
from models.location import Location

from schemas.incidencia import IncidenciaCreate, IncidenciaUpdate
from schemas.subincidencia import SubincidenciaCreate, SubincidenciaUpdate


def get_incidencias(db: Session):
    return (
        db.query(Incidencia)
        .order_by(Incidencia.name.asc())
        .all()
    )


def is_franchise_user(db: Session, user) -> bool:
    """Usuario final cuya ubicación es de tipo Franquicia."""
    if user is None or user.role != "user" or user.location_id is None:
        return False
    location = db.query(Location).filter(Location.id == user.location_id).first()
    return location is not None and location.type == "franchise"


def is_visible_to(db: Session, incidencia: Incidencia, user) -> bool:
    """Franquicias: solo categorías 'solo franquicias'. Demás usuarios: todas menos esas.
    Soporte y admin: todas."""
    if user is None or user.role != "user":
        return True
    return bool(incidencia.franchise_only) == is_franchise_user(db, user)


def get_active_incidencias(db: Session, user=None):
    query = db.query(Incidencia).filter(Incidencia.is_active == True)
    if user is not None and user.role == "user":
        query = query.filter(Incidencia.franchise_only == is_franchise_user(db, user))
    return query.order_by(Incidencia.name.asc()).all()


def get_incidencia_by_id(db: Session, incidencia_id: int):
    incidencia = (
        db.query(Incidencia)
        .filter(Incidencia.id == incidencia_id)
        .first()
    )

    if not incidencia:
        raise HTTPException(
            status_code=404,
            detail="Incidencia no encontrada"
        )

    return incidencia


def create_incidencia(db: Session, incidencia_data: IncidenciaCreate):
    validate_category_group(db, incidencia_data.notify_group)

    existing = (
        db.query(Incidencia)
        .filter(Incidencia.name == incidencia_data.name)
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=400,
            detail="La incidencia ya existe"
        )

    incidencia = Incidencia(
        name=incidencia_data.name,
        is_active=True,
        notify_group=incidencia_data.notify_group,
        franchise_only=incidencia_data.franchise_only
    )

    db.add(incidencia)
    db.commit()
    db.refresh(incidencia)

    return incidencia


def update_incidencia(
        db: Session,
        incidencia_id: int,
        incidencia_data: IncidenciaUpdate
):
    incidencia = get_incidencia_by_id(db, incidencia_id)

    data = incidencia_data.model_dump(exclude_unset=True)

    if "notify_group" in data:
        validate_category_group(db, data["notify_group"])

    for field, value in data.items():
        setattr(incidencia, field, value)

    db.commit()
    db.refresh(incidencia)

    return incidencia


def get_subincidencias(db: Session):
    return (
        db.query(Subincidencia)
        .order_by(Subincidencia.name.asc())
        .all()
    )


def get_subincidencia_by_id(db: Session, subincidencia_id: int):
    subincidencia = (
        db.query(Subincidencia)
        .filter(Subincidencia.id == subincidencia_id)
        .first()
    )

    if not subincidencia:
        raise HTTPException(
            status_code=404,
            detail="Subincidencia no encontrada"
        )

    return subincidencia


def get_subincidencias_by_incidencia(db: Session, incidencia_id: int):
    get_incidencia_by_id(db, incidencia_id)

    return (
        db.query(Subincidencia)
        .filter(Subincidencia.incidencia_id == incidencia_id)
        .filter(Subincidencia.is_active == True)
        .order_by(Subincidencia.name.asc())
        .all()
    )


def create_subincidencia(db: Session, subincidencia_data: SubincidenciaCreate):
    get_incidencia_by_id(db, subincidencia_data.incidencia_id)

    existing = (
        db.query(Subincidencia)
        .filter(Subincidencia.incidencia_id == subincidencia_data.incidencia_id)
        .filter(Subincidencia.name == subincidencia_data.name)
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=400,
            detail="La subincidencia ya existe para esta incidencia"
        )

    subincidencia = Subincidencia(
        incidencia_id=subincidencia_data.incidencia_id,
        name=subincidencia_data.name,
        is_active=True
    )

    db.add(subincidencia)
    db.commit()
    db.refresh(subincidencia)

    return subincidencia


def update_subincidencia(
        db: Session,
        subincidencia_id: int,
        subincidencia_data: SubincidenciaUpdate
):
    subincidencia = get_subincidencia_by_id(db, subincidencia_id)

    data = subincidencia_data.model_dump(exclude_unset=True)

    if "incidencia_id" in data:
        get_incidencia_by_id(db, data["incidencia_id"])

    for field, value in data.items():
        setattr(subincidencia, field, value)

    db.commit()
    db.refresh(subincidencia)

    return subincidencia