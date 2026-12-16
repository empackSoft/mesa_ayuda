from pydantic import BaseModel
from typing import Optional


# Carga masiva de departamentos y ubicaciones: una fila del archivo y sus errores
class CatalogImportItem(BaseModel):
    row: int
    name: str
    type: Optional[str] = None  # solo ubicaciones
    errors: list[str]


class CatalogImportResponse(BaseModel):
    total: int
    error_count: int
    created: int
    items: list[CatalogImportItem]
