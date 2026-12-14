from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload, object_session

from models.ticket import Ticket
from models.ticketComment import TicketComment
from models.ticketParticipant import TicketParticipant
from models.user import User
from services.emailService import send_email, build_ticket_link
from services.emailTemplates import render_ticket_email
from services.notificationService import create_notifications
from services.ticketHistoryService import create_history
from services.supervisionService import supervises_ticket

# Menciones con @ y autorizaciones de un ticket (ver models/ticketParticipant.py).
#
# Reglas:
# - Mencionan: quien levantó el ticket, soporte/admin, los ya mencionados y sus supervisores.
# - Piden autorización: los mismos, y solo a usuarios con "Puede autorizar tickets"
#   (users.can_authorize, lo activa un admin en Usuarios). A los demás mencionados solo se les avisa.
# - Si un mencionado con autorización pendiente se la pide a otra persona, la suya queda
#   "turnada" (la decide la nueva persona).
# - Mientras haya una autorización pendiente o rechazada, soporte no puede avanzar el ticket
#   (en progreso, pendiente, resuelto). Sí puede asignarlo, comentar, cerrarlo o cancelarlo.
# - "No autorizado" no cancela el ticket: se aclara en la conversación y se vuelve a pedir,
#   se retira la solicitud, o soporte/el solicitante lo cierran.

STAFF_ROLES = ("support", "admin")
BLOCKING = ("pending", "rejected")
FINAL_STATUSES = ("closed", "cancelled")
MAX_MENTIONS = 10

APPROVAL_LABELS = {
    "pending": "Pendiente",
    "approved": "Autorizado",
    "rejected": "No autorizado",
    "forwarded": "Turnado",
    "withdrawn": "Solicitud retirada",
}


# ---------- Consultas ----------

def find_participant(ticket: Ticket, user_id: int):
    return next((p for p in ticket.participants if p.user_id == user_id), None)


def is_staff(user) -> bool:
    return user is not None and user.role in STAFF_ROLES


def is_participant(ticket: Ticket, user) -> bool:
    return user is not None and find_participant(ticket, user.id) is not None


def has_guest_access(ticket: Ticket, user) -> bool:
    """Mencionado o supervisor: ve lo público y conversa, sin gestionar el ticket."""
    if user is None:
        return False
    if is_participant(ticket, user):
        return True
    db = object_session(ticket)
    return db is not None and supervises_ticket(db, ticket, user)


def authorization_state(ticket: Ticket):
    """'pending' | 'rejected' | 'approved' | None, de lo más a lo menos urgente."""
    statuses = {p.approval_status for p in ticket.participants}
    for state in ("pending", "rejected", "approved"):
        if state in statuses:
            return state
    return None


def blocking_participants(ticket: Ticket) -> list:
    return [p for p in ticket.participants if p.approval_status in BLOCKING]


def ensure_can_advance(ticket: Ticket):
    """Soporte no avanza el ticket mientras falte una autorización."""
    blocking = blocking_participants(ticket)
    if not blocking:
        return
    pending = [p.user.name for p in blocking if p.approval_status == "pending"]
    rejected = [p.user.name for p in blocking if p.approval_status == "rejected"]
    if pending:
        detail = f"El ticket espera la autorización de {', '.join(pending)}"
    else:
        detail = (
            f"{', '.join(rejected)} no autorizó el ticket. Aclara en la conversación y vuelve a "
            f"pedir la autorización, o retira la solicitud"
        )
    raise HTTPException(status_code=400, detail=detail)


def ensure_ticket_view(ticket: Ticket, current_user):
    """Ver el ticket, su conversación pública y sus adjuntos: dueño, staff, mencionado o supervisor."""
    if current_user is None or is_staff(current_user):
        return
    if ticket.created_by_user_id == current_user.id or has_guest_access(ticket, current_user):
        return
    raise HTTPException(status_code=403, detail="No tienes acceso a este ticket")


