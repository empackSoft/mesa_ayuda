"""
Prueba de punta a punta: carga masiva de departamentos y ubicaciones desde Excel.
Crea registros temporales; al final los borra.

Uso (Local o VPS, NO envía correos):
    docker compose exec backend python test/test_carga_catalogos.py
"""
import io
import os
import sys
import uuid
from types import SimpleNamespace

os.environ["NOTIFICATIONS_ENABLED"] = "false"  # antes de importar la app
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

from database import SessionLocal  # noqa: E402
from dependencies.auth import get_current_user  # noqa: E402
from main import app  # noqa: E402
from models.department import Department  # noqa: E402
from models.location import Location  # noqa: E402
from services.catalogImportService import MAX_ROWS  # noqa: E402

API = "/mesa_ayuda/api"
TAG = uuid.uuid4().hex[:6]
results = []
current = {"user": SimpleNamespace(id=0, role="admin", is_active=True)}

app.dependency_overrides[get_current_user] = lambda: current["user"]
client = TestClient(app)


def check(name, cond, extra=""):
    results.append(bool(cond))
    print(f"[{'OK ' if cond else 'MAL'}] {name}{(' -> ' + str(extra)) if extra and not cond else ''}")


def upload(kind, content, dry_run):
    return client.post(f"{API}/{kind}/import", params={"dry_run": dry_run}, files={"file": ("x.xlsx", content)})


def fill(template, sheet, rows):
    book = load_workbook(io.BytesIO(template))
    for n, values in enumerate(rows, start=2):
        for col, value in enumerate(values, start=1):
            book[sheet].cell(row=n, column=col, value=value)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


db = SessionLocal()


def created(model):
    db.expire_all()
    return db.query(model).filter(model.name.like(f"%{TAG}%")).order_by(model.name).all()


try:
    off = Department(name=f"Inactivo {TAG}", is_active=False)
    db.add(off)
    db.commit()

    templates = {}
    for kind, sheet, model, extra in (
        ("departments", "Departamentos", Department, []),
        ("locations", "Ubicaciones", Location, ["franquicia"]),
    ):
        r = client.get(f"{API}/{kind}/import/template")
        check(f"{kind}: descarga la plantilla", r.status_code == 200, r.text[:200])
        template = templates[kind] = r.content
        base = len(created(model))

        good = fill(template, sheet, [[f"Almacén {TAG}"] + extra, [f"  Zona   norte {TAG} "] + extra])
        r = upload(kind, good, True)
        check(f"{kind}: revisión sin errores", r.status_code == 200 and r.json()["error_count"] == 0, r.text)
        check(f"{kind}: la revisión no crea", len(created(model)) == base)

        bad = fill(template, sheet, [[f"Nuevo {TAG}"] + extra, [f"NUEVO {TAG}"] + extra, ["X"] + extra])
        r = upload(kind, bad, False).json()
        check(f"{kind}: con errores no crea nada",
              r["created"] == 0 and r["error_count"] == 2 and len(created(model)) == base, r)
        check(f"{kind}: detecta repetido en el archivo", "fila 2" in " ".join(r["items"][1]["errors"]), r)

        r = upload(kind, good, False)
        names = [x.name for x in created(model)]
        check(f"{kind}: los crea", r.json().get("created") == 2 and f"Zona norte {TAG}" in names, r.text)

        again = fill(template, sheet, [[f"almacen {TAG}"] + extra])
        r = upload(kind, again, False).json()
        check(f"{kind}: detecta existente sin importar acentos", r["created"] == 0 and r["error_count"] == 1, r)

        check(f"{kind}: plantilla vacía avisa", upload(kind, template, True).status_code == 400)
        check(f"{kind}: archivo que no es Excel", upload(kind, b"hola", True).status_code == 400)
        many = fill(template, sheet, [[f"Masivo {i} {TAG}"] + extra for i in range(MAX_ROWS + 1)])
        check(f"{kind}: más filas del máximo", upload(kind, many, True).status_code == 400)

    check("guarda el tipo de ubicación", all(x.type == "franchise" and x.is_active for x in created(Location)))
    r = upload("departments", fill(templates["departments"], "Departamentos", [[off.name]]), True).json()
    check("avisa si existe desactivado", "sin activar" in " ".join(r["items"][0]["errors"]), r)
    r = upload("locations", fill(templates["locations"], "Ubicaciones",
                                 [[f"Sin tipo {TAG}"], [f"Otro {TAG}", "Bodega"]]), True).json()
    check("tipo vacío o inexistente", r["error_count"] == 2, r)
    r = upload("locations", templates["departments"], True)
    check("plantilla equivocada: avisa", r.status_code == 400 and "Tipo" in r.text, r.text)

    for role in ("support", "user"):
        current["user"] = SimpleNamespace(id=0, role=role, is_active=True)
        codes = [c for k in templates for c in (
            client.get(f"{API}/{k}/import/template").status_code, upload(k, templates[k], True).status_code)]
        check(f"{role} no puede usarla", codes == [403] * 4, codes)
finally:
    db.rollback()
    for model in (Department, Location):
        db.query(model).filter(model.name.like(f"%{TAG}%")).delete(synchronize_session=False)
    db.commit()
    db.close()

ok = sum(results)
print(f"\n{ok}/{len(results)} pruebas correctas; datos de prueba borrados")
sys.exit(0 if ok == len(results) else 1)
