"""
Diagnóstico de entrega: manda el MISMO aviso en 6 variantes, quitando una cosa a la vez,
para ver cuál bloquea el filtro antispam (el que no llegue señala la causa).

Todas salen por el mismo SMTP y se arman igual que en emailService._deliver.
El asunto empieza con la letra de la variante: [A], [B], ... para identificarlas al llegar.

Uso (dentro del contenedor):
    docker compose exec backend python -m test.test_email_variantes sistemas5@empack.com.mx
"""
import re
import smtplib
import ssl
import sys
import time
from datetime import datetime
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from services.emailService import (
    SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM, SMTP_USE_TLS,
    FRONTEND_URL, _add_html,
)
from services.emailTemplates import render_password_reset_email

LINK = f"{FRONTEND_URL}/restablecer-contrasena?token=PRUEBA-ENLACE-NO-VALIDO"
TEXTO_SIN_LINK = (
    "Hola René:\n\n"
    "Este es un correo de diagnóstico de la Mesa de Ayuda EmPack.\n"
    "Acentos y ñ: canción, año, información.\n\n"
    "Sistema Mesa de Ayuda EmPack"
)
TEXTO_CON_LINK = (
    "Hola René:\n\n"
    "Recibimos una solicitud para restablecer tu contraseña de la Mesa de Ayuda.\n\n"
    "Abre este link para elegir una nueva (vence en 30 minutos):\n"
    f"{LINK}\n\n"
    "Si no lo solicitaste, ignora este correo: tu contraseña no cambia.\n\n"
    "Sistema Mesa de Ayuda EmPack"
)
HTML_COMPLETO = render_password_reset_email("René Martínez", LINK, 30)
# Mismo HTML pero sin las <img> (sin logo, firma ni mascota incrustados)
HTML_SIN_IMAGENES = re.sub(r"<img[^>]*cid:[^>]*>", "", HTML_COMPLETO)

VARIANTES = [
    ("A", "Prueba de diagnóstico", TEXTO_SIN_LINK, None),
    ("B", "Restablecer tu contraseña", TEXTO_SIN_LINK, None),
    ("C", "Prueba de diagnóstico", TEXTO_CON_LINK, None),
    ("D", "Prueba de diagnóstico", TEXTO_CON_LINK, HTML_SIN_IMAGENES),
    ("E", "Prueba de diagnóstico", TEXTO_CON_LINK, HTML_COMPLETO),
    ("F", "Restablecer tu contraseña", TEXTO_CON_LINK, HTML_COMPLETO),
]
DESCRIPCION = {
    "A": "texto simple, asunto neutro (control: debe llegar)",
    "B": "texto simple, asunto 'Restablecer tu contraseña'",
    "C": "texto con el link de restablecer, asunto neutro",
    "D": "HTML del sistema SIN imágenes, asunto neutro",
    "E": "HTML del sistema CON imágenes, asunto neutro",
    "F": "idéntico al del sistema (asunto + HTML + imágenes)",
}


def build(to: str, letra: str, asunto: str, texto: str, html: str | None) -> bytes:
    hora = datetime.now().strftime("%H:%M:%S")
    message = EmailMessage()
    message["From"] = SMTP_FROM
    message["To"] = to
    message["Subject"] = f"[{letra}] {asunto} {hora}"
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid(domain=SMTP_FROM.split("@")[-1])
    message.set_content(texto, charset="utf-8")
    if html:
        _add_html(message, html)
    return message.as_bytes()


def run(to: str):
    print(f"SMTP {SMTP_HOST}:{SMTP_PORT} como {SMTP_USER} → {to}\n")
    context = ssl.create_default_context()
    if SMTP_USE_TLS:
        server = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15)
        server.ehlo()
        server.starttls(context=context)
        server.ehlo()
    else:
        server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=context, timeout=15)

    with server:
        server.login(SMTP_USER, SMTP_PASSWORD)
        for letra, asunto, texto, html in VARIANTES:
            raw = build(to, letra, asunto, texto, html)
            refused = server.sendmail(SMTP_FROM, [to], raw)
            estado = f"RECHAZADO {refused}" if refused else "aceptado"
            print(f"[{letra}] {len(raw) // 1024:>3} KB  {estado:<9}  {DESCRIPCION[letra]}")
            time.sleep(2)

    print("\nEspera unos minutos y anota qué letras llegaron (revisa también 'Correo no deseado').")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Uso: python -m test.test_email_variantes correo@dominio.com")
    run(sys.argv[1])
