"""Envoi d'un e-mail simple (texte) au réparateur contacté. Serveur de capture (Mailpit) par défaut ; `smtp_host` vide = rien n'est envoyé.

Un échec d'envoi ne bloque jamais le suivi : l'intervention est enregistrée, `repairer_notified` reste faux et le personnel peut recontacter par téléphone."""
from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

from ..core.config import Settings

log = logging.getLogger("reloop.access")


class Mailer:
    def __init__(self, settings: Settings):
        self.host, self.port, self.sender = settings.smtp_host, settings.smtp_port, settings.smtp_from

    def send(self, to: str | None, subject: str, body: str) -> bool:
        if not self.host or not to:
            return False
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self.sender, to, subject
        message.set_content(body)
        try:
            with smtplib.SMTP(self.host, self.port, timeout=3) as smtp:
                smtp.send_message(message)
            return True
        except Exception as error:  # noqa: BLE001 : un serveur d'e-mail arrêté ne doit pas empêcher le suivi
            log.warning("e-mail au réparateur non envoyé", extra={"event": "repairer_mail_failed", "reason": type(error).__name__})
            return False
