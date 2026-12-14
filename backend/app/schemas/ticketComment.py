from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional


class TicketCommentCreate(BaseModel):
    body: str = Field(..., min_length=1, max_length=10000)
    is_internal: bool = False
    # Personas mencionadas con @ en el mensaje (ids) y si se les pide autorizar
    mention_user_ids: list[int] = Field(default_factory=list, max_length=10)
    request_authorization: bool = False


class TicketCommentResponse(BaseModel):
    id: int
    ticket_id: int
    user_id: Optional[int]
    user_name: Optional[str] = None
    user_role: Optional[str] = None
    body: str
    is_internal: bool
    created_at: datetime

    class Config:
        from_attributes = True