from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from sqlalchemy.orm import Session

from dependencies.database import get_db
from dependencies.auth import require_admin, require_user_or_above

from schemas.catalogImport import CatalogImportResponse
from schemas.location import LocationCreate, LocationUpdate, LocationResponse

from services import catalogImportService, locationService
from services.excelImport import MAX_FILE_BYTES, XLSX_MEDIA_TYPE
from services.supervisionService import supervisors_by_location

from models.user import User


router = APIRouter(
    prefix="/locations",
    tags=["Ubicaciones"]
)


@router.get(
    "/",
    response_model=list[LocationResponse]
)
def list_locations(
        db: Session = Depends(get_db),
        current_user: User = Depends(require_user_or_above)
):
    return locationService.get_locations(db)


@router.get("/supervisors")
def location_supervisors(
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    """Quién supervisa cada ubicación: {location_id: [nombres]}."""
    return supervisors_by_location(db)


# Carga masiva desde Excel: plantilla, revisión (dry_run) y alta
@router.get("/import/template")
def download_import_template(
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    return Response(
        content=catalogImportService.location_template(db),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": 'attachment; filename="plantilla_ubicaciones.xlsx"'}
    )


@router.post("/import", response_model=CatalogImportResponse)
def import_from_excel(
        file: UploadFile = File(...),
        dry_run: bool = True,
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    # Se lee un byte de más para detectar archivos que pasan del límite sin cargarlos completos
    return catalogImportService.import_locations(db, file.file.read(MAX_FILE_BYTES + 1), dry_run)


@router.post(
    "/",
    response_model=LocationResponse,
    status_code=status.HTTP_201_CREATED
)
def create_new_location(
        location: LocationCreate,
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    return locationService.create_location(db, location)


@router.put(
    "/{location_id}",
    response_model=LocationResponse
)
def update_existing_location(
        location_id: int,
        location: LocationUpdate,
        db: Session = Depends(get_db),
        current_user: User = Depends(require_admin)
):
    return locationService.update_location(db, location_id, location)
