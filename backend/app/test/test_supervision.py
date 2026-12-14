"""
Prueba de punta a punta: supervisión de tickets (por ubicación, persona y departamento).
Crea una ubicación, un departamento, usuarios y tickets temporales; al final borra todo.

Uso (Local o VPS, NO envía correos):
    docker compose exec backend python test/test_supervision.py
"""
import os
import sys
import uuid
from types import SimpleNamespace

os.environ["NOTIFICATIONS_ENABLED"] = "false"  # antes de importar la app
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from database import SessionLocal  # noqa: E402
from dependencies.auth import get_current_user  # noqa: E402
from main import app  # noqa: E402
from models.department import Department  # noqa: E402
from models.incidencia import Incidencia  # noqa: E402
from models.location import Location  # noqa: E402
from models.subincidencia import Subincidencia  # noqa: E402
from models.ticket import Ticket  # noqa: E402
from models.user import User  # noqa: E402
from services.supervisionService import supervisor_emails  # noqa: E402

API = "/mesa_ayuda/api"
TAG = uuid.uuid4().hex[:6]
results = []
current = {}

app.dependency_overrides[get_current_user] = lambda: current["user"]
client = TestClient(app)


def check(name, cond, extra=""):
    results.append(bool(cond))
    print(f"[{'OK ' if cond else 'MAL'}] {name}{(' -> ' + str(extra)) if extra and not cond else ''}")


def call(method, path, user, **kw):
    current["user"] = user
    return client.request(method, API + path, **kw)


