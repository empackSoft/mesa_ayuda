"""
Prueba de punta a punta: menciones con @ y autorizaciones de un ticket.
Crea usuarios y un ticket temporales, recorre el flujo por la API y al final borra todo.

Uso (Local o VPS, NO envía correos):
    docker compose exec backend python test/test_menciones.py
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
from models.incidencia import Incidencia  # noqa: E402
from models.location import Location  # noqa: E402
from models.subincidencia import Subincidencia  # noqa: E402
from models.user import User  # noqa: E402

API = "/mesa_ayuda/api"
TAG = uuid.uuid4().hex[:6]
results = []
current = {}

app.dependency_overrides[get_current_user] = lambda: current["user"]
client = TestClient(app)


def as_user(u):
    current["user"] = u


def check(name, cond, extra=""):
    results.append(cond)
    print(f"[{'OK ' if cond else 'MAL'}] {name}{(' -> ' + str(extra)) if extra and not cond else ''}")


def call(method, path, user, **kw):
    as_user(user)
    return client.request(method, API + path, **kw)


db = SessionLocal()
created_user_ids = []
ticket_id = None
try:
    location = db.query(Location).first()
    sub = db.query(Subincidencia).join(Incidencia).filter(
        Incidencia.is_active == True, Subincidencia.is_active == True  # noqa: E712
    ).first()
    assert location and sub, "Faltan ubicaciones o categorías en la base"

    def mk(name, role, can_authorize=False):
        u = User(
            name=f"Prueba {name} {TAG}", email=f"prueba.{name.lower()}.{TAG}@example.test",
            password_hash="x", role=role, location_id=location.id, is_active=True,
            can_authorize=can_authorize
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        created_user_ids.append(u.id)
        return SimpleNamespace(id=u.id, name=u.name, role=u.role, email=u.email,
                               location_id=u.location_id, is_active=True, can_authorize=can_authorize)

    creator = mk("Sucursal", "user")
    supervisor = mk("Supervisor", "user", can_authorize=True)
    director = mk("Director", "user", can_authorize=True)
    outsider = mk("Ajeno", "user")
    colega = mk("Colega", "user")  # usuario normal: se le menciona, no autoriza
    support = mk("Soporte", "support")
    support2 = mk("Soporte2", "support")

    # 1. Crear ticket
    r = call("POST", "/tickets/", creator, json={
        "incidencia_id": sub.incidencia_id, "subincidencia_id": sub.id,
        "description": "Prueba automática de menciones, se borra al terminar"
    })
    check("crear ticket", r.status_code == 201, r.text)
    ticket_id = r.json()["id"]

    # 2. Buscador
    r = call("GET", "/users/search", creator, params={"q": f"Supervisor {TAG}"})
    check("buscador encuentra al supervisor", any(u["id"] == supervisor.id for u in r.json()), r.text)
    r = call("GET", "/users/search?q=a", creator)
    check("buscador pide 2 letras", r.status_code == 200 and r.json() == [], r.text)

    # 3. Ajeno no ve el ticket
    check("ajeno no ve el ticket", call("GET", f"/tickets/{ticket_id}", outsider).status_code == 403)

    # 4. Errores de mención
    r = call("POST", f"/tickets/{ticket_id}/comments", creator, json={
        "body": "me pido a mí", "mention_user_ids": [creator.id], "request_authorization": True})
    check("solicitante no puede autorizarse", r.status_code == 400, r.text)
    r = call("POST", f"/tickets/{ticket_id}/comments", outsider, json={
        "body": "hola", "mention_user_ids": [supervisor.id]})
    check("ajeno no puede comentar ni mencionar", r.status_code == 403, r.text)
    r = call("POST", f"/tickets/{ticket_id}/comments", support, json={
        "body": "nota", "is_internal": True, "mention_user_ids": [supervisor.id]})
    check("en nota interna no se menciona a un usuario normal", r.status_code == 400, r.text)
    r = call("POST", f"/tickets/{ticket_id}/comments", creator, json={
        "body": "autoriza tú", "mention_user_ids": [colega.id], "request_authorization": True})
    check("no se pide autorización a quien no tiene permiso", r.status_code == 400, r.text)
    n_comments = len(call("GET", f"/tickets/{ticket_id}/comments", creator).json())
    check("un error de mención no deja comentario guardado", n_comments == 0, n_comments)

    # 5. Pedir autorización al supervisor (y mencionar a un colega sin permiso)
    r = call("POST", f"/tickets/{ticket_id}/comments", creator, json={
        "body": f"@{supervisor.name} me autorizas por favor, @{colega.name} para que estés enterado",
        "mention_user_ids": [supervisor.id, colega.id], "request_authorization": True})
    check("pedir autorización", r.status_code == 201, r.text)
    parts = {p["user_id"]: p["approval_status"]
             for p in call("GET", f"/tickets/{ticket_id}", support).json()["participants"]}
    check("solo el que tiene permiso queda pendiente; el colega solo mencionado",
          parts.get(supervisor.id) == "pending" and colega.id in parts and parts[colega.id] is None, parts)
    check("colega mencionado ve el ticket", call("GET", f"/tickets/{ticket_id}", colega).status_code == 200)
    check("colega no puede autorizar",
          call("POST", f"/tickets/{ticket_id}/authorization", colega, json={"approve": True}).status_code == 403)
    r = call("GET", "/users/search", creator, params={"q": f"Supervisor {TAG}"})
    check("buscador marca quién autoriza", r.json() and r.json()[0].get("can_authorize") is True, r.text)
    t = call("GET", f"/tickets/{ticket_id}", supervisor).json()
    check("supervisor ve el ticket", t.get("id") == ticket_id, t)
    check("estado: pendiente", t.get("authorization_state") == "pending", t.get("authorization_state"))

    # 6. Soporte: asigna pero no avanza
    r = call("PATCH", f"/tickets/{ticket_id}/assign", support, json={"assigned_to_user_id": support.id})
    check("asignar con autorización pendiente deja Abierto", r.status_code == 200 and r.json()["status"] == "open", r.text)
    r = call("PATCH", f"/tickets/{ticket_id}/status", support, json={"status": "in_progress"})
    check("no avanza sin autorización", r.status_code == 400, r.text)

    # 7. Lo que el mencionado NO puede hacer
    check("mencionado no cambia estado",
          call("PATCH", f"/tickets/{ticket_id}/status", supervisor, json={"status": "in_progress"}).status_code == 403)
    check("mencionado no cancela",
          call("PATCH", f"/tickets/{ticket_id}/cancel", supervisor, json={"reason": "no quiero"}).status_code == 403)
    check("mencionado no contesta encuesta",
          call("POST", f"/tickets/{ticket_id}/survey", supervisor, json={"rating": 5}).status_code in (400, 403))
    check("mencionado no sube archivos",
          call("POST", f"/tickets/{ticket_id}/attachment", supervisor,
               files={"file": ("a.txt", b"hola", "text/plain")}).status_code == 403)
    check("mencionado no ve calificación del usuario",
          call("GET", f"/tickets/{ticket_id}/user-rating", supervisor).status_code == 403)
    check("mencionado ve adjuntos", call("GET", f"/tickets/{ticket_id}/attachments", supervisor).status_code == 200)

    # 7b. Menciones en notas internas: solo entre Soporte/Admin, solo avisan
    r = call("POST", f"/tickets/{ticket_id}/comments", support, json={
        "body": f"@{support2.name} revisa esta nota", "is_internal": True,
        "mention_user_ids": [support2.id], "request_authorization": True})
    check("nota interna no pide autorización", r.status_code == 400, r.text)
    r = call("POST", f"/tickets/{ticket_id}/comments", support, json={
        "body": f"@{support2.name} revisa esta nota interna", "is_internal": True,
        "mention_user_ids": [support2.id]})
    check("soporte menciona a otro de soporte en nota interna", r.status_code == 201, r.text)
    n = db.execute(text("SELECT count(*) FROM notifications WHERE user_id = :u AND ticket_id = :t"),
                   {"u": support2.id, "t": ticket_id}).scalar()
    check("el de soporte mencionado recibe aviso en la campanita", n > 0, n)
    parts = [p["user_id"] for p in call("GET", f"/tickets/{ticket_id}", support).json()["participants"]]
    check("mención interna no lo agrega como participante", support2.id not in parts, parts)
    bodies = [c["body"] for c in call("GET", f"/tickets/{ticket_id}/comments", creator).json()]
    check("el solicitante no ve la nota interna con mención", "revisa esta nota interna" not in " ".join(bodies))

    # 8. Notas internas no las ve el mencionado
    call("POST", f"/tickets/{ticket_id}/comments", support, json={"body": "nota secreta", "is_internal": True})
    bodies = [c["body"] for c in call("GET", f"/tickets/{ticket_id}/comments", supervisor).json()]
    check("mencionado no ve notas internas", "nota secreta" not in bodies, bodies)
    r = call("POST", f"/tickets/{ticket_id}/comments", supervisor, json={"body": "lo reviso"})
    check("mencionado escribe en la conversación", r.status_code == 201, r.text)

    # 9. Pendientes del supervisor
    pend = call("GET", "/tickets/authorizations?pending_only=true", supervisor).json()
    check("aparece en 'Por autorizar' del supervisor", any(x["id"] == ticket_id for x in pend), pend)

    # 10. Turnar al director
    r = call("POST", f"/tickets/{ticket_id}/comments", supervisor, json={
        "body": f"@{director.name} esto lo autoriza usted",
        "mention_user_ids": [director.id], "request_authorization": True})
    check("supervisor turna al director", r.status_code == 201, r.text)
    parts = {p["user_id"]: p["approval_status"] for p in call("GET", f"/tickets/{ticket_id}", support).json()["participants"]}
    check("supervisor queda 'turnado' y director 'pendiente'",
          parts.get(supervisor.id) == "forwarded" and parts.get(director.id) == "pending", parts)
    check("supervisor ya no puede decidir",
          call("POST", f"/tickets/{ticket_id}/authorization", supervisor, json={"approve": True}).status_code == 403)

    # 11. Director no autoriza
    r = call("POST", f"/tickets/{ticket_id}/authorization", director, json={"approve": False})
    check("no autorizar pide motivo", r.status_code == 400, r.text)
    r = call("POST", f"/tickets/{ticket_id}/authorization", director, json={"approve": False, "comment": "Falta la cotización"})
    check("director no autoriza", r.status_code == 200 and r.json()["authorization_state"] == "rejected", r.text)
    check("no autorizado no cancela el ticket", r.json()["status"] == "open", r.json()["status"])
    r = call("PATCH", f"/tickets/{ticket_id}/status", support, json={"status": "in_progress"})
    check("rechazado bloquea el avance", r.status_code == 400, r.text)

    # 12. Se aclara y se vuelve a pedir; ahora autoriza
    r = call("POST", f"/tickets/{ticket_id}/comments", creator, json={
        "body": f"@{director.name} ya adjunté la cotización",
        "mention_user_ids": [director.id], "request_authorization": True})
    check("volver a pedir autorización", r.status_code == 201, r.text)
    r = call("POST", f"/tickets/{ticket_id}/authorization", director, json={"approve": True, "comment": "Adelante"})
    check("director autoriza", r.status_code == 200 and r.json()["authorization_state"] == "approved", r.text)
    bodies = [c["body"] for c in call("GET", f"/tickets/{ticket_id}/comments", creator).json()]
    check("la decisión queda en la conversación", any(b.startswith("Autorizado.") for b in bodies), bodies)
    r = call("PATCH", f"/tickets/{ticket_id}/status", support, json={"status": "in_progress"})
    check("con autorización ya avanza", r.status_code == 200 and r.json()["status"] == "in_progress", r.text)

    # 13. Retirar solicitud
    call("POST", f"/tickets/{ticket_id}/comments", support, json={
        "body": f"@{supervisor.name} confirma también", "mention_user_ids": [supervisor.id], "request_authorization": True})
    check("ajeno no retira",
          call("POST", f"/tickets/{ticket_id}/authorization/{supervisor.id}/withdraw", outsider).status_code == 403)
    check("solicitante (no la pidió) no retira",
          call("POST", f"/tickets/{ticket_id}/authorization/{supervisor.id}/withdraw", creator).status_code == 403)
    r = call("POST", f"/tickets/{ticket_id}/authorization/{supervisor.id}/withdraw", support)
    check("soporte retira la solicitud", r.status_code == 200 and r.json()["authorization_state"] == "approved", r.text)

    # 14. Historial y campanita
    actions = [h["action"] for h in call("GET", f"/tickets/{ticket_id}/history", support).json()]
    for a in ("MENTION", "AUTH_REQUEST", "AUTH_FORWARD", "AUTH_REJECTED", "AUTH_APPROVED", "AUTH_WITHDRAW"):
        check(f"historial registra {a}", a in actions, actions)
    n = db.execute(text("SELECT count(*) FROM notifications WHERE user_id = :u AND ticket_id = :t"),
                   {"u": director.id, "t": ticket_id}).scalar()
    check("el director recibió avisos en la campanita", n > 0, n)

finally:
    # Limpieza: todo lo creado por la prueba
    if ticket_id:
        for table in ("notifications", "ticket_participants", "ticket_comments", "ticket_history",
                      "ticket_attachments", "ticket_surveys", "ticket_user_ratings"):
            try:
                db.execute(text(f"DELETE FROM {table} WHERE ticket_id = :t"), {"t": ticket_id})
                db.commit()
            except Exception:
                db.rollback()
        db.execute(text("DELETE FROM tickets WHERE id = :t"), {"t": ticket_id})
        db.commit()
    if created_user_ids:
        db.execute(text("DELETE FROM notifications WHERE user_id = ANY(:ids)"), {"ids": created_user_ids})
        db.execute(text("DELETE FROM users WHERE id = ANY(:ids)"), {"ids": created_user_ids})
        db.commit()
    db.close()

ok = sum(results)
print(f"\n{ok}/{len(results)} pruebas correctas; datos de prueba borrados")
sys.exit(0 if ok == len(results) else 1)
