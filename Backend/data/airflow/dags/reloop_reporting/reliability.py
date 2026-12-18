"""Décisions de fiabilité des rapports (fonctions PURES, testées sans Airflow ni base) : reprise d'une demande, envoi d'un e-mail dont l'issue est inconnue, cibles de publication à réparer, issue d'un DagRun.

Rappel : PostgreSQL + S3 + SMTP ne sont pas une transaction distribuée. On vise « au moins une fois, sans doublon visible » : des états explicites, des identifiants stables et des relances qui terminent
ce qui manque.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

LEASE = timedelta(minutes=3)
TARGETS = ("DELTA_WEEKLY", "DELTA_DAILY")


# ---- demandes de relance --------------------------------------------------------------------------------------------------------------------
def request_action(lease_until: datetime | None, dag_run_state: str | None, now: datetime) -> str:
    """Que faire d'une demande RUNNING ? `dag_run_state` : état du DagRun déterministe `request__<id>` (None s'il n'existe pas).
    WAIT      bail valide : quelqu'un s'en occupe ;
    REQUEUE   aucun DagRun n'a été créé (arrêt avant le déclenchement) : la demande redevient PENDING, même run_id à la reprise ;
    ATTACH    un DagRun existe (arrêt après le déclenchement) et tourne : on le rattache, jamais un second ;
    FINISH_OK / FINISH_FAILED   le DagRun est terminé mais la demande n'a pas été clôturée."""
    if lease_until is not None and lease_until > now:
        return "WAIT"
    if dag_run_state is None:
        return "REQUEUE"
    if dag_run_state in ("queued", "running"):
        return "ATTACH"
    return "FINISH_OK" if dag_run_state == "success" else "FINISH_FAILED"


# ---- e-mails --------------------------------------------------------------------------------------------------------------------------------
def message_id(report_id: int, recipient: str) -> str:
    """Identifiant STABLE pour (rapport/révision, destinataire) : un renvoi après issue inconnue porte le même identifiant (le client de messagerie peut regrouper ou écarter le doublon)."""
    digest = hashlib.sha256(f"{report_id}:{recipient.strip().lower()}".encode("utf-8")).hexdigest()[:20]
    return f"<report-{report_id}-{digest}@reloop.invalid>"


def send_decision(existing: dict | None, now: datetime) -> str:
    """NEW premier envoi ; SKIP déjà envoyé ; BUSY un autre processus envoie (bail valide) ; RETRY nouvel essai après échec ; RESEND_UNCERTAIN issue inconnue (arrêt entre l'envoi SMTP et son
    enregistrement) : on renvoie avec le même identifiant et un en-tête de doublon possible, et le message le dit."""
    if existing is None:
        return "NEW"
    status = existing["status"]
    if status == "SENT":
        return "SKIP"
    if status == "SENDING":
        lease = existing.get("lease_until")
        return "BUSY" if lease is not None and lease > now else "RESEND_UNCERTAIN"
    if status == "UNCERTAIN":
        return "RESEND_UNCERTAIN"
    return "RETRY"


# ---- publication Delta ----------------------------------------------------------------------------------------------------------------------
def targets_to_publish(rows: dict[str, str]) -> list[str]:
    """Cibles à (re)publier : toute cible absente ou non DONE. Une relance `UNCHANGED` répare donc une cible oubliée après un arrêt."""
    return [t for t in TARGETS if rows.get(t) != "DONE"]


# ---- issue d'un DagRun ----------------------------------------------------------------------------------------------------------------------
def invalidating_failures(task_states: dict[str, str], ignore: tuple[str, ...] = ("close_request", "verdict")) -> list[str]:
    """Tâches dont l'échec invalide le rapport. `close_request` (clôture de la demande, `all_done`) et `verdict` sont ignorées : la clôture doit s'exécuter même après un échec, et c'est
    `verdict` qui propage l'échec au DagRun (sinon la seule feuille « réussie » masquerait l'échec d'une tâche en amont)."""
    return sorted(t for t, s in task_states.items() if t not in ignore and s in ("failed", "upstream_failed"))


MISSING_TABLE_MARKERS = ("DELTA_PATH_DOES_NOT_EXIST", "is not a Delta table", "Path does not exist", "NoSuchKey", "does not exist")


def is_missing_table(error: BaseException) -> bool:
    """Vrai SEULEMENT si la table n'existe pas encore (aucune quarantaine n'a jamais été écrite). Toute autre erreur de lecture (droits, réseau, fichier corrompu)
    n'est PAS « zéro rejet » : le calcul doit échouer plutôt que publier un rapport qui affirme qu'il n'y a eu aucune quarantaine."""
    text = f"{type(error).__name__}: {error}"
    return any(marker in text for marker in MISSING_TABLE_MARKERS)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
