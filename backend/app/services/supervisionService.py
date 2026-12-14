from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from models.department import Department
from models.location import Location
from models.ticket import Ticket
from models.user import User
from models.userSupervision import UserSupervision

# Supervisión de tickets (ver models/userSupervision.py).
# El supervisor ve los tickets de su alcance como un mencionado: lee todo lo público,
# ve adjuntos y escribe en la conversación; no cambia estado, no cancela, no contesta la encuesta.
# El alcance se calcula al momento: al agregar una sucursal ve también sus tickets anteriores.

SCOPE_TYPES = ("location", "user", "department")
NOTIFY_LEVELS = ("none", "summary", "all")
LEVEL_ORDER = {"none": 0, "summary": 1, "all": 2}
MAX_SUPERVISIONS = 200

SCOPE_LABELS = {"location": "Ubicación", "user": "Persona", "department": "Departamento"}


def _rows(db: Session, user_id: int) -> list:
    return db.query(UserSupervision).filter(UserSupervision.supervisor_user_id == user_id).all()


def has_supervisions(db: Session, user_id: int) -> bool:
    return db.query(UserSupervision.id).filter(UserSupervision.supervisor_user_id == user_id).first() is not None


def ticket_condition(db: Session, user_id: int):
    """Condición SQL de 'tickets que supervisa este usuario', o None si no supervisa nada."""
    rows = _rows(db, user_id)
    ids = {t: [r.scope_id for r in rows if r.scope_type == t] for t in SCOPE_TYPES}
    conditions = []
    if ids["location"]:
        conditions.append(Ticket.location_id.in_(ids["location"]))
    if ids["user"]:
        conditions.append(Ticket.created_by_user_id.in_(ids["user"]))
    if ids["department"]:
        conditions.append(Ticket.created_by_user_id.in_(
            select(User.id).where(User.department_id.in_(ids["department"]))
        ))
    return or_(*conditions) if conditions else None


def _matches(row: UserSupervision, ticket: Ticket) -> bool:
    creator = ticket.created_by
    if row.scope_type == "location":
        return ticket.location_id is not None and row.scope_id == ticket.location_id
    if row.scope_type == "user":
        return row.scope_id == ticket.created_by_user_id
    if row.scope_type == "department":
        return creator is not None and creator.department_id == row.scope_id
    return False


def supervises_ticket(db: Session, ticket: Ticket, user) -> bool:
    if user is None:
        return False
    return any(_matches(r, ticket) for r in _rows(db, user.id))


def supervisors_for_ticket(db: Session, ticket: Ticket) -> list:
    """[(User, nivel de aviso)] de quienes supervisan el ticket (activos; el nivel más alto si hay varios)."""
    creator = ticket.created_by
    conditions = [
        (UserSupervision.scope_type == "user") & (UserSupervision.scope_id == ticket.created_by_user_id)
    ]
    if ticket.location_id is not None:
        conditions.append(
            (UserSupervision.scope_type == "location") & (UserSupervision.scope_id == ticket.location_id)
        )
    if creator is not None and creator.department_id is not None:
        conditions.append(
            (UserSupervision.scope_type == "department") & (UserSupervision.scope_id == creator.department_id)
        )
    rows = (
        db.query(UserSupervision, User)
        .join(User, User.id == UserSupervision.supervisor_user_id)
        .filter(or_(*conditions), User.is_active == True)  # noqa: E712
        .all()
    )
    best = {}
    for row, user in rows:
        if user.id == ticket.created_by_user_id:
            continue  # no se supervisa a sí mismo
        current = best.get(user.id)
        if current is None or LEVEL_ORDER[row.notify_level] > LEVEL_ORDER[current[1]]:
            best[user.id] = (user, row.notify_level)
    return list(best.values())


def supervisor_emails(db: Session, ticket: Ticket, event: str) -> list:
    """
    Correos de supervisores que deben recibir este aviso.
    event: "new" (ticket nuevo), "final" (cerrado o cancelado) o "update" (cualquier otro aviso público).
    """
    wanted = ("summary", "all") if event in ("new", "final") else ("all",)
    return [u.email for u, level in supervisors_for_ticket(db, ticket) if level in wanted and u.email]


def suggested_authorizers(db: Session, ticket: Ticket) -> list:
    """Supervisores del ticket que pueden autorizar: se sugieren primero en el buscador del @."""
    return [u for u, _ in supervisors_for_ticket(db, ticket) if u.can_authorize]


