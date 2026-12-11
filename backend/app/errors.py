"""
Errores en español.

FastAPI/Pydantic responden en inglés cuando un dato no pasa la validación (422,
p. ej. "String should have at least 10 characters") y en los errores genéricos
de Starlette ("Not Found", "Method Not Allowed"...). El frontend muestra `detail`
tal cual, así que aquí se traduce todo a un mensaje legible para el usuario.
"""
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

# Nombre de cada campo como lo ve el usuario
FIELD_LABELS = {
    "email": "correo",
    "password": "contraseña",
    "current_password": "contraseña actual",
    "new_password": "nueva contraseña",
    "token": "link",
    "name": "nombre",
    "role": "rol",
    "location_id": "sucursal",
    "department_id": "departamento",
    "description": "descripción",
    "title": "título",
    "body": "comentario",
    "comment": "comentario",
    "reason": "motivo",
    "reasons": "motivos",
    "cancel_reason": "motivo de cancelación",
    "priority": "prioridad",
    "status": "estado",
    "rating": "calificación",
    "incidencia_id": "categoría",
    "subincidencia_id": "subcategoría",
    "assigned_to_user_id": "técnico asignado",
    "user_id": "usuario",
    "city": "ciudad",
    "type": "tipo",
    "key": "clave",
    "emails": "correos",
    "notify_group": "grupo de aviso",
    "file": "archivo",
    "files": "archivos",
    "page": "página",
    "page_size": "tamaño de página",
}

# Errores genéricos de Starlette (solo cuando traen el texto por defecto en inglés)
STATUS_MESSAGES = {
    400: "Solicitud no válida.",
    401: "Tu sesión no es válida o ya venció. Inicia sesión de nuevo.",
    403: "No tienes permiso para hacer esto.",
    404: "No se encontró lo que buscas.",
    405: "Operación no permitida.",
    413: "El archivo es demasiado grande.",
    415: "Tipo de archivo no permitido.",
    429: "Demasiadas solicitudes. Espera un momento e intenta de nuevo.",
    500: "Ocurrió un error en el servidor. Intenta de nuevo.",
}


def _label(loc) -> str:
    # loc es ("body", "new_password") o ("query", "page"); se usa el último nombre de campo
    for part in reversed(loc or ()):
        if isinstance(part, str) and part not in ("body", "query", "path", "header", "cookie", "form"):
            return FIELD_LABELS.get(part, part.replace("_", " "))
    return "dato"


def _plural(n, singular, plural):
    return singular if n == 1 else plural


def translate_error(error: dict) -> str:
    kind = error.get("type", "")
    ctx = error.get("ctx") or {}
    field = _label(error.get("loc"))
    msg = error.get("msg", "")

    if kind == "missing":
        return f"Falta el campo «{field}»."
    if kind == "string_too_short":
        n = ctx.get("min_length", 0)
        if n <= 1:
            return f"El campo «{field}» no puede ir vacío."
        return f"El campo «{field}» debe tener al menos {n} {_plural(n, 'carácter', 'caracteres')}."
    if kind == "string_too_long":
        n = ctx.get("max_length", 0)
        return f"El campo «{field}» admite máximo {n} {_plural(n, 'carácter', 'caracteres')}."
    if kind == "too_short":
        n = ctx.get("min_length", 0)
        return f"«{field.capitalize()}»: elige al menos {n}."
    if kind == "too_long":
        n = ctx.get("max_length", 0)
        return f"«{field.capitalize()}»: máximo {n}."
    if kind == "value_error" and "email" in msg.lower():
        return "El correo no es válido. Revisa que esté bien escrito (ejemplo: nombre@empack.com.mx)."
    if kind in ("int_parsing", "int_type", "int_from_float"):
        return f"El campo «{field}» debe ser un número entero."
    if kind in ("float_parsing", "float_type", "decimal_parsing"):
        return f"El campo «{field}» debe ser un número."
    if kind in ("bool_parsing", "bool_type"):
        return f"El campo «{field}» debe ser sí o no."
    if kind in ("greater_than_equal", "greater_than"):
        return f"El campo «{field}» debe ser mayor o igual a {ctx.get('ge', ctx.get('gt'))}."
    if kind in ("less_than_equal", "less_than"):
        return f"El campo «{field}» debe ser menor o igual a {ctx.get('le', ctx.get('lt'))}."
    if kind in ("literal_error", "enum"):
        return f"El valor de «{field}» no es una opción válida."
    if kind.startswith(("datetime", "date", "time")):
        return f"La fecha de «{field}» no es válida."
    if kind == "json_invalid":
        return "La solicitud no tiene un formato válido."
    if kind == "value_error":
        # Validadores propios: Pydantic antepone "Value error, " al mensaje (ya en español)
        return msg.removeprefix("Value error, ") or f"El valor de «{field}» no es válido."
    return f"El valor de «{field}» no es válido."


async def _validation_handler(request: Request, exc: RequestValidationError):
    errors = exc.errors()
    message = translate_error(errors[0]) if errors else "Los datos enviados no son válidos."
    # detail es texto (lo que muestra el frontend); errors queda para depurar
    return JSONResponse(
        status_code=422,
        content={"detail": message, "errors": [translate_error(e) for e in errors]},
    )


async def _http_handler(request: Request, exc: StarletteHTTPException):
    default = HTTPStatus(exc.status_code).phrase if exc.status_code in HTTPStatus._value2member_map_ else None
    if exc.detail in (default, None, "Not authenticated") and exc.status_code in STATUS_MESSAGES:
        exc = StarletteHTTPException(exc.status_code, STATUS_MESSAGES[exc.status_code], exc.headers)
    return await http_exception_handler(request, exc)


def register_error_handlers(app: FastAPI):
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(StarletteHTTPException, _http_handler)
