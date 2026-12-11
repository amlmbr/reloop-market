"""Pipeline de données de bout en bout : outbox -> Kafka -> Spark -> Delta (raw, staging, curated, consumption) -> PostgreSQL analytics."""
import time
from datetime import datetime, timedelta, timezone

import pytest

from conftest import (analytics, curated_for, delta, docker, generate, make_product, place_order, pg_superuser, quarantine_for, services, storage_options, table,
                      wait_until)

SCHEMAS = ("orders", "inventory", "payments")


def _outbox_pending() -> dict:
    out = {}
    with pg_superuser() as c:
        for s in SCHEMAS:
            out[s] = c.execute(f"SELECT count(*) FROM {s}.outbox_events WHERE published_at IS NULL").fetchone()[0]
    return out


def test_topics_exist_with_three_partitions(kafka_admin):
    md = kafka_admin.list_topics(timeout=10)
    for t in ("reloop.orders.events", "reloop.inventory.events", "reloop.payments.events"):
        assert t in md.topics and len(md.topics[t].partitions) == 3, t


def test_the_four_zones_hold_delta_tables():
    for bucket, name in (("raw", "events"), ("staging", "events_valid"), ("staging", "quarantine"), ("curated", "events")):
        assert delta(bucket, name).version() >= 0
    assert delta("consumption", "sales_by_minute").version() >= 0


def test_outbox_is_drained_and_every_event_reaches_curated_exactly_once():
    wait_until(lambda: sum(_outbox_pending().values()) == 0, 90, what="outbox entièrement publiée")
    with pg_superuser() as c:
        ids = {str(r[0]) for s in SCHEMAS for r in c.execute(f"SELECT event_id FROM {s}.outbox_events").fetchall()}
    assert len(ids) > 500  # jeu de démonstration (566 événements) + événements réels éventuels
    wait_until(lambda: ids <= {r["event_id"] for r in table("curated", "events")}, 120, what="tous les événements de l'outbox dans curated")
    curated = [r["event_id"] for r in table("curated", "events")]
    assert len(curated) == len(set(curated)), "doublon dans curated : la déduplication par event_id a échoué"


def test_raw_zone_keeps_everything_untouched_and_curated_is_a_subset_of_staging():
    raw = table("raw", "events")
    assert all(r["value"] and r["topic"].startswith("reloop.") for r in raw)
    staged = {r["event_id"] for r in table("staging", "events_valid")}
    assert {r["event_id"] for r in table("curated", "events")} <= staged


def test_chaos_run_matches_the_expected_counts_exactly():
    """Doublons, événements tardifs et invalides : le résultat observé doit être EXACTEMENT celui annoncé par le générateur."""
    s = generate("--scenario", "chaos", "--orders", "24")
    exp, run = s["expected"], s["run_id"]
    wait_until(lambda: len(curated_for(run)) >= exp["valid_unique"] and len(quarantine_for(run)) >= exp["invalid"], 120,
               what=f"curated={exp['valid_unique']} et quarantaine={exp['invalid']}")
    time.sleep(12)  # laisse passer d'éventuels lots supplémentaires : un doublon tardif ne doit RIEN ajouter
    cur, quar = curated_for(run), quarantine_for(run)
    assert len(cur) == exp["valid_unique"] == len({r["event_id"] for r in cur}), "exactement un exemplaire de chaque événement valide"
    assert len(quar) == exp["invalid"] > 0
    assert sum(1 for r in cur if r["is_late"]) == exp["late"] > 0
    assert exp["duplicates_sent"] > 0
    reasons = {x for r in quar for x in r["reasons"]}
    assert {"JSON_INVALIDE", "EVENT_ID_INVALIDE", "EVENT_TYPE_INCONNU", "OCCURRED_AT_INVALIDE", "OCCURRED_AT_DANS_LE_FUTUR", "SCHEMA_VERSION_INVALIDE",
            "PAYLOAD_INVALIDE", "PAYLOAD_ORDER_ID_INVALIDE", "PAYLOAD_TOTAL_CENTS_INVALIDE"} <= reasons
    by_type = {}
    for r in cur:
        by_type[r["event_type"]] = by_type.get(r["event_type"], 0) + 1
    for etype in ("order.created", "payment.succeeded", "payment.declined", "stock.movement"):
        assert by_type.get(etype, 0) == exp.get(f"type:{etype}", 0), etype
    assert all(r["synthetic"] for r in cur)


