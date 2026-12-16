from pydantic import BaseModel, EmailStr, Field
from typing import Optional
from datetime import datetime


class UserCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=72)
    role: str = Field(default="user")
    location_id: Optional[int] = None
    department_id: int
    can_authorize: bool = False


class UserUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=150)
    email: Optional[EmailStr] = None
    password: Optional[str] = Field(None, min_length=8, max_length=72)
    role: Optional[str] = None
    location_id: Optional[int] = None
    department_id: Optional[int] = None
    is_active: Optional[bool] = None
    can_authorize: Optional[bool] = None


class UserResponse(BaseModel):
    id: int
    name: str
    email: str
    role: str
    location_id: Optional[int]
    department_id: Optional[int] = None
    is_active: bool
    can_authorize: bool = False
    created_at: datetime
    updated_at: Optional[datetime]

    class Config:
        from_attributes = True


# Carga masiva desde Excel: una fila del archivo y sus errores (nunca lleva la contraseña)
class UserImportItem(BaseModel):
    row: int
    name: str
    email: str
    role: Optional[str] = None
    location_name: Optional[str] = None
    department_name: Optional[str] = None
    can_authorize: bool = False
    errors: list[str]


class UserImportResponse(BaseModel):
    total: int
    error_count: int
    created: int
    items: list[UserImportItem]


class UserMentionResponse(BaseModel):
    """Lo mínimo para el buscador de @menciones (cualquier usuario lo ve)."""
    id: int
    name: str
    email: str
    role: str
    location_name: Optional[str] = None
    can_authorize: bool = False


class UserMentionResponseSuggested(UserMentionResponse):
    suggested: bool = False


class SupervisionItem(BaseModel):
    scope_type: str = Field(..., pattern="^(location|user|department)$")
    scope_id: int
    notify_level: str = Field(default="summary", pattern="^(none|summary|all)$")


class SupervisionSetRequest(BaseModel):
    items: list[SupervisionItem] = Field(default_factory=list, max_length=200)


class SupervisionItemResponse(SupervisionItem):
    scope_name: str


class StaffResponse(BaseModel):
    id: int
    name: str
    role: str

    class Config:
        from_attributes = True


# Para el filtro "Solicitante" de la lista de tickets (soporte/admin)
class RequesterResponse(BaseModel):
    id: int
    name: str
    location_name: Optional[str] = None
    is_active: bool