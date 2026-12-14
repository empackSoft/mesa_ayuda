from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str
    user_id: int
    name: str
    email: str
    role: str
    can_authorize: bool = False
    supervises: bool = False


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=8, max_length=72)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    # Sin mínimo: un token corto o alterado recibe el mismo 400 "El link no es válido o ya venció"
    token: str = Field(..., max_length=200)
    new_password: str = Field(..., min_length=8, max_length=72)