def participant_response(p: TicketParticipant) -> dict:
    return {
        "user_id": p.user_id,
        "name": p.user.name if p.user else None,
        "email": p.user.email if p.user else None,
        "role": p.user.role if p.user else None,
        "location_name": p.user.location.name if p.user and p.user.location else None,
        "approval_status": p.approval_status,
        "approval_requested_by_user_id": p.approval_requested_by_user_id,
        "approval_requested_by_name": p.requested_by.name if p.requested_by else None,
        "approval_requested_at": p.approval_requested_at,
        "decided_at": p.decided_at,
        "decision_comment": p.decision_comment,
    }


# ---------- Avisos ----------

def _notify_users(db: Session, ticket: Ticket, users: list, subject: str, message: str, actor):
    """Correo y campanita solo para estas personas (no al resto del ticket)."""
    for user in users:
        if not user.email:
            continue
        html = render_ticket_email(
            ticket,
            title=subject,
            message=message,
            status_label=_status_label(ticket.status),
            link=build_ticket_link(ticket.id),
            greeting_name=user.name,
            is_new=True  # lleva la descripción: el mencionado aún no conoce el ticket
        )
        body = (
            f"{message}\n\n"
            f"Ticket: #{ticket.id}\n"
            f"Levantado por: {ticket.created_by.name if ticket.created_by else '—'}\n"
            f"Descripción:\n{ticket.description}\n\n"
            f"Puedes verlo aquí: {build_ticket_link(ticket.id)}\n\n"
            f"Sistema Mesa de Ayuda EmPack"
        )
        send_email(to=[user.email], subject=f"Ticket #{ticket.id} · {subject}", body=body, html=html)

    create_notifications(
        db,
        emails=[u.email for u in users if u.email],
        ticket_id=ticket.id,
        title=f"Ticket #{ticket.id} · {subject}",
        body=message[:300],
        exclude_user_id=actor.id if actor else None,
        kind="ticket_update"
    )


def notify_internal_mentions(db: Session, ticket: Ticket, actor, user_ids: list, comment_body: str) -> list:
    """
    Menciones en una nota interna: solo entre Soporte y Admin (ya ven todo el ticket).
    No los agrega como participantes ni pide autorización; solo les avisa (correo + campanita).
    """
    ids = list(dict.fromkeys(user_ids))
    if not ids:
        return []
    if len(ids) > MAX_MENTIONS:
        raise HTTPException(status_code=400, detail=f"Máximo {MAX_MENTIONS} personas por mensaje")
    if actor.id in ids:
        raise HTTPException(status_code=400, detail="No puedes mencionarte a ti mismo")
    users = db.query(User).filter(User.id.in_(ids), User.is_active == True).all()  # noqa: E712
    if len(users) != len(ids):
        raise HTTPException(status_code=400, detail="Alguna de las personas mencionadas no existe o está inactiva")
    not_staff = [u.name for u in users if u.role not in STAFF_ROLES]
    if not_staff:
        raise HTTPException(
            status_code=400,
            detail="En una nota interna solo puedes mencionar a Soporte o Admin: " + ", ".join(not_staff)
        )

    excerpt = comment_body.strip()
    if len(excerpt) > 500:
        excerpt = excerpt[:500] + "…"
    _notify_users(
        db, ticket, users, f"{actor.name} te mencionó en una nota interna",
        f"{actor.name} te mencionó en una nota interna del ticket #{ticket.id}.\n\nNota: {excerpt}",
        actor
    )
    print(f"[MENCIONES] Ticket #{ticket.id}: {actor.name} mencionó en nota interna a "
          f"{', '.join(u.name for u in users)}")
    return users


def _status_label(status: str) -> str:
    # Import local: ticketNotifyService importa modelos que a su vez cargan este módulo
    from services.ticketNotifyService import STATUS_LABELS
    return STATUS_LABELS.get(status, status)


def participant_emails(ticket: Ticket, exclude_user_ids=()) -> list:
    """Correos de los mencionados para avisarles de lo que pasa en el ticket."""
    return [
        p.user.email for p in ticket.participants
        if p.user and p.user.email and p.user.is_active and p.user_id not in exclude_user_ids
        and p.approval_status != "withdrawn"
    ]


