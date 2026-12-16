"""
Carga masiva de usuarios desde Excel (solo admin).

1. build_template: plantilla .xlsx con listas desplegables de los catálogos activos.
2. import_users: lee el archivo, valida TODAS las filas y, si ninguna tiene errores, crea
   los usuarios en una sola transacción (o se crean todos o no se crea ninguno).
"""
from concurrent.futures import ThreadPoolExecutor

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from errors import translate_error
from models.department import Department
from models.location import Location
from models.user import User
from schemas.user import UserCreate
from security.password import hash_password
from services.excelImport import build_workbook, norm, read_rows

# Cada contraseña tarda en cifrarse a propósito (bcrypt): con más filas, el proxy
# cortaría la petición (60 s) antes de terminar.
MAX_ROWS = 200

SHEET_USERS = "Usuarios"

ROLE_NAMES = {"user": "Usuario", "support": "Soporte", "admin": "Administrador"}

# (campo, encabezado, ancho). El * marca las obligatorias; al leer se ignora.
COLUMNS = [
    ("name", "Nombre completo *", 34),
    ("email", "Correo *", 36),
    ("password", "Contraseña *", 22),
    ("location", "Ubicación *", 30),
    ("department", "Departamento *", 28),
    ("role", "Rol", 18),
    ("can_authorize", "Puede autorizar tickets", 26),
]


def _active(db: Session, model):
    return db.query(model).filter(model.is_active == True).order_by(model.name.asc()).all()  # noqa: E712


def build_template(db: Session) -> bytes:
    locations = [x.name for x in _active(db, Location)]
    departments = [x.name for x in _active(db, Department)]

    lists = {
        "location": ("Ubicaciones", locations),
        "department": ("Departamentos", departments),
        "role": ("Roles", list(ROLE_NAMES.values())),
        "can_authorize": ("Puede autorizar", ["Sí", "No"]),
    }
    guide = [
        ("Nombre completo *", "Obligatorio. Ejemplo: María López Hernández"),
        ("Correo *", "Obligatorio y sin repetir. Con él inicia sesión. Ejemplo: maria.lopez@empack.com.mx"),
        ("Contraseña *", "Obligatoria, de 8 a 72 caracteres."),
        ("Ubicación *", "Elígela de la lista. Sus tickets se registran con ella. "
                        "Solo es opcional para Soporte y Administrador."),
        ("Departamento *", "Obligatorio. Elígelo de la lista."),
        ("Rol", "Usuario, Soporte o Administrador. Vacío = Usuario."),
        ("Puede autorizar tickets", "Sí o No. Vacío = No. Para supervisores, jefes o directores."),
        ("", ""),
        ("Importante", f"Llena la hoja «{SHEET_USERS}», un usuario por fila, máximo {MAX_ROWS} por archivo."),
        ("", "No cambies los encabezados. Si una fila tiene errores, no se crea ningún usuario hasta corregirla."),
        ("", "El archivo lleva contraseñas: bórralo cuando termines la carga."),
    ]
    return build_workbook(SHEET_USERS, COLUMNS, lists, guide, MAX_ROWS)


def _validate_row(data: dict, locations: dict, departments: dict):
    """Devuelve (UserCreate o None, lista de errores)."""
    errors = []
    text = {field: " ".join(value.split()) for field, value in data.items() if field != "password"}
    password = data["password"]

    role = "user"
    if text.get("role"):
        role = {norm(name): key for key, name in ROLE_NAMES.items()}.get(norm(text["role"]))
        if role is None:
            errors.append(f"El rol «{text['role']}» no existe. Usa Usuario, Soporte o Administrador.")

    location = None
    if text["location"]:
        location = locations.get(norm(text["location"]))
        if location is None:
            errors.append(f"La ubicación «{text['location']}» no existe o está desactivada.")
    elif role == "user":
        errors.append("Falta la ubicación.")

    department = None
    if text["department"]:
        department = departments.get(norm(text["department"]))
        if department is None:
            errors.append(f"El departamento «{text['department']}» no existe o está desactivado.")
    else:
        errors.append("Falta el departamento.")

    authorize = norm(text.get("can_authorize"))
    if authorize not in ("", "si", "no"):
        errors.append("En «Puede autorizar tickets» escribe Sí o No.")

    # Un espacio al inicio o al final no se ve en Excel y el usuario no podría entrar
    if password != password.strip():
        errors.append("La contraseña no debe empezar ni terminar con espacios.")
    elif len(password) <= 72 < len(password.encode("utf-8")):
        errors.append("La contraseña es demasiado larga.")

    user = None
    try:
        # Mismas reglas que el alta individual
        user = UserCreate(
            name=text["name"],
            email=text["email"].lower(),
            password=password,
            role=role or "user",
            location_id=location.id if location else None,
            department_id=department.id if department else 0,
            can_authorize=authorize == "si",
        )
        if len(user.email) > 150:
            errors.append("El correo admite máximo 150 caracteres.")
    except ValidationError as e:
        errors = [translate_error(error) for error in e.errors()] + errors

    return (None if errors else user), errors


def import_users(db: Session, content: bytes, dry_run: bool) -> dict:
    """Con dry_run solo revisa. Las contraseñas nunca se devuelven."""
    rows = read_rows(content, SHEET_USERS, COLUMNS, MAX_ROWS)
    locations = {norm(x.name): x for x in _active(db, Location)}
    departments = {norm(x.name): x for x in _active(db, Department)}

    emails = {data["email"].strip().lower() for _, data in rows}
    registered = {
        email for (email,) in db.query(func.lower(User.email)).filter(func.lower(User.email).in_(emails))
    }

    valid, items, first_row = [], [], {}
    for number, data in rows:
        user, errors = _validate_row(data, locations, departments)
        email = data["email"].strip().lower()
        if email:
            if email in registered:
                errors.append("El correo ya está registrado.")
            if email in first_row:
                errors.append(f"El correo está repetido en la fila {first_row[email]}.")
            first_row.setdefault(email, number)
        if not errors:
            valid.append(user)
        items.append({
            "row": number,
            "name": data["name"].strip(),
            "email": email,
            "role": user.role if user else None,
            "location_name": data["location"].strip() or None,
            "department_name": data["department"].strip() or None,
            "can_authorize": bool(user and user.can_authorize),
            "errors": errors,
        })

    result = {"total": len(rows), "error_count": len(rows) - len(valid), "created": 0, "items": items}
    if dry_run or result["error_count"]:
        return result

    # bcrypt libera el GIL: en paralelo aprovecha los núcleos disponibles
    with ThreadPoolExecutor(max_workers=2) as pool:
        hashes = list(pool.map(hash_password, [user.password for user in valid]))

    db.add_all([
        User(**user.model_dump(exclude={"password"}), password_hash=password_hash, is_active=True)
        for user, password_hash in zip(valid, hashes)
    ])
    try:
        db.commit()
    except IntegrityError:
        # Otro admin registró uno de los correos mientras tanto
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Uno de los correos se acaba de registrar. No se creó ningún usuario; revisa el archivo de nuevo."
        )
    result["created"] = len(valid)
    return result
