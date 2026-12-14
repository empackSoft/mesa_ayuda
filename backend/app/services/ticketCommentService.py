from sqlalchemy.orm import Session
from fastapi import HTTPException

from models.ticket import Ticket
from models.ticketComment import TicketComment
from services.ticketHistoryService import create_history
from schemas.ticketComment import TicketCommentCreate
from services.ticketNotifyService import notify_ticket
from services.ticketParticipantService import add_mentions, has_guest_access, notify_internal_mentions

def find_ticket_or_404(db: Session, ticket_id: int):
    ticket = (
        db.query(Ticket)
        .filter(Ticket.id == ticket_id)
        .first()
    )

    if ticket is None:
        raise HTTPException(
            status_code=404,
            detail="Ticket no encontrado"
        )

    return ticket


ROLE_LABELS = {
    "user": "Usuario",
    "support": "Soporte",
    "admin": "Administrador",
}


def _excerpt_message(author, role, created_at, body, is_internal=False, is_new=False) -> dict:
    return {
        "author": author or "Usuario eliminado",
        "role": role,
        "created_at": created_at,
        "body": body,
        "is_internal": is_internal,
        "is_new": is_new,
    }


def build_conversation_excerpt(db: Session, ticket: Ticket, new_comment: TicketComment) -> dict:
    """
    Fragmento de la conversación para el correo de un comentario: el último mensaje
    de la otra parte (al que se está respondiendo) y el nuevo. La descripción del ticket
    cuenta como el primer mensaje del solicitante. Si el comentario es público,
    las notas internas no entran (el correo le llega al usuario).
    """
    query = db.query(TicketComment).filter(
        TicketComment.ticket_id == ticket.id,
        TicketComment.id != new_comment.id
    )
    if not new_comment.is_internal:
        query = query.filter(TicketComment.is_internal.is_(False))

    comments = query.order_by(TicketComment.id.asc()).all()

    creator = ticket.created_by
    thread = [_excerpt_message(
        creator.name if creator else None, "Solicitante", ticket.created_at, ticket.description
    )] + [
        _excerpt_message(
            c.user_name, ROLE_LABELS.get(c.user_role), c.created_at, c.body, is_internal=c.is_internal
        )
        for c in comments
    ]
    thread_authors = [ticket.created_by_user_id] + [c.user_id for c in comments]

    # Último mensaje de alguien distinto al autor; si no hay, el último del hilo
    previous_index = next(
        (i for i in range(len(thread) - 1, -1, -1) if thread_authors[i] != new_comment.user_id),
        len(thread) - 1
    )

    return {
        "older": previous_index > 0 or previous_index < len(thread) - 1,
        "messages": [
            thread[previous_index],
            _excerpt_message(
                new_comment.user_name, ROLE_LABELS.get(new_comment.user_role), new_comment.created_at,
                new_comment.body, is_internal=new_comment.is_internal, is_new=True
            ),
        ],
    }


def _validate_internal_mentions(db: Session, actor, user_ids: list) -> list:
    """Valida las menciones de una nota interna antes de guardarla (solo Soporte/Admin)."""
    from models.user import User
    ids = list(dict.fromkeys(user_ids))
    if actor.id in ids:
        raise HTTPException(status_code=400, detail="No puedes mencionarte a ti mismo")
    users = db.query(User).filter(User.id.in_(ids), User.is_active == True).all()  # noqa: E712
    if len(users) != len(ids):
        raise HTTPException(status_code=400, detail="Alguna de las personas mencionadas no existe o está inactiva")
    not_staff = [u.name for u in users if u.role not in ("support", "admin")]
    if not_staff:
        raise HTTPException(
            status_code=400,
            detail="En una nota interna solo puedes mencionar a Soporte o Admin: " + ", ".join(not_staff)
        )
    return users