# ---------- Mencionar y pedir autorización ----------

def can_mention(ticket: Ticket, user) -> bool:
    return is_staff(user) or ticket.created_by_user_id == user.id or has_guest_access(ticket, user)


def add_mentions(
        db: Session,
        ticket: Ticket,
        actor,
        user_ids: list,
        request_authorization: bool,
        comment_body: str
) -> list:
    """
    Agrega a los mencionados como participantes y les avisa. Con request_authorization
    les pide autorizar. Regresa los participantes tocados. No hace commit del comentario:
    se llama después de guardarlo.
    """
    user_ids = list(dict.fromkeys(int(u) for u in user_ids))  # sin repetidos, en orden
    if not user_ids:
        return []

    if not can_mention(ticket, actor):
        raise HTTPException(status_code=403, detail="No puedes mencionar personas en este ticket")

    if ticket.created_by_user_id in user_ids:
        if request_authorization:
            raise HTTPException(
                status_code=400,
                detail="Quien levantó el ticket no puede autorizar su propio ticket"
            )
        # Ya recibe todos los avisos de su ticket: no se agrega como participante
        user_ids = [u for u in user_ids if u != ticket.created_by_user_id]
        if not user_ids:
            return []

    if len(user_ids) > MAX_MENTIONS:
        raise HTTPException(status_code=400, detail=f"Puedes mencionar máximo {MAX_MENTIONS} personas a la vez")

    users = db.query(User).filter(User.id.in_(user_ids), User.is_active == True).all()  # noqa: E712
    if len(users) != len(user_ids):
        raise HTTPException(status_code=400, detail="Alguna persona mencionada no existe o está inactiva")

    if actor.id in user_ids:
        raise HTTPException(status_code=400, detail="No puedes mencionarte a ti mismo")

    # La autorización solo se pide a quien tiene el permiso; a los demás solo se les menciona
    approvers = [u for u in users if u.can_authorize] if request_authorization else []
    if request_authorization and not approvers:
        raise HTTPException(
            status_code=400,
            detail="Ninguna de las personas mencionadas puede autorizar tickets. "
                   "Un administrador activa ese permiso en Usuarios."
        )
    approver_ids = {u.id for u in approvers}

    now = datetime.utcnow()
    touched = []
    for user in users:
        participant = find_participant(ticket, user.id)
        if participant is None:
            participant = TicketParticipant(ticket_id=ticket.id, user_id=user.id, added_by_user_id=actor.id)
            db.add(participant)
            ticket.participants.append(participant)
            create_history(db, ticket.id, actor.id, "MENTION", None, str(user.id))

        if user.id in approver_ids and participant.approval_status not in ("pending", "approved"):
            participant.approval_status = "pending"
            participant.approval_requested_by_user_id = actor.id
            participant.approval_requested_at = now
            participant.decided_at = None
            participant.decision_comment = None
            create_history(db, ticket.id, actor.id, "AUTH_REQUEST", None, str(user.id))

        touched.append(participant)

    # Turnar: el mencionado que tenía la autorización pendiente se la pasa a otra persona
    own = find_participant(ticket, actor.id)
    if approvers and own is not None and own.approval_status == "pending":
        own.approval_status = "forwarded"
        own.decided_at = now
        create_history(
            db, ticket.id, actor.id, "AUTH_FORWARD", None, ",".join(str(u.id) for u in approvers)
        )

    db.commit()

    excerpt = comment_body.strip()
    if len(excerpt) > 500:
        excerpt = excerpt[:500] + "…"
    mentioned_only = [u for u in users if u.id not in approver_ids]
    if approvers:
        _notify_users(
            db, ticket, approvers, "Solicitud de autorización",
            f"{actor.name} te pide autorizar el ticket #{ticket.id}.\n\n"
            f"Mensaje: {excerpt}\n\n"
            f"Entra al ticket para revisarlo y responder Autorizar o No autorizar.",
            actor
        )
    if mentioned_only:
        _notify_users(
            db, ticket, mentioned_only, f"{actor.name} te mencionó",
            f"{actor.name} te mencionó en el ticket #{ticket.id}.\n\nMensaje: {excerpt}",
            actor
        )

    print(f"[MENCIONES] Ticket #{ticket.id}: {actor.name} mencionó a {', '.join(u.name for u in users)}"
          f"{' (pide autorización a ' + ', '.join(u.name for u in approvers) + ')' if approvers else ''}")
    return touched


