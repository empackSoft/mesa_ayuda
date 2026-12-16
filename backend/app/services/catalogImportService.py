"""
Carga masiva de departamentos y ubicaciones desde Excel (solo admin).
Igual que la de usuarios: se validan todas las filas y, si una falla, no se crea nada.
"""
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from errors import translate_error
from models.department import Department
from models.location import Location
from schemas.department import DepartmentCreate
from schemas.location import LocationCreate
from services.excelImport import build_workbook, norm, read_rows
from services.locationService import LOCATION_TYPES

MAX_ROWS = 500

TYPE_NAMES = {"branch": "Sucursal", "cedis": "CEDIS", "corporate": "Corporativo", "franchise": "Franquicia"}

DEPARTMENTS_SHEET = "Departamentos"
DEPARTMENT_COLUMNS = [("name", "Nombre *", 40)]

LOCATIONS_SHEET = "Ubicaciones"
LOCATION_COLUMNS = [("name", "Nombre *", 44), ("type", "Tipo *", 22)]


def _guide(sheet: str, lines: list) -> list:
    return lines + [
        ("", ""),
        ("Importante", f"Llena la hoja «{sheet}», un registro por fila, máximo {MAX_ROWS} por archivo."),
        ("", "Los que ya existen están en la hoja «Catálogos»: no los repitas."),
        ("", "No cambies los encabezados. Si una fila tiene errores, no se crea nada hasta corregirla."),
    ]


def _existing(db: Session, model) -> list:
    return db.query(model).order_by(model.name.asc()).all()


def department_template(db: Session) -> bytes:
    return build_workbook(
        DEPARTMENTS_SHEET,
        DEPARTMENT_COLUMNS,
        {"existing": ("Ya registrados", [x.name for x in _existing(db, Department)])},
        _guide(DEPARTMENTS_SHEET, [("Nombre *", "Obligatorio y sin repetir, de 2 a 100 caracteres. Ejemplo: Logística")]),
        MAX_ROWS,
    )


def location_template(db: Session) -> bytes:
    return build_workbook(
        LOCATIONS_SHEET,
        LOCATION_COLUMNS,
        {
            "type": ("Tipos", [TYPE_NAMES.get(t, t) for t in LOCATION_TYPES]),
            "existing": ("Ya registradas", [x.name for x in _existing(db, Location)]),
        },
        _guide(LOCATIONS_SHEET, [
            ("Nombre *", "Obligatorio y sin repetir, de 2 a 150 caracteres. Ejemplo: Sucursal Centro"),
            ("Tipo *", "Obligatorio. Elígelo de la lista: Sucursal, CEDIS, Corporativo o Franquicia."),
        ]),
        MAX_ROWS,
    )


def _parse_department(name: str, data: dict):
    return DepartmentCreate(name=name), []


def _parse_location(name: str, data: dict):
    text = " ".join(data["type"].split())
    by_name = {norm(TYPE_NAMES.get(t, t)): t for t in LOCATION_TYPES}
    location_type = by_name.get(norm(text))
    errors = []
    if not text:
        errors.append("Falta el tipo.")
    elif location_type is None:
        errors.append(f"El tipo «{text}» no existe. Usa Sucursal, CEDIS, Corporativo o Franquicia.")
    return LocationCreate(name=name, type=location_type or "branch"), errors


def _import(db: Session, model, rows: list, parse, dry_run: bool) -> dict:
    existing = {norm(x.name): x for x in _existing(db, model)}
    valid, items, first_row = [], [], {}
    for number, data in rows:
        name = " ".join(data["name"].split())
        record = None
        try:
            record, errors = parse(name, data)
        except ValidationError as e:
            errors = [translate_error(error) for error in e.errors()]

        key = norm(name)
        if key:
            if key in existing:
                found = existing[key]
                errors.append(
                    f"Ya existe como «{found.name}»." if found.is_active
                    else f"Ya existe como «{found.name}», sin activar. Actívalo en Catálogos."
                )
            if key in first_row:
                errors.append(f"Está repetido en la fila {first_row[key]}.")
            first_row.setdefault(key, number)

        if not errors:
            valid.append(record)
        items.append({
            "row": number,
            "name": name,
            "type": getattr(record, "type", None) if not errors else None,
            "errors": errors,
        })

    result = {"total": len(rows), "error_count": len(rows) - len(valid), "created": 0, "items": items}
    if dry_run or result["error_count"]:
        return result

    db.add_all([model(**record.model_dump(), is_active=True) for record in valid])
    try:
        db.commit()
    except IntegrityError:
        # Otro admin registró uno de los nombres mientras tanto
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Uno de los nombres se acaba de registrar. No se creó nada; revisa el archivo de nuevo."
        )
    result["created"] = len(valid)
    return result


def import_departments(db: Session, content: bytes, dry_run: bool) -> dict:
    rows = read_rows(content, DEPARTMENTS_SHEET, DEPARTMENT_COLUMNS, MAX_ROWS)
    return _import(db, Department, rows, _parse_department, dry_run)


def import_locations(db: Session, content: bytes, dry_run: bool) -> dict:
    rows = read_rows(content, LOCATIONS_SHEET, LOCATION_COLUMNS, MAX_ROWS)
    return _import(db, Location, rows, _parse_location, dry_run)