def create_comment(
        db: Session,
        ticket_id: int,
        comment_data: TicketCommentCreate,
        current_user
):
    ticket = find_ticket_or_404(db, ticket_id)

    # Bloquear comentarios en tickets cerrados o cancelados
    if ticket.status in ["closed", "cancelled"]:
        raise HTTPException(
            status_code=400,
            detail="No se puede comentar en un ticket cerrado o cancelado"
        )

    is_internal = comment_data.is_internal

    # Reglas por rol
    if current_user.role == "user":
        # El usuario comenta en SUS tickets, en los que lo mencionaron o en los que supervisa
        if ticket.created_by_user_id != current_user.id and not has_guest_access(ticket, current_user):
            raise HTTPException(
                status_code=403,
                detail="No puedes comentar en un ticket que no es tuyo"
            )

        # El usuario solo puede escribir comentarios públicos
        if is_internal:
            raise HTTPException(
                status_code=403,
                detail="No tienes permiso para escribir comentarios internos"
            )

    mention_ids = comment_data.mention_user_ids or []
    if comment_data.request_authorization and is_internal:
        raise HTTPException(
            status_code=400,
            detail="La autorización se pide en un mensaje público, no en una nota interna"
        )
    if comment_data.request_authorization and not mention_ids:
        raise HTTPException(
            status_code=400,
            detail="Menciona con @ a quien debe autorizar"
        )

    # Primero las menciones: si alguna no es válida, no se guarda el comentario.
    # En notas internas solo se menciona a Soporte/Admin y se les avisa aparte (al guardar).
    internal_mentioned = []
    if is_internal:
        mentioned = []
        if mention_ids:
            internal_mentioned = _validate_internal_mentions(db, current_user, mention_ids)
    else:
        mentioned = add_mentions(
            db, ticket, current_user, mention_ids, comment_data.request_authorization, comment_data.body
        )

    new_comment = TicketComment(
        ticket_id=ticket.id,
        user_id=current_user.id,
        body=comment_data.body,
        is_internal=is_internal
    )

    db.add(new_comment)
    db.commit()
    db.refresh(new_comment)

    if internal_mentioned:
        notify_internal_mentions(db, ticket, current_user, [u.id for u in internal_mentioned], comment_data.body)

    create_history(
        db=db,
        ticket_id=ticket.id,
        user_id=current_user.id,
        action="COMMENT",
        old_value=None,
        new_value="Comentario interno" if is_internal else "Comentario público"
    )

    # Notificación por correo: las notas internas NUNCA llegan al usuario
    kind = "Nota interna" if is_internal else "Nuevo comentario"
    notify_ticket(
        db, ticket,
        subject=f"{kind} de {current_user.name}",
        message=(
            f"{current_user.name} agregó una nota interna al ticket #{ticket.id}."
            if is_internal
            else f"{current_user.name} escribió en el ticket #{ticket.id}."
        ),
        include_creator=not is_internal,
        actor=current_user,
        conversation=build_conversation_excerpt(db, ticket, new_comment),
        # Los mencionados en este mensaje ya recibieron su propio aviso
        skip_participant_ids=[p.user_id for p in mentioned],
        skip_emails=[u.email for u in internal_mentioned]
    )

    return new_comment


def list_comments(
        db: Session,
        ticket_id: int,
        current_user
):
    ticket = find_ticket_or_404(db, ticket_id)

    query = (
        db.query(TicketComment)
        .filter(TicketComment.ticket_id == ticket.id)
    )

    if current_user.role == "user":
        # Sus propios tickets, en los que lo mencionaron o los que supervisa
        if ticket.created_by_user_id != current_user.id and not has_guest_access(ticket, current_user):
            raise HTTPException(
                status_code=403,
                detail="No puedes ver los comentarios de este ticket"
            )

        # Solo comentarios públicos
        query = query.filter(TicketComment.is_internal == False)

    return (
        query
        .order_by(TicketComment.id.asc())
        .all()
    )