def test_duplicates_are_counted_by_the_pipeline_status():
    before = analytics("SELECT events_duplicate FROM pipeline_status WHERE pipeline = 'process'")[0][0]
    s = generate("--scenario", "chaos", "--orders", "16")
    wait_until(lambda: len(curated_for(s["run_id"])) >= s["expected"]["valid_unique"], 120, what="événements dans curated")
    after = wait_until(lambda: (lambda v: v if v - before >= s["expected"]["duplicates_sent"] else None)(
        analytics("SELECT events_duplicate FROM pipeline_status WHERE pipeline = 'process'")[0][0]), 60, what="compteur de doublons")
    assert after - before >= s["expected"]["duplicates_sent"]


def test_order_peak_raises_a_spike_alert_and_the_minute_window_counts_every_order():
    s = generate("--scenario", "peak", "--orders", "40")
    stamp = s["expected"]["minute"][:16]
    key = f"ORDER_SPIKE:{stamp}"
    wait_until(lambda: analytics("SELECT active FROM alerts WHERE alert_key = %s", (key,)), 120, what=f"alerte {key}")
    assert analytics("SELECT active FROM alerts WHERE alert_key = %s", (key,))[0][0] is True
    n = analytics("SELECT orders FROM sales_by_minute WHERE window_start = %s::timestamptz", (s["expected"]["minute"],))[0][0]
    assert n >= 40


def _wait_for_a_fresh_minute():
    """La règle compare refus et acceptations d'UNE minute : on démarre au début d'une minute neuve pour ne pas la partager avec les paiements acceptés d'un autre test."""
    time.sleep(61 - time.time() % 60)


def test_payment_decline_burst_raises_a_failure_alert():
    _wait_for_a_fresh_minute()
    s = generate("--scenario", "declines", "--orders", "8")
    key = f"PAYMENT_FAILURE:{s['expected']['minute'][:16]}"
    row = wait_until(lambda: analytics("SELECT severity, alert_type FROM alerts WHERE alert_key = %s", (key,)), 120, what=f"alerte {key}")
    assert row[0] == ("CRITICAL", "PAYMENT_FAILURE")


def test_low_stock_alert_is_raised_then_cleared_by_a_receipt():
    s = generate("--scenario", "lowstock")
    p = s["expected"]["low_stock_product"]
    key = f"LOW_STOCK:{p}:1"
    wait_until(lambda: analytics("SELECT active FROM alerts WHERE alert_key = %s AND active", (key,)), 120, what="alerte de stock bas")
    wait_until(lambda: analytics("SELECT on_hand, reserved, available FROM stock_levels WHERE product_id = %s AND warehouse_id = 1", (p,)) == [(10, 8, 2)], 120, what="niveau de stock écrit par le pipeline")
    generate("--scenario", "restock", "--product", str(p))
    wait_until(lambda: analytics("SELECT available FROM stock_levels WHERE product_id = %s AND warehouse_id = 1", (p,))[0][0] == 22, 120, what="stock rétabli")
    assert analytics("SELECT active FROM alerts WHERE alert_key = %s", (key,))[0][0] is False


def test_low_stock_alert_cycle_meets_its_latency_budget():
    """Régression du 2026-11-07 : les tables Delta n'étaient jamais compactées (~1 600 fichiers de 8 Ko dans `curated`), chaque lot relisait tout et durait 20 à 45 s ;
    l'alerte mettait 60 s à s'ouvrir et 43 s à se résoudre. Budget : 45 s pour chaque transition (mesuré après correction : ~20 s)."""
    s = generate("--scenario", "lowstock")
    p = s["expected"]["low_stock_product"]
    key = f"LOW_STOCK:{p}:1"
    t0 = time.time()
    wait_until(lambda: analytics("SELECT active FROM alerts WHERE alert_key = %s AND active", (key,)), 45, interval=1.0, what="alerte ouverte dans le budget")
    opened = time.time() - t0
    t1 = time.time()
    generate("--scenario", "restock", "--product", str(p))
    wait_until(lambda: analytics("SELECT NOT active FROM alerts WHERE alert_key = %s", (key,)) == [(True,)], 45, interval=1.0, what="alerte résolue dans le budget")
    print(f"délais mesurés : ouverture {opened:.1f} s, résolution {time.time() - t1:.1f} s")


