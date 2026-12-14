from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime

# Mismo límite que MAX_TEXT en el front (utils/labels.js)
MAX_TEXT = 10000


class TicketCreate(BaseModel):
    incidencia_id: int = Field(..., gt=0)
    subincidencia_id: int = Field(..., gt=0)
    description: str = Field(..., min_length=5, max_length=MAX_TEXT)


# El estado NO se cambia aquí: va por /status, /close o /cancel (respetan el flujo)
class TicketUpdate(BaseModel):
    incidencia_id: Optional[int] = Field(None, gt=0)
    subincidencia_id: Optional[int] = Field(None, gt=0)
    description: Optional[str] = Field(None, min_length=5, max_length=MAX_TEXT)
    priority: Optional[str] = None


class TicketAssign(BaseModel):
    assigned_to_user_id: int = Field(..., gt=0)


class TicketSurveyResponse(BaseModel):
    rating: int
    comment: Optional[str]
    is_auto: bool
    created_at: Optional[datetime]


class TicketParticipantResponse(BaseModel):
    user_id: int
    name: Optional[str] = None
    email: Optional[str] = None
    role: Optional[str] = None
    location_name: Optional[str] = None
    # None (solo mencionado) | pending | approved | rejected | forwarded | withdrawn
    approval_status: Optional[str] = None
    approval_requested_by_user_id: Optional[int] = None
    approval_requested_by_name: Optional[str] = None
    approval_requested_at: Optional[datetime] = None
    decided_at: Optional[datetime] = None
    decision_comment: Optional[str] = None


class TicketAuthorizationDecision(BaseModel):
    approve: bool
    comment: Optional[str] = Field(default=None, max_length=2000)


class TicketResponse(BaseModel):
    id: int

    incidencia_id: int
    incidencia: str

    subincidencia_id: int
    subincidencia: str

    created_by_user_id: Optional[int]
    created_by_user_name: Optional[str]

    assigned_to_user_id: Optional[int]
    assigned_to_user_name: Optional[str]

    location_id: Optional[int] = None
    location_name: Optional[str] = None

    description: str


    status: str
    priority: str

    created_at: datetime
    updated_at: Optional[datetime]

    resolved_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None
    cancel_reason: Optional[str] = None

    # "confirm" | "survey" | None: lo que le falta responder al solicitante
    feedback_state: Optional[str] = None
    feedback_due_at: Optional[datetime] = None
    survey: Optional[TicketSurveyResponse] = None

    # Mencionados con @ y estado de la autorización: pending | rejected | approved | None
    participants: list[TicketParticipantResponse] = []
    authorization_state: Optional[str] = None


class TicketPage(BaseModel):
    items: list[TicketResponse]
    total: int
    page: int
    page_size: int
    status_counts: dict[str, int]


class TicketStatusUpdate(BaseModel):
    status: str


class TicketCancel(BaseModel):
    reason: str = Field(..., min_length=5, max_length=1000)


class TicketSurveyCreate(BaseModel):
    rating: int = Field(..., ge=1, le=5)
    comment: Optional[str] = Field(None, max_length=2000)


class TicketUserRatingCreate(BaseModel):
    rating: int = Field(..., ge=1, le=5)
    reasons: list[str] = Field(default_factory=list, max_length=10)
    comment: Optional[str] = Field(None, max_length=2000)


class TicketUserRatingResponse(BaseModel):
    ticket_id: int
    rated_user_id: Optional[int]
    rated_by_user_id: int
    rated_by_user_name: Optional[str]
    rating: int
    reasons: list[str]
    comment: Optional[str]
    created_at: Optional[datetime]


class TicketUserRatingState(BaseModel):
    rating: Optional[TicketUserRatingResponse] = None
    can_rate: bool = False


class TicketReopen(BaseModel):
    reason: str = Field(..., min_length=5, max_length=2000)