db = SessionLocal()
user_ids, ticket_ids, location_ids, department_ids = [], [], [], []
try:
    sub = db.query(Subincidencia).join(Incidencia).filter(
        Incidencia.is_active == True, Subincidencia.is_active == True  # noqa: E712
    ).first()
    other_location = db.query(Location).first()
    assert sub and other_location, "Faltan ubicaciones o categorías en la base"

    loc = Location(name=f"Sucursal prueba {TAG}", type="branch", is_active=True)
    dep = Department(name=f"Depto prueba {TAG}", is_active=True)
    db.add_all([loc, dep])
    db.commit()
    location_ids.append(loc.id)
    department_ids.append(dep.id)

    def mk(name, role, location_id, department_id=None, can_authorize=False):
        u = User(
            name=f"Prueba {name} {TAG}", email=f"prueba.{name.lower()}.{TAG}@example.test",
            password_hash="x", role=role, location_id=location_id, department_id=department_id,
            is_active=True, can_authorize=can_authorize
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        user_ids.append(u.id)
        return SimpleNamespace(id=u.id, name=u.name, role=u.role, email=u.email, location_id=location_id,
                               department_id=department_id, is_active=True, can_authorize=can_authorize)

    admin = mk("Admin", "admin", other_location.id)
    sucursal = mk("Sucursal", "user", loc.id)                     # ticket en la sucursal supervisada
    vendedor = mk("Vendedor", "user", other_location.id)          # supervisado por persona
    ventas = mk("Ventas", "user", other_location.id, dep.id)      # supervisado por departamento
    ajeno = mk("Ajeno", "user", other_location.id)                # nadie lo supervisa
    sup_region = mk("SupRegion", "user", other_location.id, can_authorize=True)
    jefe = mk("Jefe", "user", other_location.id)

    def new_ticket(user, text_):
        r = call("POST", "/tickets/", user, json={
            "incidencia_id": sub.incidencia_id, "subincidencia_id": sub.id, "description": text_})
        assert r.status_code == 201, r.text
        ticket_ids.append(r.json()["id"])
        return r.json()["id"]

    t_suc = new_ticket(sucursal, "Prueba supervisión por ubicación")
    t_vend = new_ticket(vendedor, "Prueba supervisión por persona (Teams)")
    t_dep = new_ticket(ventas, "Prueba supervisión por departamento")
    t_ajeno = new_ticket(ajeno, "Prueba ticket no supervisado")

    # 1. Antes de configurar: nadie ve nada
    check("sin supervisión, el supervisor no ve el ticket de la sucursal",
          call("GET", f"/tickets/{t_suc}", sup_region).status_code == 403)
    check("sin supervisión, la pestaña 'De mi equipo' se rechaza",
          call("GET", "/tickets/", sup_region, params={"scope": "team"}).status_code == 403)

    # 2. Configuración (solo admin)
    items_region = {"items": [{"scope_type": "location", "scope_id": loc.id, "notify_level": "summary"}]}
    check("un usuario no puede configurar supervisión",
          call("PUT", f"/users/{sup_region.id}/supervisions", sup_region, json=items_region).status_code == 403)
    r = call("PUT", f"/users/{sup_region.id}/supervisions", admin, json=items_region)
    check("admin asigna la sucursal al supervisor", r.status_code == 200 and r.json()[0]["scope_name"] == loc.name, r.text)
    r = call("PUT", f"/users/{jefe.id}/supervisions", admin, json={"items": [
        {"scope_type": "user", "scope_id": vendedor.id, "notify_level": "all"},
        {"scope_type": "department", "scope_id": dep.id, "notify_level": "none"},
    ]})
    check("admin asigna persona y departamento al jefe", r.status_code == 200 and len(r.json()) == 2, r.text)
    r = call("PUT", f"/users/{jefe.id}/supervisions", admin, json={"items": [
        {"scope_type": "user", "scope_id": jefe.id, "notify_level": "all"}]})
    check("no puede supervisarse a sí mismo", r.status_code == 400, r.text)
    r = call("PUT", f"/users/{jefe.id}/supervisions", admin, json={"items": [
        {"scope_type": "location", "scope_id": 999999999, "notify_level": "all"}]})
    check("rechaza una ubicación que no existe", r.status_code == 400, r.text)
    r = call("PUT", f"/users/{jefe.id}/supervisions", admin, json={"items": [
        {"scope_type": "sucursal", "scope_id": loc.id, "notify_level": "all"}]})
    check("rechaza un tipo inválido", r.status_code == 422, r.text)
    check("el error no borró la supervisión anterior",
          len(call("GET", f"/users/{jefe.id}/supervisions", admin).json()) == 2)

    # 3. Acceso
    check("supervisor ve el ticket de su sucursal", call("GET", f"/tickets/{t_suc}", sup_region).status_code == 200)
    check("supervisor no ve un ticket fuera de su alcance",
          call("GET", f"/tickets/{t_ajeno}", sup_region).status_code == 403)
    check("jefe ve el ticket de su vendedor", call("GET", f"/tickets/{t_vend}", jefe).status_code == 200)
    check("jefe ve el ticket de su departamento", call("GET", f"/tickets/{t_dep}", jefe).status_code == 200)
    check("jefe no ve la sucursal que no supervisa", call("GET", f"/tickets/{t_suc}", jefe).status_code == 403)

    # 4. Lista "De mi equipo"
    r = call("GET", "/tickets/", jefe, params={"scope": "team", "status": "all"})
    ids = {t["id"] for t in r.json()["items"]}
    check("lista del jefe: vendedor + departamento, nada más",
          r.status_code == 200 and ids == {t_vend, t_dep}, ids)
    r = call("GET", "/tickets/", jefe, params={"scope": "team", "status": "all", "created_by_user_id": vendedor.id})
    check("filtro por solicitante dentro del equipo", {t["id"] for t in r.json()["items"]} == {t_vend}, r.text)
    r = call("GET", "/tickets/", jefe, params={"status": "all"})
    check("'Mis tickets' del jefe no incluye a su equipo",
          not ({t["id"] for t in r.json()["items"]} & {t_vend, t_dep}))
    r = call("GET", "/users/me/supervision", jefe).json()
    check("filtros del equipo traen sus solicitantes",
          r["supervises"] and {u["id"] for u in r["requesters"]} == {vendedor.id, ventas.id}, r)
    as_me = call("GET", "/auth/me", jefe).json()
    check("/auth/me avisa que supervisa", as_me.get("supervises") is True, as_me)
    check("/auth/me de un usuario normal: no supervisa",
          call("GET", "/auth/me", ajeno).json().get("supervises") is False)

    # 5. Lo que puede y no puede hacer
    r = call("POST", f"/tickets/{t_vend}/comments", jefe, json={"body": "¿Cómo va la instalación de Teams?"})
    check("supervisor escribe en la conversación", r.status_code == 201, r.text)
    r = call("POST", f"/tickets/{t_vend}/comments", jefe, json={"body": "nota", "is_internal": True})
    check("supervisor no escribe notas internas", r.status_code in (400, 403), r.text)
    r = call("PATCH", f"/tickets/{t_vend}/status", jefe, json={"status": "in_progress"})
    check("supervisor no cambia el estado", r.status_code == 403, r.text)
    r = call("PATCH", f"/tickets/{t_vend}/cancel", jefe, json={"reason": "ya no se necesita"})
    check("supervisor no cancela", r.status_code == 403, r.text)
    r = call("POST", f"/tickets/{t_vend}/survey", jefe, json={"rating": 5})
    check("supervisor no contesta la encuesta", r.status_code in (403, 400, 422), r.text)

    # 6. Sugerencia del @: el supervisor de la sucursal (puede autorizar) sale primero
    r = call("GET", "/users/search", sucursal, params={"q": "", "ticket_id": t_suc})
    check("al escribir @ se sugiere al supervisor de la sucursal",
          r.status_code == 200 and r.json() and r.json()[0]["id"] == sup_region.id and r.json()[0]["suggested"], r.text)
    r = call("GET", "/users/search", ajeno, params={"q": "", "ticket_id": t_suc})
    check("sin acceso al ticket no hay sugerencias", r.status_code == 200 and r.json() == [], r.text)
    r = call("POST", f"/tickets/{t_suc}/comments", sucursal, json={
        "body": f"@{sup_region.name} autoriza por favor",
        "mention_user_ids": [sup_region.id], "request_authorization": True})
    check("se le pide autorización al supervisor sugerido", r.status_code == 201, r.text)

    # 7. Avisos por nivel
    ticket = db.query(Ticket).get(t_suc)
    check("nivel resumen: recibe aviso de ticket nuevo", sup_region.email in supervisor_emails(db, ticket, "new"))
    check("nivel resumen: no recibe cada comentario", sup_region.email not in supervisor_emails(db, ticket, "update"))
    check("nivel resumen: recibe el cierre", sup_region.email in supervisor_emails(db, ticket, "final"))
    t2 = db.query(Ticket).get(t_vend)
    check("nivel todo: recibe cada comentario", jefe.email in supervisor_emails(db, t2, "update"))
    t3 = db.query(Ticket).get(t_dep)
    check("nivel solo ver: sin correos", jefe.email not in supervisor_emails(db, t3, "new"))

    # 8. Catálogo de ubicaciones y quitar la supervisión
    r = call("GET", "/locations/supervisors", admin).json()
    check("catálogo muestra quién supervisa la sucursal", sup_region.name in r.get(str(loc.id), []), r)
    check("un usuario no ve el mapa de supervisores",
          call("GET", "/locations/supervisors", ajeno).status_code == 403)
    call("PUT", f"/users/{jefe.id}/supervisions", admin, json={"items": []})
    check("al quitarla, el jefe deja de ver el ticket", call("GET", f"/tickets/{t_dep}", jefe).status_code == 403)

finally:
    for t in ticket_ids:
        for table in ("notifications", "ticket_participants", "ticket_comments", "ticket_history",
                      "ticket_attachments", "ticket_surveys", "ticket_user_ratings"):
            try:
                db.execute(text(f"DELETE FROM {table} WHERE ticket_id = :t"), {"t": t})
                db.commit()
            except Exception:
                db.rollback()
        db.execute(text("DELETE FROM tickets WHERE id = :t"), {"t": t})
        db.commit()
    if user_ids:
        db.execute(text("DELETE FROM user_supervisions WHERE supervisor_user_id = ANY(:ids)"), {"ids": user_ids})
        db.execute(text("DELETE FROM notifications WHERE user_id = ANY(:ids)"), {"ids": user_ids})
        db.execute(text("DELETE FROM users WHERE id = ANY(:ids)"), {"ids": user_ids})
        db.commit()
    for lid in location_ids:
        db.execute(text("DELETE FROM user_supervisions WHERE scope_type = 'location' AND scope_id = :i"), {"i": lid})
        db.execute(text("DELETE FROM locations WHERE id = :i"), {"i": lid})
    for did in department_ids:
        db.execute(text("DELETE FROM departments WHERE id = :i"), {"i": did})
    db.commit()
    db.close()

ok = sum(results)
print(f"\n{ok}/{len(results)} pruebas correctas; datos de prueba borrados")
sys.exit(0 if ok == len(results) else 1)