def test_delta_tables_are_kept_compact():
    """Chaque micro-batch écrit un petit fichier : sans compaction, les tables atteignent des milliers de fichiers et le coût de chaque lecture complète explose."""
    for bucket, name in (("raw", "events"), ("staging", "events_valid"), ("curated", "events"), ("consumption", "stock_levels"), ("consumption", "alerts"),
                         ("consumption", "sales_by_minute"), ("consumption", "payments_by_minute")):
        n = len(delta(bucket, name).file_uris())
        assert n <= 100, f"{bucket}/{name} : {n} fichiers actifs (la compaction du pipeline ne tourne plus ?)"


def test_stock_rebuilt_from_event_deltas_equals_the_inventory_tables():
    """Preuve d'exactitude : le stock reconstitué UNIQUEMENT à partir des événements égale le stock réel du service inventory (références du jeu de démonstration)."""
    with pg_superuser() as c:
        real = {(r[0], r[1]): (r[2], r[3]) for r in c.execute(
            "SELECT product_id, warehouse_id, quantity_on_hand, quantity_reserved FROM inventory.stock WHERE product_id BETWEEN 1001 AND 1030").fetchall()}
    assert len(real) >= 30
    rebuilt = {(r[0], r[1]): (r[2], r[3]) for r in analytics("SELECT product_id, warehouse_id, on_hand, reserved FROM stock_levels WHERE product_id BETWEEN 1001 AND 1030")}
    assert rebuilt == real


def test_real_order_flows_through_the_whole_chain_once(tokens):
    pid = make_product(tokens, "DATA Pompe chaîne complète", 5000, 20)
    t0 = datetime.now(timezone.utc) - timedelta(minutes=5)
    order = place_order(tokens, pid, 2)
    assert order["status"] == "PAID"
    oid = order["id"]
    # Le lac garde l'historique : après une remise à zéro de la base, un numéro de commande peut être réutilisé et d'anciens événements portent le même order_id.
    # On ne retient donc que les événements postérieurs à cette commande.
    fresh = lambda event_type: [r for r in table("curated", "events") if r["order_id"] == oid and r["event_type"] == event_type and r["occurred_at"] >= t0]  # noqa: E731
    got = wait_until(lambda: fresh("order.created"), 120, what="order.created dans curated")
    assert len(got) == 1 and got[0]["total_cents"] == 10000 and got[0]["synthetic"] is False
    paid = wait_until(lambda: fresh("payment.succeeded"), 60, what="payment.succeeded")
    assert len(paid) == 1
    moves = wait_until(lambda: [r for r in table("curated", "events") if r["event_type"] == "stock.movement" and r["product_id"] == pid], 60, what="mouvements de stock")
    assert any(r["movement_type"] == "RECEIPT" and r["quantity_delta"] == 20 for r in moves)
    assert any(r["reserved_delta"] == 2 for r in moves)  # réservation de la commande


def test_hard_kill_of_spark_loses_nothing_and_duplicates_nothing():
    """Reprise sur checkpoint : arrêt BRUTAL du pipeline, des événements arrivent pendant l'arrêt, redémarrage -> état exact."""
    name = "reloop-market-spark-streaming-1"
    docker("kill", name, check=False)
    s = generate("--scenario", "chaos", "--orders", "20")
    exp, run = s["expected"], s["run_id"]
    time.sleep(3)
    docker("start", name, check=False)  # no-op si la politique de redémarrage l'a déjà relancé
    wait_until(lambda: len(curated_for(run)) >= exp["valid_unique"] and len(quarantine_for(run)) >= exp["invalid"], 240,
               what="reprise du pipeline après arrêt brutal")
    time.sleep(10)
    cur = curated_for(run)
    assert len(cur) == exp["valid_unique"] == len({r["event_id"] for r in cur}), "perte ou doublon après reprise"
    assert len(quarantine_for(run)) == exp["invalid"]
    versions = delta("raw", "events").history(5)
    assert versions, "journal de transactions Delta consultable"


