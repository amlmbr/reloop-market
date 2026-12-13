"""E-mails d'alerte (ADR-033) : rendu PUR (texte et HTML), calendrier des nouvelles tentatives, classement des échecs d'envoi et transports. Aucun secret ni jeton dans un message ;
le lien mène à un écran authentifié du back-office (la connexion se fait là-bas : jamais de JWT dans l'adresse)."""
from __future__ import annotations

import html
import smtplib
import socket
import ssl
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")

TYPE_LABEL = {"LOW_STOCK": "Stock bas", "WAREHOUSE_SATURATION": "Saturation d'entrepôt", "PAYMENT_FAILURE": "Échecs de paiement", "ORDER_SPIKE": "Pic de commandes", "CART_ABANDONED": "Panier abandonné"}
SEVERITY_LABEL = {"INFO": "information", "WARNING": "avertissement", "CRITICAL": "critique"}
TRANSITION_LABEL = {"OPENED": "Nouvelle alerte", "RESOLVED": "Alerte résolue", "REMINDER": "Rappel : alerte non acquittée"}
EXPECTED_ACTION = {
    "LOW_STOCK": "Vérifier le stock de la référence et déclencher un réapprovisionnement ou une réception.",
    "WAREHOUSE_SATURATION": "Contrôler le taux de remplissage de l'entrepôt et libérer ou répartir des emplacements.",
    "PAYMENT_FAILURE": "Examiner les paiements refusés et contacter le service de paiement si le taux reste anormal.",
    "ORDER_SPIKE": "Vérifier la capacité de préparation et de livraison pour absorber le pic de commandes.",
    "CART_ABANDONED": "Relancer le client (panier laissé sans commande) ou vérifier qu'aucun obstacle de paiement ou de stock ne l'a bloqué.",
}
RESOLVED_ACTION = "Aucune action : la condition a disparu. Clôturer le suivi si besoin."


def reference(incident_id: int) -> str:
    return f"ALERT-{incident_id}"


def link(public_url: str, incident_id: int) -> str:
    return f"{public_url.rstrip('/')}/alerts?incident={incident_id}"


def render(incident: dict, transition: str, team: str, public_url: str) -> tuple[str, str, str]:
    """(sujet, texte, html). Le message ne dit que ce qui est utile : référence, type, sévérité, date, objet, constat, action attendue, équipe, lien."""
    ref = reference(incident["id"])
    kind = TYPE_LABEL.get(incident["alert_type"], incident["alert_type"])
    sev = SEVERITY_LABEL.get(incident["severity"], incident["severity"])
    when = incident["event_time"].astimezone(PARIS).strftime("%d/%m/%Y %H:%M (heure de Paris)") if isinstance(incident["event_time"], datetime) else str(incident["event_time"])
    action = RESOLVED_ACTION if transition == "RESOLVED" else EXPECTED_ACTION.get(incident["alert_type"], "Examiner l'alerte.")
    subject = f"[ReLoop] {TRANSITION_LABEL[transition]} · {sev} · {kind} · {ref}"
    url = link(public_url, incident["id"])
    lines = [
        f"{TRANSITION_LABEL[transition]}", "",
        f"Référence : {ref}", f"Type : {kind}", f"Sévérité : {sev}", f"Date du fait : {when}",
        f"Objet concerné : {incident.get('subject') or 'non précisé'}", f"Constat : {incident['message']}",
        f"Action attendue : {action}", f"Équipe responsable : {incident.get('team') or team}", "",
        f"Ouvrir l'alerte (connexion requise) : {url}", "",
        "Message automatique ReLoop Market. Acquitter une alerte ne répare rien : la condition reste suivie par le moteur de la règle.",
    ]
    rows = [("Référence", ref), ("Type", kind), ("Sévérité", sev), ("Date du fait", when), ("Objet concerné", incident.get("subject") or "non précisé"), ("Constat", incident["message"]),
            ("Action attendue", action), ("Équipe responsable", incident.get("team") or team)]
    table = "".join(f"<tr><th align='left' style='padding:4px 12px 4px 0'>{html.escape(k)}</th><td>{html.escape(str(v))}</td></tr>" for k, v in rows)
    body = (f"<html><body style='font-family:Arial,sans-serif'><h2>{html.escape(TRANSITION_LABEL[transition])}</h2><table>{table}</table>"
            f"<p><a href='{html.escape(url)}'>Ouvrir l'alerte (connexion requise)</a></p>"
            "<p style='color:#555'>Message automatique ReLoop Market. Acquitter une alerte ne répare rien.</p></body></html>")
    return subject, "\n".join(lines), body


def build_message(subject: str, text: str, body_html: str, sender: str, recipient: str, key: str, possible_duplicate: bool = False) -> EmailMessage:
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = subject, sender, recipient
    m["X-ReLoop-Notification-Key"] = key
    if possible_duplicate:
        m["X-ReLoop-Possible-Duplicate"] = "true"     # un envoi précédent a pu aboutir sans que nous le sachions : risque de doublon, signalé au lecteur
    m.set_content(text)
    m.add_alternative(body_html, subtype="html")
    return m


def backoff_seconds(attempts: int) -> float:
    """Délai avant la tentative suivante après `attempts` essais : 30 s, 60 s, 120 s… plafonné à 10 minutes."""
    return float(min(30 * 2 ** max(attempts - 1, 0), 600))


# ---- classement des échecs d'envoi -------------------------------------------------------------------------------------------------------------
NOT_SENT, UNCERTAIN, REFUSED = "NOT_SENT", "UNCERTAIN", "REFUSED"


def classify(error: BaseException) -> str:
    """NOT_SENT : le message n'a pas pu partir (connexion refusée, DNS) -> nouvelle tentative sûre ; REFUSED : le serveur refuse (adresse, expéditeur) -> inutile de réessayer ;
    UNCERTAIN : coupure ou délai pendant l'envoi -> peut-être accepté : nouvelle tentative marquée « doublon possible »."""
    if isinstance(error, (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPAuthenticationError)):
        return REFUSED
    if isinstance(error, smtplib.SMTPResponseException) and 500 <= error.smtp_code < 600:
        return REFUSED
    if isinstance(error, (smtplib.SMTPConnectError, ConnectionRefusedError, socket.gaierror)):
        return NOT_SENT
    if isinstance(error, (smtplib.SMTPServerDisconnected, TimeoutError, socket.timeout, ConnectionResetError)):
        return UNCERTAIN
    return NOT_SENT


@dataclass
class SmtpTransport:
    """Transport SMTP. En mode `capture`, c'est Mailpit : aucun message ne quitte la plateforme."""
    host: str
    port: int
    user: str = ""
    password: str = ""
    starttls: bool = False
    timeout: float = 8.0
    name: str = "capture"

    def send(self, message: EmailMessage) -> None:
        with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as s:
            if self.starttls:
                s.starttls(context=ssl.create_default_context())
            if self.user:
                s.login(self.user, self.password)
            s.send_message(message)
