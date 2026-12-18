"""Notification du rapport hebdomadaire par e-mail : une seule par révision et par destinataire, jamais pour une relance sans changement.

  * destinataires : variable REPORT_RECIPIENTS (adresses séparées par des virgules), fournies par l'exploitant ; AUCUNE valeur par défaut, aucune adresse inventée ;
  * transport : « capture » (serveur Mailpit, rien ne quitte la plateforme) par défaut ; « smtp » réel seulement avec un serveur configuré, et les adresses de démonstration
    (@reloop.example) y sont refusées ;
  * un échec d'envoi est ENREGISTRÉ (statut FAILED) et remonte comme échec de la tâche ; il n'invalide jamais le rapport déjà publié.
"""
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from typing import Any

from . import reliability, store
from .exports import euros, local_time

SYNTHETIC_DOMAIN = "@reloop.example"


def recipients() -> list[str]:
    """Destinataires fournis par l'exploitant : variable d'environnement REPORT_RECIPIENTS et/ou variable Airflow `reloop_report_recipients` (modifiable à chaud, sans redéploiement).
    Rien par défaut : aucune adresse n'est jamais inventée."""
    raw = [os.environ.get("REPORT_RECIPIENTS", "")]
    try:
        from airflow.models import Variable
        raw.append(Variable.get("reloop_report_recipients", default_var=""))
    except Exception:  # noqa: BLE001 : hors Airflow (tests unitaires), seule la variable d'environnement compte
        pass
    seen: list[str] = []
    for chunk in raw:
        for a in chunk.split(","):
            if a.strip() and a.strip() not in seen:
                seen.append(a.strip())
    return seen


def transport_name() -> str:
    return os.environ.get("REPORT_NOTIFY_TRANSPORT", "capture").lower()


def build_message(report: dict[str, Any], kind: str, summary: dict[str, Any] | None, to: str, attachments: dict[str, tuple[str, bytes]]) -> EmailMessage:
    revised = kind == "REVISION"
    subject = f"[ReLoop] Chiffre d'affaires hebdomadaire {report['week_label']} — révision {report['revision']}" + (" (correction)" if revised else "")
    lines = [f"Semaine {report['week_label']} (du lundi {report['week_start']}, heure de Paris).", "",
             f"CA payé brut : {euros(report['gross_paid_cents'])}", f"Remboursements : {euros(report['refunds_cents'])}", f"Encaissements nets : {euros(report['net_cash_cents'])}",
             f"Commandes payées : {report['paid_orders']} · panier moyen : {euros(report['avg_basket_cents'])}", ""]
    if revised and summary:
        lines.append(f"Cette révision {report['revision']} REMPLACE la révision {summary.get('previous_revision')} : les chiffres ont changé (correction tardive).")
        for field, c in summary["fields"].items():
            lines.append(f"  - {field} : {c['before']} -> {c['after']} ({c['delta']:+d})")
        lines.append("")
    lines += ["Paiements simulés ou en mode test : aucun encaissement réel.",
              f"Calculé le {local_time(report['computed_at'])} — exécution {report['run_id']} — version {report['calc_version']} — curated v{report['curated_version']}.",
              f"Consulter, télécharger ou relancer : {os.environ.get('REPORT_PUBLIC_URL', 'http://localhost:8082')}/reports (écran authentifié du back-office)."]
    msg = EmailMessage()
    msg["From"] = os.environ.get("REPORT_SMTP_FROM", "rapports@reloop.example")
    msg["To"] = to
    msg["Subject"] = subject
    msg["X-ReLoop-Report"] = f"{report['week_label']}/rev{report['revision']}"
    msg.set_content("\n".join(lines))
    for fmt, (filename, content) in attachments.items():
        maintype, subtype = {"pdf": ("application", "pdf"), "xlsx": ("application", "vnd.openxmlformats-officedocument.spreadsheetml.sheet"), "csv": ("text", "csv")}[fmt]
        msg.add_attachment(content, maintype=maintype, subtype=subtype, filename=filename)
    return msg