# ---------- Catálogo (admin) ----------

def _scope_name(db: Session, scope_type: str, scope_id: int):
    model = {"location": Location, "user": User, "department": Department}[scope_type]
    item = db.query(model).filter(model.id == scope_id).first()
    return item.name if item else None


def list_user_supervisions(db: Session, user_id: int) -> list:
    rows = (
        db.query(UserSupervision)
        .filter(UserSupervision.supervisor_user_id == user_id)
        .order_by(UserSupervision.scope_type, UserSupervision.id)
        .all()
    )
    return [
        {
            "scope_type": r.scope_type,
            "scope_id": r.scope_id,
            "scope_name": _scope_name(db, r.scope_type, r.scope_id) or f"#{r.scope_id} (ya no existe)",
            "notify_level": r.notify_level,
        }
        for r in rows
    ]


def set_user_supervisions(db: Session, user_id: int, items: list, current_user) -> list:
    """Reemplaza todo lo que supervisa el usuario por `items` ([{scope_type, scope_id, notify_level}])."""
    if db.query(User.id).filter(User.id == user_id).first() is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if len(items) > MAX_SUPERVISIONS:
        raise HTTPException(status_code=400, detail=f"Máximo {MAX_SUPERVISIONS} elementos supervisados")

    clean = {}
    for item in items:
        scope_type, scope_id, level = item.scope_type, item.scope_id, item.notify_level
        if scope_type not in SCOPE_TYPES:
            raise HTTPException(status_code=400, detail="Tipo de supervisión inválido")
        if level not in NOTIFY_LEVELS:
            raise HTTPException(status_code=400, detail="Nivel de aviso inválido")
        if scope_type == "user" and scope_id == user_id:
            raise HTTPException(status_code=400, detail="Un usuario no puede supervisarse a sí mismo")
        if _scope_name(db, scope_type, scope_id) is None:
            raise HTTPException(
                status_code=400,
                detail=f"{SCOPE_LABELS[scope_type]} #{scope_id} no existe"
            )
        clean[(scope_type, scope_id)] = level

    db.query(UserSupervision).filter(UserSupervision.supervisor_user_id == user_id).delete()
    for (scope_type, scope_id), level in clean.items():
        db.add(UserSupervision(
            supervisor_user_id=user_id, scope_type=scope_type, scope_id=scope_id,
            notify_level=level, created_by_user_id=current_user.id if current_user else None
        ))
    db.commit()
    return list_user_supervisions(db, user_id)


def supervisors_of_location(db: Session, location_id: int) -> list:
    """Nombres de quienes supervisan una ubicación (para el catálogo de Ubicaciones)."""
    return [
        name for (name,) in
        db.query(User.name)
        .join(UserSupervision, UserSupervision.supervisor_user_id == User.id)
        .filter(UserSupervision.scope_type == "location", UserSupervision.scope_id == location_id,
                User.is_active == True)  # noqa: E712
        .order_by(User.name)
        .all()
    ]


def supervision_filters(db: Session, user) -> dict:
    """Ubicaciones y solicitantes de los tickets que supervisa (filtros de "De mi equipo")."""
    condition = ticket_condition(db, user.id)
    if condition is None:
        return {"supervises": False, "locations": [], "requesters": []}
    base = db.query(Ticket).filter(condition, Ticket.created_by_user_id != user.id)
    locations = (
        db.query(Location.id, Location.name)
        .filter(Location.id.in_(base.with_entities(Ticket.location_id)))
        .order_by(Location.name)
        .all()
    )
    requesters = (
        db.query(User)
        .filter(User.id.in_(base.with_entities(Ticket.created_by_user_id)))
        .order_by(User.name)
        .all()
    )
    return {
        "supervises": True,
        "locations": [{"id": i, "name": n} for i, n in locations],
        "requesters": [
            {"id": u.id, "name": u.name, "is_active": u.is_active,
             "location_name": u.location.name if u.location else None}
            for u in requesters
        ],
    }


def supervisors_by_location(db: Session) -> dict:
    """{location_id: [nombres]} de supervisores activos (catálogo de Ubicaciones)."""
    rows = (
        db.query(UserSupervision.scope_id, User.name)
        .join(User, User.id == UserSupervision.supervisor_user_id)
        .filter(UserSupervision.scope_type == "location", User.is_active == True)  # noqa: E712
        .order_by(User.name)
        .all()
    )
    result = {}
    for location_id, name in rows:
        result.setdefault(location_id, []).append(name)
    return result