def test_kafka_outage_does_not_lose_events_the_relay_catches_up(tokens):
    """Kafka arrêté : les commandes continuent (l'outbox garde les événements) ; au retour de Kafka, tout est publié une seule fois."""
    pid = make_product(tokens, "DATA Pompe panne Kafka", 3000, 20)
    docker("stop", "-t", "5", "reloop-market-kafka-1")
    try:
        order = place_order(tokens, pid, 1)  # le service ne dépend pas de Kafka
        assert order["status"] == "PAID"
        time.sleep(6)
        with pg_superuser() as c:
            pending = c.execute("SELECT count(*), max(publish_attempts) FROM orders.outbox_events WHERE published_at IS NULL AND payload->>'order_id' = %s",
                                (str(order["id"]),)).fetchone()
            event_id = str(c.execute("SELECT event_id FROM orders.outbox_events WHERE event_type = 'order.created' AND payload->>'order_id' = %s ORDER BY created_at DESC LIMIT 1",
                                     (str(order["id"]),)).fetchone()[0])
        assert pending[0] == 1, "l'événement attend dans l'outbox pendant la panne"
    finally:
        docker("start", "reloop-market-kafka-1")
    wait_until(lambda: _outbox_pending()["orders"] == 0, 180, what="outbox publiée après le retour de Kafka")
    # On suit l'identifiant de l'ÉVÉNEMENT (unique), pas le numéro de commande : le lac est conservé quand la base PostgreSQL est recréée, et les numéros de commande sont alors réutilisés
    # (constaté : la commande 225 apparaît dans curated à trois dates différentes, avec trois événements distincts).
    got = wait_until(lambda: [r for r in table("curated", "events") if str(r["event_id"]) == event_id], 180, what="événement dans curated")
    assert len(got) == 1                       # publié une seule fois malgré la panne et la reprise du relais


def test_zone_counts_are_consistent_across_raw_staging_and_curated():
    """Aucune perte entre zones : raw = valides + quarantaine ; curated = événements valides UNIQUES (les doublons n'y entrent qu'une fois)."""
    def consistent():
        raw, valid, quar, cur = len(table("raw", "events")), table("staging", "events_valid"), len(table("staging", "quarantine")), len(table("curated", "events"))
        return (raw, len(valid) + quar, len({r["event_id"] for r in valid}), cur) if raw == len(valid) + quar and len({r["event_id"] for r in valid}) == cur else None
    got = wait_until(consistent, 120, 5, "comptes cohérents entre raw, staging et curated")
    assert got[0] == got[1] and got[2] == got[3]


def test_time_travel_reads_an_earlier_version_of_curated():
    from deltalake import DeltaTable   # `storage_options` est importé en tête de fichier : un `from conftest import` tardif peut résoudre un AUTRE conftest du même nom
    now = delta("curated", "events")
    assert now.version() >= 2
    old = DeltaTable("s3://curated/events", storage_options=storage_options(), version=1)
    assert old.to_pyarrow_table().num_rows < now.to_pyarrow_table().num_rows
    ops = [h.get("operation") for h in now.history(5)]
    assert ops and all(isinstance(o, str) for o in ops)


def test_batch_reconciliation_explains_every_streaming_difference():
    """Le batch recalcule les commandes par minute depuis curated : tout écart avec le streaming doit s'expliquer par des événements tardifs."""
    import json
    run = docker("compose", "--profile", "core", "--profile", "data", "--profile", "batch", "run", "--rm", "spark-batch", check=False)
    line = next((ln for ln in run.stdout.splitlines() if ln.startswith("RAPPORT ")), None)
    assert line, run.stdout[-500:] + run.stderr[-500:]
    rep = json.loads(line[len("RAPPORT "):])
    assert rep["unexplained_by_lateness"] == 0 and rep["orders_batch"] >= rep["orders_streaming"] > 0 and rep["days_written"] >= 1
    assert rep["stock_missing"] == 0 and rep["stock_different"] == 0 and rep["stock_extra"] == 0 and rep["stock_keys_batch"] > 1000, rep["stock_examples"]   # vue provisoire du stock = recalcul complet
