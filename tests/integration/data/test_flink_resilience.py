"""Panne du JobManager de Flink (ADR-034), sur la vraie pile, alors que Flink est PROPRIÉTAIRE de la règle de stock bas.

Le JobManager est tué (SIGKILL) puis redémarré par l'exploitant (`docker compose up -d`) : le job repart des offsets de l'instantané batch (aucune haute disponibilité, état non conservé) et REJOUE l'historique de Kafka. Ce rejeu ne doit :
  * ni changer le résultat (mêmes alertes actives, mêmes sévérités) ;
  * ni rouvrir d'incident résolu, ni créer de doublon d'incident, ni renvoyer d'e-mail (les transitions anciennes rejouées sont ignorées par la base) ;
et un événement NOUVEAU doit être traité normalement après la reprise.
"""
import time

from conftest import analytics, docker, generate, wait_until
from test_flink_alerts import PROFILES, flink_output, flink_ready, job_state, owner  # noqa: F401  (flink_ready : fixture qui garantit le job démarré)

JOB_MANAGER = "reloop-market-flink-jobmanager-1"


def counts() -> dict[str, int]:
    """Compteurs de la règle que Flink possède (stock bas) : une règle Spark sans rapport (ex. panier abandonné, qui s'ouvre 30 min après les paniers d'un essai précédent) peut légitimement ouvrir un incident pendant le rejeu et ne doit pas fausser la comparaison. Un doublon de Flink reste détecté."""
    return {"incidents": analytics("SELECT count(*) FROM alert_incidents WHERE alert_type = 'LOW_STOCK'")[0][0],
            "open_incidents": analytics("SELECT count(*) FROM alert_incidents WHERE alert_type = 'LOW_STOCK' AND resolved_at IS NULL")[0][0],
            "events": analytics("SELECT count(*) FROM alert_events e JOIN alert_incidents i ON i.id = e.incident_id WHERE i.alert_type = 'LOW_STOCK'")[0][0],
            "outbox": analytics("SELECT count(*) FROM notification_outbox o JOIN alert_incidents i ON i.id = o.incident_id WHERE i.alert_type = 'LOW_STOCK'")[0][0]}


def test_the_job_manager_loss_replays_from_the_snapshot_without_duplicating_incidents_or_emails():
    assert owner() == "FLINK", "ce scénario n'a de sens que si Flink est propriétaire (ses écritures ont des effets visibles)"
    wait_until(lambda: analytics("SELECT count(*) FROM notification_outbox WHERE status IN ('PENDING','SENDING')")[0][0] == 0, 90, interval=3, what="file de notifications vide avant l'essai")
    before_output, before = flink_output(), counts()
    assert len(before_output) > 1000
    killed = docker("kill", JOB_MANAGER, check=False)
    assert killed.returncode == 0, killed.stderr
    wait_until(lambda: job_state() != "RUNNING", 60, interval=1, what="la panne du JobManager est constatée")
    time.sleep(10)
    # Docker ne relance pas un conteneur TUÉ À LA MAIN (politique unless-stopped) : c'est l'exploitant ou l'orchestrateur qui redémarre le JobManager (documenté dans le runbook).
    docker(*PROFILES, "up", "-d", "flink-jobmanager")
    wait_until(lambda: job_state() == "RUNNING", 360, interval=5, what="job relancé par le JobManager redémarré")
    start_log = docker("logs", JOB_MANAGER, check=False)
    starts = [ln for ln in (start_log.stdout + start_log.stderr).splitlines() if ln.startswith(("REPRISE", "DEMARRAGE"))]
    assert starts and starts[-1].startswith("REPRISE"), f"le job doit reprendre depuis un point de contrôle, pas rejouer l'historique : {starts[-2:]}"
    wait_until(lambda: flink_output() == before_output, 360, interval=5, what="même résultat après le rejeu depuis l'instantané")
    time.sleep(60)                                                                           # laisse finir le rejeu et d'éventuelles écritures tardives
    after = counts()
    assert flink_output() == before_output, "aucune alerte perdue ni inventée"
    assert after == before, f"le rejeu ne doit rien créer : avant {before}, après {after}"

    s = generate("--scenario", "lowstock")                                                   # un événement NOUVEAU est traité normalement après la reprise
    key = f"LOW_STOCK:{s['expected']['low_stock_product']}:1"
    wait_until(lambda: analytics("SELECT active FROM alerts WHERE alert_key = %s AND active", (key,)), 120, interval=1, what="alerte nouvelle écrite par Flink après la reprise")
    assert analytics("SELECT engine FROM alert_incidents WHERE alert_key = %s", (key,)) == [("FLINK",)]
    generate("--scenario", "restock", "--product", str(s["expected"]["low_stock_product"]))
    wait_until(lambda: analytics("SELECT active FROM alerts WHERE alert_key = %s", (key,)) == [(False,)], 120, interval=1, what="résolution écrite par Flink")
