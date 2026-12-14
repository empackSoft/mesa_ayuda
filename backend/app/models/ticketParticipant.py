from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from datetime import datetime

from database import Base


# Persona mencionada con @ en un ticket que no es suyo (supervisor, jefe, director...).
# Ve el ticket y escribe en la conversación; si se le pide, autoriza o no.
# No cambia estado, prioridad ni asignación, no cancela ni contesta la encuesta.
#
# approval_status:
#   None        solo mencionado (sin autorización)
#   "pending"   se le pidió autorización y no ha respondido   -> bloquea el avance del ticket
#   "approved"  autorizó
#   "rejected"  no autorizó                                   -> bloquea hasta que se vuelva a pedir o se retire
#   "forwarded" turnó la autorización a otra persona (ya no la decide él)
#   "withdrawn" soporte o quien la pidió retiró la solicitud
class TicketParticipant(Base):
    __tablename__ = "ticket_participants"

    id = Column(Integer, primary_key=True, index=True)

    ticket_id = Column(Integer, ForeignKey("tickets.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)

    added_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    approval_status = Column(String(20), nullable=True)
    approval_requested_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    approval_requested_at = Column(DateTime, nullable=True)
    decided_at = Column(DateTime, nullable=True)
    decision_comment = Column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint("ticket_id", "user_id", name="uq_ticket_participant"),
    )

    ticket = relationship("Ticket", back_populates="participants")
    user = relationship("User", foreign_keys=[user_id])
    requested_by = relationship("User", foreign_keys=[approval_requested_by_user_id])
