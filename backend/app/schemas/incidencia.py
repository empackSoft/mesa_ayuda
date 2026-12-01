from pydantic import BaseModel, Field
from typing import Optional


class IncidenciaCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    notify_group: str = "general"
    franchise_only: bool = False


class IncidenciaUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=100)
    is_active: Optional[bool] = None
    notify_group: Optional[str] = None
    franchise_only: Optional[bool] = None


class IncidenciaResponse(BaseModel):
    id: int
    name: str
    is_active: bool
    notify_group: str
    franchise_only: bool

    class Config:
        from_attributes = True