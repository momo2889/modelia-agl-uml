"""Envoi des codes de vérification par email (OTP à 6 chiffres).

Supporte trois modes, choisis automatiquement selon l'environnement :
1. Resend API (`RESEND_API_KEY`) — recommandé sur Render (HTTP HTTPS, aucun port SMTP bloqué).
2. SMTP standard (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM`) — ex. Gmail App Password / Brevo.
3. Mode démonstration local (aucune config mail) : renvoie `sent_via="demo"` avec un flag permettant
   de tester tout le parcours OTP sans bloquer les soutenances/tests.
"""

from __future__ import annotations

import json
import os
import smtplib
import urllib.error
import urllib.request
from dataclasses import dataclass
from email.message import EmailMessage


@dataclass(frozen=True)
class EmailSendResult:
    delivered: bool
    channel: str  # "resend" | "smtp" | "demo"
    message: str


def send_verification_code_email(recipient: str, code: str) -> EmailSendResult:
    """Envoie un code OTP à 6 chiffres à l'adresse email indiquée."""
    subject = f"Votre code de vérification Modelia : {code}"
    text_body = (
        f"Bonjour,\n\n"
        f"Voici votre code de vérification pour créer votre compte sur Modelia (AGL UML) :\n\n"
        f"    {code}\n\n"
        f"Ce code est valable pendant 10 minutes.\n"
        f"Si vous n'êtes pas à l'origine de cette demande, ignorez ce message.\n"
    )
    html_body = (
        f"<div style='font-family:Inter,Arial,sans-serif;max-width:480px;margin:0 auto;padding:24px;"
        f"border:1px solid #e2e8f0;border-radius:8px;color:#0f172a'>"
        f"<h2 style='margin:0 0 8px;font-size:18px'>Modelia — Vérification d'email</h2>"
        f"<p style='color:#475569;font-size:14px'>Saisissez ce code à 6 chiffres pour valider votre adresse :</p>"
        f"<div style='font-size:28px;font-weight:700;letter-spacing:6px;padding:14px;text-align:center;"
        f"background:#f1f5f9;border-radius:6px;margin:16px 0'>{code}</div>"
        f"<p style='color:#64748b;font-size:12px;margin:0'>Valable 10 minutes. Ignorez cet email si vous n'avez rien demandé.</p>"
        f"</div>"
    )

    resend_key = os.getenv("RESEND_API_KEY", "").strip()
    if resend_key:
        sender = os.getenv("MAIL_FROM", "Modelia <onboarding@resend.dev>").strip()
        payload = json.dumps(
            {
                "from": sender,
                "to": [recipient],
                "subject": subject,
                "html": html_body,
                "text": text_body,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://api.resend.com/emails",
            data=payload,
            headers={
                "Authorization": f"Bearer {resend_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                if 200 <= resp.status < 300:
                    return EmailSendResult(True, "resend", "Code envoyé par email.")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            return EmailSendResult(False, "resend", f"Échec d'envoi via Resend : {exc}")

    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass = os.getenv("SMTP_PASS", "").strip()
    if smtp_host and smtp_user and smtp_pass:
        smtp_port = int(os.getenv("SMTP_PORT", "587"))
        smtp_from = os.getenv("SMTP_FROM", smtp_user).strip()
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = smtp_from
        msg["To"] = recipient
        msg.set_content(text_body)
        msg.add_alternative(html_body, subtype="html")
        try:
            with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
                server.starttls()
                server.login(smtp_user, smtp_pass)
                server.send_message(msg)
            return EmailSendResult(True, "smtp", "Code envoyé par email.")
        except (smtplib.SMTPException, OSError) as exc:
            return EmailSendResult(False, "smtp", f"Échec d'envoi SMTP : {exc}")

    # Mode démo sans configuration email
    return EmailSendResult(
        delivered=False,
        channel="demo",
        message="Serveur email non configuré (ajoutez RESEND_API_KEY ou SMTP_*). Code affiché pour test.",
    )
