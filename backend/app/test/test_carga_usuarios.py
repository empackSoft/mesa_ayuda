"""
Prueba de punta a punta: carga masiva de usuarios desde Excel.
Crea una ubicación, dos departamentos y usuarios temporales; al final borra todo.

Uso (Local o VPS, NO envía correos):
    docker compose exec backend python test/test_carga_usuarios.py
"""
import io
import os
import sys
import time
import uuid
from types import SimpleNamespace

os.environ["NOTIFICATIONS_ENABLED"] = "false"  # antes de importar la app
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook, load_workbook  # noqa: E402

from database import SessionLocal  # noqa: E402
from dependencies.auth import get_current_user  # noqa: E402
from main import app  # noqa: E402
from models.department import Department  # noqa: E402
from models.location import Location  # noqa: E402
from models.user import User  # noqa: E402
from security.password import verify_password  # noqa: E402
from services.userImportService import MAX_ROWS  # noqa: E402

API = "/mesa_ayuda/api/users/import"
TAG = uuid.uuid4().hex[:6]
DOMAIN = f"prueba-{TAG}.com.mx"
results = []
current = {"user": SimpleNamespace(id=0, role="admin", is_active=True)}

app.dependency_overrides[get_current_user] = lambda: current["user"]
client = TestClient(app)


def check(name, cond, extra=""):
    results.append(bool(cond))
    print(f"[{'OK ' if cond else 'MAL'}] {name}{(' -> ' + str(extra)) if extra and not cond else ''}")


def upload(content, dry_run):
    return client.post(API, params={"dry_run": dry_run}, files={"file": ("usuarios.xlsx", content)})


db = SessionLocal()


def created():
    db.expire_all()
    return db.query(User).filter(User.email.like(f"%@{DOMAIN}")).order_by(User.email).all()


loc = Location(name=f"Sucursal Núm {TAG}", type="branch", is_active=True)
dep = Department(name=f"Depto prueba {TAG}", is_active=True)
off = Department(name=f"Depto inactivo {TAG}", is_active=False)
db.add_all([loc, dep, off])
db.commit()
try:
    r = client.get(f"{API}/template")
    check("descarga la plantilla", r.status_code == 200, r.text[:200])
    template = r.content
    wb = load_workbook(io.BytesIO(template))
    catalogs = [c.value for row in wb["Catálogos"].iter_rows() for c in row]
    check("trae los catálogos activos", loc.name in catalogs and dep.name in catalogs)
    check("no trae los desactivados", off.name not in catalogs)
    check("tiene 4 listas desplegables", len(wb["Usuarios"].data_validations.dataValidation) == 4)

    def fill(rows):
        book = load_workbook(io.BytesIO(template))
        for n, values in enumerate(rows, start=2):
            for col, value in enumerate(values, start=1):
                book["Usuarios"].cell(row=n, column=col, value=value)
        out = io.BytesIO()
        book.save(out)
        return out.getvalue()

    check("plantilla vacía: avisa", upload(template, True).status_code == 400)

    good = [
        ["Ana Prueba", f"Ana@{DOMAIN}", "clave-segura-1", loc.name, dep.name, None, None],
        # contraseña como número; catálogos sin acentos ni mayúsculas
        ["Beto Prueba", f"beto@{DOMAIN}", 12345678, f"sucursal num {TAG}", dep.name.upper(), "soporte", "Sí"],
        ["Caro Prueba", f"caro@{DOMAIN}", "00123456", None, dep.name, "Administrador", "No"],
    ]
    r = upload(fill(good), True)
    check("revisión sin errores", r.status_code == 200 and r.json()["error_count"] == 0, r.text)
    check("la revisión no crea usuarios", created() == [])
    check("la respuesta no lleva contraseñas", "clave-segura-1" not in r.text and "00123456" not in r.text)

    bad = good + [
        ["X", "no-es-correo", "corta", "No existe", off.name, "Jefe", "Quizá"],
        ["Ana Dos", f"ana@{DOMAIN}", "clave-segura-1", loc.name, dep.name],
        ["Sin Ubicación", f"sin@{DOMAIN}", "clave-segura-1", None, dep.name],
        ["Espacio", f"espacio@{DOMAIN}", "clave-segura-1 ", loc.name, dep.name],
    ]
    r = upload(fill(bad), False).json()
    errors = {i["row"]: i["errors"] for i in r["items"]}
    check("con errores no crea a nadie", r["created"] == 0 and r["error_count"] == 4 and created() == [], r)
    check("reúne todos los errores de la fila", len(errors[5]) == 7, errors[5])
    check("detecta correo repetido en el archivo", "fila 2" in " ".join(errors[6]), errors[6])
    check("usuario sin ubicación", errors[7] == ["Falta la ubicación."], errors[7])
    check("contraseña con espacio al final", len(errors[8]) == 1, errors[8])

    r = upload(fill(good), False)
    users = created()
    check("crea los usuarios", r.json().get("created") == 3 and len(users) == 3, r.text)
    ana, beto, caro = users
    check("correo en minúsculas y valores por defecto",
          ana.email == f"ana@{DOMAIN}" and ana.role == "user" and not ana.can_authorize and ana.is_active)
    check("rol, ubicación, departamento y autorización",
          (beto.role, beto.location_id, beto.department_id, beto.can_authorize) == ("support", loc.id, dep.id, True))
    check("contraseña numérica y con ceros",
          verify_password("12345678", beto.password_hash) and verify_password("00123456", caro.password_hash))

    r = upload(fill(good), False).json()
    check("subirlo dos veces no duplica", r["created"] == 0 and r["error_count"] == 3 and len(created()) == 3)

    check("archivo que no es Excel", upload(b"hola", True).status_code == 400)
    check("archivo de más de 2 MB", upload(b"0" * (2 * 1024 * 1024 + 1), True).status_code == 400)
    other = Workbook()
    other.active.append(["Nombre", "Algo"])
    out = io.BytesIO()
    other.save(out)
    r = upload(out.getvalue(), True)
    check("Excel sin las columnas", r.status_code == 400 and "faltan columnas" in r.text, r.text)

    many = [[f"Masivo {i}", f"m{i}@{DOMAIN}", f"clave-{i:05d}", loc.name, dep.name] for i in range(MAX_ROWS + 1)]
    check("más filas del máximo", upload(fill(many), True).status_code == 400)
    start = time.time()
    r = upload(fill(many[:MAX_ROWS]), False)
    seconds = time.time() - start
    print(f"      {MAX_ROWS} usuarios en {seconds:.1f} s")
    check("el máximo se crea antes de que corte el proxy (60 s)",
          r.json().get("created") == MAX_ROWS and seconds < 45, seconds)

    for role in ("support", "user"):
        current["user"] = SimpleNamespace(id=0, role=role, is_active=True)
        check(f"{role} no puede usarla",
              client.get(f"{API}/template").status_code == 403 and upload(template, True).status_code == 403)
finally:
    db.rollback()
    db.query(User).filter(User.email.like(f"%@{DOMAIN}")).delete(synchronize_session=False)
    db.commit()
    for obj in (loc, dep, off):
        db.delete(obj)
    db.commit()
    db.close()

ok = sum(results)
print(f"\n{ok}/{len(results)} pruebas correctas; datos de prueba borrados")
sys.exit(0 if ok == len(results) else 1)
