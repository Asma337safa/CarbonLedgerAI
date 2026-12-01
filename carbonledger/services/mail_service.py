"""Envoi d'e-mails transactionnels (réinitialisation de mot de passe).

Aucune dépendance obligatoire : si SMTP n'est pas configuré, le service
retourne False et l'interface affiche le jeton uniquement en mode local, avec
un avertissement explicite.
"""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from carbonledger.config import get_secret, smtp_is_configured

logger = logging.getLogger(__name__)


def send_email(to_address: str, subject: str, body: str) -> bool:
    if not smtp_is_configured():
        return False
    host = get_secret("SMTP_HOST")
    port = int(get_secret("SMTP_PORT", "587") or 587)
    user = get_secret("SMTP_USER")
    password = get_secret("SMTP_PASSWORD")
    sender = get_secret("SMTP_FROM", user) or user

    message = EmailMessage()
    message["From"] = sender
    message["To"] = to_address
    message["Subject"] = subject
    message.set_content(body)
    try:
        with smtplib.SMTP(host, port, timeout=20) as server:
            server.starttls()
            server.login(user, password)
            server.send_message(message)
        return True
    except Exception:  # pragma: no cover - dépend du serveur SMTP
        logger.exception("Échec de l'envoi de l'e-mail de réinitialisation")
        return False
