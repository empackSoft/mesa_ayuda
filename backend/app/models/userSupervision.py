from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from datetime import datetime

from database import Base


# Supervisión: un usuario (supervisor de sucursal, jefe) ve los tickets de cierto alcance
# sin que lo mencionen. La configura un admin en Usuarios.
#
# scope_type:
#   "location"   tickets levantados en esa ubicación (sucursal; CEDIS/corporativo si algún día se necesita)
#   "user"       tickets que levanta esa persona (ej. los 3 vendedores de un jefe)
#   "department" tickets de la gente de ese departamento
#
# notify_level:
#   "none"     solo ver
#   "summary"  avisos de tickets nuevos y de cerrados/cancelados
#   "all"      los mismos avisos públicos que recibe el solicitante
class UserSupervision(Base):
    __tablename__ = "user_supervisions"

    id = Column(Integer, primary_key=True, index=True)

    supervisor_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    scope_type = Column(String(20), nullable=False)
    scope_id = Column(Integer, nullable=False)
    notify_level = Column(String(10), nullable=False, default="summary")

    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("supervisor_user_id", "scope_type", "scope_id", name="uq_user_supervision"),
    )

    supervisor = relationship("User", foreign_keys=[supervisor_user_id])