def send(msg: EmailMessage) -> None:
    if transport_name() == "smtp":
        host = os.environ.get("REPORT_SMTP_HOST")
        if not host:
            raise RuntimeError("NOT_CONFIGURED : transport smtp demandé sans REPORT_SMTP_HOST")
        if msg["To"].lower().endswith(SYNTHETIC_DOMAIN):
            raise RuntimeError("REFUSED : adresse de démonstration refusée par un transport réel")
        with smtplib.SMTP(host, int(os.environ.get("REPORT_SMTP_PORT", "587")), timeout=15) as s:
            if os.environ.get("REPORT_SMTP_STARTTLS", "true").lower() == "true":
                s.starttls()
            if os.environ.get("REPORT_SMTP_USER"):
                s.login(os.environ["REPORT_SMTP_USER"], os.environ["REPORT_SMTP_PASSWORD"])
            s.send_message(msg)
        return
    with smtplib.SMTP(os.environ.get("REPORT_CAPTURE_HOST", "mailpit"), int(os.environ.get("REPORT_CAPTURE_PORT", "1025")), timeout=15) as s:
        s.send_message(msg)


def notify(conn, report_id: int, report: dict[str, Any], kind: str, summary: dict[str, Any] | None) -> list[dict[str, str]]:
    """Notifie chaque destinataire une seule fois pour cette révision. Retourne le résultat par destinataire ; lève après enregistrement si un envoi a échoué."""
    to_list = recipients()
    if not to_list:
        store.record_notification(conn, report_id, "(aucun destinataire configuré)", kind, "NOT_CONFIGURED", "REPORT_RECIPIENTS est vide : aucun e-mail envoyé")
        return [{"recipient": "-", "status": "NOT_CONFIGURED"}]
    files = store.stored_files(conn, report_id)
    attachments = {f: (files[f][0], files[f][1]) for f in ("pdf", "xlsx") if f in files}
    results, failed = [], []
    for to in to_list:
        decision = reliability.send_decision(store.notification_row(conn, report_id, to), reliability.now_utc())
        if decision == "SKIP":                                              # déjà notifié pour CETTE révision : jamais un second e-mail
            results.append({"recipient": to, "status": "SKIPPED_ALREADY_SENT"})
            continue
        if decision == "BUSY":                                              # un autre processus est en train d'envoyer : on ne double pas
            results.append({"recipient": to, "status": "SKIPPED_IN_PROGRESS"})
            continue
        mid = reliability.message_id(report_id, to)
        store.begin_notification(conn, report_id, to, kind, mid)            # « SENDING » AVANT l'envoi : un arrêt entre l'envoi SMTP et son enregistrement n'est pas perdu
        try:
            msg = build_message(report, kind, summary, to, attachments)
            msg["Message-ID"] = mid                                         # identifiant stable : un renvoi après issue inconnue porte le même
            if decision == "RESEND_UNCERTAIN":
                msg["X-ReLoop-Possible-Duplicate"] = "true"                 # l'envoi précédent a pu aboutir : le lecteur est prévenu, jamais caché
                msg.replace_header("Subject", f"[doublon possible] {msg['Subject']}")
            send(msg)
            store.record_notification(conn, report_id, to, kind, "SENT")
            results.append({"recipient": to, "status": "SENT" if decision != "RESEND_UNCERTAIN" else "SENT_POSSIBLE_DUPLICATE"})
        except Exception as e:  # noqa: BLE001 : tout échec est enregistré avec sa cause
            status = "NOT_CONFIGURED" if str(e).startswith("NOT_CONFIGURED") else "FAILED"
            store.record_notification(conn, report_id, to, kind, status, f"{type(e).__name__}: {e}"[:300])
            results.append({"recipient": to, "status": status})
            failed.append(to)
    if failed:
        raise RuntimeError(f"notification non envoyée à {len(failed)} destinataire(s) ; le rapport est publié, l'envoi sera retenté")
    return results
