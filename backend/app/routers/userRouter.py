from typing import Optional

from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from sqlalchemy.orm import Session

from dependencies.database import get_db
from dependencies.auth import (
    require_admin,
    require_support_or_admin,
    require_user_or_above
)

from models.user import User
from models.ticket import Ticket

from schemas.user import (
    UserCreate,
    UserUpdate,
    UserResponse,
    UserImportResponse,
    StaffResponse,
    RequesterResponse,
    UserMentionResponse,
    UserMentionResponseSuggested,
    SupervisionSetRequest,
    SupervisionItemResponse
)

from services.supervisionService import (
    list_user_supervisions,
    set_user_supervisions,
    suggested_authorizers,
    supervision_filters
)
from services.ticketParticipantService import can_mention
from services.excelImport import MAX_FILE_BYTES, XLSX_MEDIA_TYPE
from services.userImportService import build_template, import_users
from services.userService import (
    create_user,
    get_users,
    get_staff_users,
    get_requesters,
    search_users_for_mention,
    get_user_by_id,
    update_user,
    deactivate_user
)


router = APIRouter(
    prefix="/users",
    tags=["Users"]
)


@router.post(
    "/",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED
)
def create_new_user(
        user: UserCreate,
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    return create_user(
        db,
        user
    )


@router.get(
    "/",
    response_model=list[UserResponse]
)
def list_users(
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    return get_users(db)


# Carga masiva: plantilla de Excel con los catálogos activos
@router.get("/import/template")
def download_import_template(
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    return Response(
        content=build_template(db),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": 'attachment; filename="plantilla_usuarios.xlsx"'}
    )


# dry_run=true (por defecto) solo revisa el archivo; con false crea los usuarios si no hay errores
@router.post("/import", response_model=UserImportResponse)
def import_users_from_excel(
        file: UploadFile = File(...),
        dry_run: bool = True,
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    # Se lee un byte de más para detectar archivos que pasan del límite sin cargarlos completos
    return import_users(db, file.file.read(MAX_FILE_BYTES + 1), dry_run)


# Buscador del @ en la conversación de un ticket (cualquier usuario con sesión)
@router.get(
    "/search",
    response_model=list[UserMentionResponseSuggested]
)
def search_users(
        q: str = "",
        ticket_id: Optional[int] = None,
        db: Session = Depends(get_db),
        current_user: User = Depends(require_user_or_above)
):
    # Con ticket_id se sugieren primero los supervisores del ticket que pueden autorizar
    suggested = []
    if ticket_id:
        ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
        if ticket is not None and can_mention(ticket, current_user):
            suggested = [u for u in suggested_authorizers(db, ticket) if u.id != current_user.id]
    return search_users_for_mention(db, q, suggested=suggested)


@router.get("/me/supervision")
def my_supervision(
        db: Session = Depends(get_db),
        current_user: User = Depends(require_user_or_above)
):
    """Filtros de la pestaña "De mi equipo": ubicaciones y solicitantes de los tickets que supervisa."""
    return supervision_filters(db, current_user)


@router.get("/{user_id}/supervisions", response_model=list[SupervisionItemResponse])
def get_supervisions(
        user_id: int,
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    return list_user_supervisions(db, user_id)


@router.put("/{user_id}/supervisions", response_model=list[SupervisionItemResponse])
def put_supervisions(
        user_id: int,
        data: SupervisionSetRequest,
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    return set_user_supervisions(db, user_id, data.items, current_user)


# Soporte/admin activos, para elegir a quién asignar un ticket
@router.get(
    "/staff",
    response_model=list[StaffResponse]
)
def list_staff(
        db: Session = Depends(get_db),
        current_user: User = Depends(require_support_or_admin)
):
    return get_staff_users(db)


# Quienes han levantado tickets, para el filtro "Solicitante" (soporte/admin)
@router.get(
    "/requesters",
    response_model=list[RequesterResponse]
)
def list_requesters(
        db: Session = Depends(get_db),
        current_user: User = Depends(require_support_or_admin)
):
    return get_requesters(db)


@router.get(
    "/{user_id}",
    response_model=UserResponse
)
def get_user(
        user_id: int,
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    return get_user_by_id(
        db,
        user_id
    )


@router.put(
    "/{user_id}",
    response_model=UserResponse
)
def update_existing_user(
        user_id: int,
        user: UserUpdate,
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    return update_user(
        db,
        user_id,
        user,
        current_user
    )


@router.patch(
    "/{user_id}/deactivate",
    response_model=UserResponse
)
def deactivate_existing_user(
        user_id: int,
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    return deactivate_user(
        db,
        user_id,
        current_user
    )