# ---------- Decidir, retirar ----------

def _load_ticket(db: Session, ticket_id: int) -> Ticket:
    ticket = (
        db.query(Ticket)
        .options(joinedload(Ticket.participants))
        .filter(Ticket.id == ticket_id)
        .first()
    )
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket no encontrado")
    return ticket


def decide(db: Session, ticket_id: int, approve: bool, comment: str, current_user):
    ticket = _load_ticket(db, ticket_id)

    if ticket.status in FINAL_STATUSES:
        raise HTTPException(status_code=400, detail="El ticket ya está cerrado o cancelado")

    participant = find_participant(ticket, current_user.id)
    if participant is None or participant.approval_status != "pending":
        raise HTTPException(status_code=403, detail="No tienes una autorización pendiente en este ticket")

    if not current_user.can_authorize:
        raise HTTPException(
            status_code=403,
            detail="Tu cuenta no tiene permiso para autorizar tickets. Soporte puede retirar la solicitud."
        )

    comment = (comment or "").strip() or None
    if not approve and not comment:
        raise HTTPException(status_code=400, detail="Escribe el motivo para no autorizar")

    participant.approval_status = "approved" if approve else "rejected"
    participant.decided_at = datetime.utcnow()
    participant.decision_comment = comment

    # Queda también en la conversación, para que todos vean la decisión y su motivo
    text = "Autorizado." if approve else "No autorizado."
    if comment:
        text += f"\n\n{comment}"
    db.add(TicketComment(ticket_id=ticket.id, user_id=current_user.id, body=text, is_internal=False))
    db.commit()

    create_history(
        db, ticket.id, current_user.id, "AUTH_APPROVED" if approve else "AUTH_REJECTED", None, comment
    )

    from services.ticketNotifyService import notify_ticket  # import local (ciclo de módulos)
    verb = "autorizó" if approve else "no autorizó"
    notify_ticket(
        db, ticket,
        subject="Autorizado" if approve else "No autorizado",
        message=(
            f"{current_user.name} {verb} el ticket #{ticket.id}."
            + (f"\n\nComentario: {comment}" if comment else "")
        ),
        actor=current_user
    )
    return ticket


def withdraw(db: Session, ticket_id: int, user_id: int, current_user):
    ticket = _load_ticket(db, ticket_id)

    if ticket.status in FINAL_STATUSES:
        raise HTTPException(status_code=400, detail="El ticket ya está cerrado o cancelado")

    participant = find_participant(ticket, user_id)
    if participant is None or participant.approval_status not in BLOCKING:
        raise HTTPException(status_code=400, detail="No hay una solicitud de autorización que retirar")

    if not (is_staff(current_user) or participant.approval_requested_by_user_id == current_user.id):
        raise HTTPException(
            status_code=403,
            detail="Solo soporte o quien pidió la autorización puede retirarla"
        )

    participant.approval_status = "withdrawn"
    participant.decided_at = datetime.utcnow()
    db.commit()

    create_history(db, ticket.id, current_user.id, "AUTH_WITHDRAW", None, str(user_id))
    return ticket


def list_my_participations(db: Session, current_user, pending_only: bool):
    """Tickets donde me mencionaron; con pending_only, solo los que esperan mi autorización."""
    query = (
        db.query(Ticket)
        .join(TicketParticipant, TicketParticipant.ticket_id == Ticket.id)
        .filter(TicketParticipant.user_id == current_user.id)
    )
    if pending_only:
        query = query.filter(
            TicketParticipant.approval_status == "pending",
            Ticket.status.notin_(FINAL_STATUSES)
        )
    return query.order_by(Ticket.id.desc()).limit(200).all()
