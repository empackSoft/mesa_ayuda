from sqlalchemy import or_
from schemas.user import UserCreate, UserUpdate
from security.password import hash_password, set_user_password
from sqlalchemy.orm import Session
from fastapi import HTTPException
from models.user import User
from models.location import Location
from models.department import Department

VALID_ROLES = [
    "user",
    "support",
    "admin"
]


def get_users(db: Session):
    return (
        db.query(User)
        .order_by(User.id.desc())
        .all()
    )


def _mention_item(u, suggested=False):
    return {
        "id": u.id,
        "name": u.name,
        "email": u.email,
        "role": u.role,
        "location_name": u.location.name if u.location else None,
        "can_authorize": bool(u.can_authorize),
        "suggested": suggested,
    }


def search_users_for_mention(db: Session, q: str, limit: int = 8, suggested=()):
    """
    Buscador del @: usuarios activos por nombre o correo (al menos 2 letras).
    `suggested`: supervisores del ticket que pueden autorizar; van primero (y solos si aún no se escribe).
    """
    q = (q or "").strip().lstrip("@")
    low = q.lower()
    first = [
        _mention_item(u, True) for u in suggested
        if not low or low in u.name.lower() or low in (u.email or "").lower()
    ]
    if len(q) < 2:
        return first[:limit]
    pattern = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    users = (
        db.query(User)
        .filter(
            User.is_active == True,  # noqa: E712
            or_(User.name.ilike(pattern, escape="\\"), User.email.ilike(pattern, escape="\\"))
        )
        .order_by(User.name.asc())
        .limit(limit)
        .all()
    )
    seen = {item["id"] for item in first}
    return (first + [_mention_item(u) for u in users if u.id not in seen])[:limit]


def get_staff_users(db: Session):
    return (
        db.query(User)
        .filter(
            User.role.in_(["support", "admin"]),
            User.is_active == True
        )
        .order_by(User.name.asc())
        .all()
    )


def get_requesters(db: Session):
    """Usuarios que han levantado al menos un ticket (activos o no), para filtrar la lista."""
    from models.location import Location
    from models.ticket import Ticket

    rows = (
        db.query(User.id, User.name, User.is_active, Location.name)
        .outerjoin(Location, Location.id == User.location_id)
        .filter(User.id.in_(db.query(Ticket.created_by_user_id).distinct()))
        .order_by(User.name.asc())
        .all()
    )
    return [
        {"id": uid, "name": name, "is_active": bool(active), "location_name": location}
        for uid, name, active, location in rows
    ]


def get_user_by_id(
        db: Session,
        user_id: int
):
    user = (
        db.query(User)
        .filter(User.id == user_id)
        .first()
    )

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="Usuario no encontrado"
        )

    return user


def get_user_by_email(
        db: Session,
        email: str
):
    return (
        db.query(User)
        .filter(User.email == email)
        .first()
    )


def ensure_location_exists(db: Session, location_id):
    if location_id is None:
        return

    if not db.query(Location).filter(Location.id == location_id).first():
        raise HTTPException(
            status_code=400,
            detail="La ubicación no existe"
        )


# Departamento obligatorio y activo (al editar se acepta el que ya tenía aunque esté inactivo)
def ensure_department_valid(db: Session, department_id, current_id=None):
    if department_id is None:
        raise HTTPException(
            status_code=400,
            detail="Elige el departamento del usuario"
        )

    department = db.query(Department).filter(Department.id == department_id).first()

    if department is None:
        raise HTTPException(
            status_code=400,
            detail="El departamento no existe"
        )

    if not department.is_active and department_id != current_id:
        raise HTTPException(
            status_code=400,
            detail="El departamento está desactivado"
        )


# Los tickets toman la ubicación de quien los levanta, así que un "user" siempre debe tener una
def ensure_user_has_location(role, location_id):
    if role == "user" and location_id is None:
        raise HTTPException(
            status_code=400,
            detail="Asigna una ubicación al usuario: sus tickets se registran con ella"
        )


def create_user(
        db: Session,
        user_data: UserCreate
):
    ensure_location_exists(db, user_data.location_id)
    ensure_user_has_location(user_data.role, user_data.location_id)
    ensure_department_valid(db, user_data.department_id)

    if user_data.role not in VALID_ROLES:
        raise HTTPException(
            status_code=400,
            detail="Rol inválido"
        )

    existing_user = get_user_by_email(
        db,
        user_data.email
    )

    if existing_user:
        raise HTTPException(
            status_code=400,
            detail="El correo ya está registrado"
        )

    user = User(
        name=user_data.name,
        email=user_data.email,
        password_hash=hash_password(user_data.password),
        role=user_data.role,
        location_id=user_data.location_id,
        can_authorize=user_data.can_authorize,
        department_id=user_data.department_id,
        is_active=True
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return user


def update_user(
        db: Session,
        user_id: int,
        user_data: UserUpdate,
        current_user=None
):
    user = get_user_by_id(
        db,
        user_id
    )

    data = user_data.model_dump(exclude_unset=True)

    # Un admin no puede quitarse su rol ni desactivarse (evita quedarse sin administradores)
    if current_user is not None and current_user.id == user.id:
        if "role" in data and data["role"] != user.role:
            raise HTTPException(
                status_code=400,
                detail="No puedes cambiar tu propio rol"
            )

        if data.get("is_active") is False:
            raise HTTPException(
                status_code=400,
                detail="No puedes desactivar tu propia cuenta"
            )

    if "location_id" in data:
        ensure_location_exists(db, data["location_id"])

    # Solo se valida si se toca el rol o la ubicación (los usuarios importados sin
    # ubicación se pueden seguir editando hasta que se les asigne una)
    if "location_id" in data or "role" in data:
        ensure_user_has_location(
            data.get("role", user.role),
            data.get("location_id", user.location_id)
        )

    if "department_id" in data:
        ensure_department_valid(db, data["department_id"], current_id=user.department_id)

    if "role" in data and data["role"] not in VALID_ROLES:
        raise HTTPException(
            status_code=400,
            detail="Rol inválido"
        )

    if "email" in data:
        existing_user = get_user_by_email(
            db,
            data["email"]
        )

        if existing_user and existing_user.id != user_id:
            raise HTTPException(
                status_code=400,
                detail="El correo ya está registrado"
            )

    if "password" in data:
        set_user_password(user, data.pop("password"))

    for field, value in data.items():
        setattr(user, field, value)

    db.commit()
    db.refresh(user)

    return user


def deactivate_user(
        db: Session,
        user_id: int,
        current_user=None
):
    user = get_user_by_id(
        db,
        user_id
    )

    if current_user is not None and current_user.id == user.id:
        raise HTTPException(
            status_code=400,
            detail="No puedes desactivar tu propia cuenta"
        )

    if user.is_active is False:
        raise HTTPException(
            status_code=400,
            detail="El usuario ya está inactivo"
        )

    user.is_active = False

    db.commit()
    db.refresh(user)

    return user