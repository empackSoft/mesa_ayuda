from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from sqlalchemy.orm import Session

from dependencies.database import get_db
from dependencies.auth import require_admin, require_support_or_admin

from schemas.catalogImport import CatalogImportResponse
from schemas.department import DepartmentCreate, DepartmentUpdate, DepartmentResponse

from services import catalogImportService, departmentService
from services.excelImport import MAX_FILE_BYTES, XLSX_MEDIA_TYPE

from models.user import User


router = APIRouter(
    prefix="/departments",
    tags=["Departamentos"]
)


@router.get(
    "/",
    response_model=list[DepartmentResponse]
)
def list_departments(
        db: Session = Depends(get_db),
        current_user: User = Depends(require_support_or_admin)
):
    return departmentService.get_departments(db)


# Carga masiva desde Excel: plantilla, revisión (dry_run) y alta
@router.get("/import/template")
def download_import_template(
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    return Response(
        content=catalogImportService.department_template(db),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": 'attachment; filename="plantilla_departamentos.xlsx"'}
    )


@router.post("/import", response_model=CatalogImportResponse)
def import_from_excel(
        file: UploadFile = File(...),
        dry_run: bool = True,
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    # Se lee un byte de más para detectar archivos que pasan del límite sin cargarlos completos
    return catalogImportService.import_departments(db, file.file.read(MAX_FILE_BYTES + 1), dry_run)


@router.post(
    "/",
    response_model=DepartmentResponse,
    status_code=status.HTTP_201_CREATED
)
def create_new_department(
        department: DepartmentCreate,
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    return departmentService.create_department(db, department)


@router.put(
    "/{department_id}",
    response_model=DepartmentResponse
)
def update_existing_department(
        department_id: int,
        department: DepartmentUpdate,
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    return departmentService.update_department(db, department_id, department)
