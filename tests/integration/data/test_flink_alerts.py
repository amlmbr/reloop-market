"""Job Flink des alertes de stock bas (ADR-034), sur la vraie pile : Kafka, Spark (couches batch et rapide), Flink, PostgreSQL.

Ce que ces tests établissent, et ce qu'ils ne prétendent pas établir :
  * le résultat de Flink est identique à un RECALCUL INDÉPENDANT (Python) depuis les offsets de l'instantané batch et Kafka : la règle et le contrat de consolidation sont corrects ;
  * Flink et Spark s'accordent sur la même règle (écart toléré : au plus 0,1 % des clés, listées) ;
  * un seul moteur est propriétaire d'une règle (la base route l'écriture) : en shadow, Flink n'ouvre ni incident ni e-mail ; après bascule, les incidents suivent le nouveau propriétaire ;
  * le job survit à la perte de son TaskManager sans changer le résultat ; ses mesures sont exposées à Prometheus.
Prérequis : profils core, data, batch et flink ; le fixture publie l'instantané s'il manque et démarre le job s'il est arrêté.
"""
import contextlib
import json
import os
import subprocess
import time
import uuid

import httpx
import pytest
from confluent_kafka import Consumer, TopicPartition

from conftest import KAFKA, analytics, docker, generate, pg_connect, pg_superuser, wait_until

TOPIC = "reloop.inventory.events"
THRESHOLD = 5
FLINK = f"http://127.0.0.1:{os.environ.get('FLINK_UI_PORT', '18082')}"
PROFILES = ["compose", "--profile", "core", "--profile", "data", "--profile", "batch", "--profile", "flink"]
TASK_MANAGER = "reloop-market-flink-taskmanager-1"


def owner() -> str:
    return analytics("SELECT owner_engine FROM alert_rule_engines WHERE alert_type = 'LOW_STOCK'")[0][0]


def set_owner(engine: str, reason: str | None = None) -> None:
    with pg_superuser() as c:
        c.execute("SET search_path = analytics")
        c.execute("SELECT set_alert_rule_engine('LOW_STOCK', %s, 'recette', %s)", (engine, reason or f"essai de bascule vers {engine}"))
        c.commit()


@contextlib.contextmanager
def owned_by(engine: str):
    """Impose le moteur propriétaire le temps d'un test puis RÉTABLIT celui d'origine : les tests ne dépendent pas du propriétaire de production."""
    previous = owner()
    set_owner(engine)
    try:
        yield
    finally:
        set_owner(previous, f"rétablissement du propriétaire d'origine ({previous}) après essai")


def job_state() -> str:
    try:
        jobs = httpx.get(f"{FLINK}/jobs/overview", timeout=5).json()["jobs"]
    except Exception:  # noqa: BLE001 : le JobManager peut être en cours de redémarrage
        return "UNREACHABLE"
    return jobs[0]["state"] if jobs else "NOJOB"


def flink_output() -> dict[str, str]:
    """Alertes de stock bas actives selon Flink : sa trace dans `alerts_shadow` (V10 : tracée même quand Flink est propriétaire) ; propriétaire, elle doit être égale à `alerts`."""
    if owner() == "FLINK":
        official = {k: s for k, s in analytics("SELECT alert_key, severity FROM alerts WHERE alert_type = 'LOW_STOCK' AND active")}
        traced = {k: s for k, s in analytics("SELECT alert_key, severity FROM alerts_shadow WHERE engine = 'FLINK' AND alert_type = 'LOW_STOCK' AND active")}
        assert {k: v for k, v in traced.items() if k in official} == official, "la trace de Flink propriétaire doit contenir toutes ses alertes officielles"
        return official
    return {k: s for k, s in analytics("SELECT alert_key, severity FROM alerts_shadow WHERE engine = 'FLINK' AND alert_type = 'LOW_STOCK' AND active")}


@pytest.fixture(scope="module", autouse=True)
def flink_ready():
    if not analytics("SELECT count(*) FROM stock_snapshot_meta")[0][0]:
        run = subprocess.run(["docker", *PROFILES, "run", "--rm", "spark-snapshot"], capture_output=True, text=True, timeout=600)
        assert run.returncode == 0 and "RAPPORT" in run.stdout, (run.stdout[-400:], run.stderr[-400:])
    docker(*PROFILES, "up", "-d", "flink-jobmanager", "flink-taskmanager")
    wait_until(lambda: job_state() == "RUNNING", 240, interval=5, what="job Flink en cours d'exécution")
    wait_until(lambda: len(flink_output()) > 100, 240, interval=5, what="rejeu initial terminé (résultat de Flink rempli)")
    yield


def kafka_window(cut: dict[int, int]) -> list[tuple[str, int, int, str, int, int]]:
    """Tous les mouvements de stock de Kafka depuis les offsets de coupure jusqu'à la fin actuelle : (clé, partition, offset, event_id, quantity_delta, reserved_delta)."""
    consumer = Consumer({"bootstrap.servers": KAFKA, "group.id": "test-" + uuid.uuid4().hex, "enable.auto.commit": False})
    try:
        highs = {p: consumer.get_watermark_offsets(TopicPartition(TOPIC, p), timeout=15)[1] for p in cut}
        consumer.assign([TopicPartition(TOPIC, p, off) for p, off in cut.items()])
        out, done = [], {p for p, off in cut.items() if off >= highs[p]}
        deadline = time.time() + 120
        while len(done) < len(cut) and time.time() < deadline:
            m = consumer.poll(1.0)
            if m is None or m.error():
                continue
            p, off = m.partition(), m.offset()
            if off + 1 >= highs[p]:
                done.add(p)
            try:
                e = json.loads(m.value())
            except ValueError:
                continue
            pl = e.get("payload") or {}
            if e.get("event_type") == "stock.movement" and all(isinstance(pl.get(k), int) for k in ("product_id", "warehouse_id", "quantity_delta")):
                out.append((f"{pl['product_id']}:{pl['warehouse_id']}", p, off, e["event_id"], pl["quantity_delta"], pl.get("reserved_delta", 0) if isinstance(pl.get("reserved_delta", 0), int) else 0))
        return out
    finally:
        consumer.close()


def independent_expectation() -> dict[str, str]:
    """Recalcul INDÉPENDANT du résultat attendu : niveau de départ de l'instantané + mouvements Kafka depuis la coupure (dédoublonnés par clé), puis la règle."""
    cut = {p: o for p, o in analytics("SELECT partition_id, next_offset FROM stock_snapshot_cut")}
    levels = {f"{p}:{w}": [oh, rs] for p, w, oh, rs in analytics("SELECT product_id, warehouse_id, on_hand, reserved FROM stock_snapshot")}
    seen: dict[str, set] = {}
    for key, _p, _o, event_id, qty, res in kafka_window(cut):
        ids = seen.setdefault(key, set())
        if event_id in ids:
            continue
        ids.add(event_id)
        lv = levels.setdefault(key, [0, 0])
        lv[0] += qty
        lv[1] += res
    return {f"LOW_STOCK:{k}": ("CRITICAL" if oh - rs <= 0 else "WARNING") for k, (oh, rs) in levels.items() if oh - rs <= THRESHOLD}


def test_flink_equals_an_independent_recomputation_from_the_snapshot_and_kafka():
    expected = independent_expectation()
    assert len(expected) > 1000, "le jeu de démonstration doit contenir des milliers de références en alerte"
    wait_until(lambda: flink_output() == expected, 90, interval=5, what="résultat de Flink égal au recalcul indépendant")
    actual = flink_output()
    assert set(actual) == set(expected) and actual == expected
    print(f"\n{len(actual)} alertes actives : Flink = recalcul indépendant (clés et sévérités)")


def test_flink_and_spark_apply_the_same_rule_to_the_same_stock():
    """Spark (couche rapide actuelle) et Flink (nouvelle couche rapide) doivent s'accorder sur le niveau de chaque référence : écart toléré 0,1 % des clés, toujours listé."""
    truth = {f"LOW_STOCK:{p}:{w}": ("CRITICAL" if a <= 0 else "WARNING") for p, w, a in analytics("SELECT product_id, warehouse_id, available FROM stock_levels WHERE available <= %s", (THRESHOLD,))}
    flink = flink_output()
    missing, extra = sorted(set(truth) - set(flink)), sorted(set(flink) - set(truth))
    other_severity = [k for k in set(truth) & set(flink) if truth[k] != flink[k]]
    gap = len(missing) + len(extra) + len(other_severity)
    print(f"\naccord Spark/Flink : {len(truth)} clés Spark en alerte, {len(flink)} chez Flink ; écarts : {gap} "
          f"(manquantes chez Flink {missing[:3]}, en trop {extra[:3]}, sévérité {other_severity[:3]})")
    assert gap <= max(1, len(truth) // 1000), (missing[:5], extra[:5], other_severity[:5])


def test_a_new_alert_in_shadow_mode_never_touches_the_incident_center_when_spark_owns_the_rule():
    with owned_by("SPARK"):
        s = generate("--scenario", "lowstock")
        key = f"LOW_STOCK:{s['expected']['low_stock_product']}:1"
        t0 = time.time()
        wait_until(lambda: analytics("SELECT active FROM alerts_shadow WHERE engine = 'FLINK' AND alert_key = %s AND active", (key,)), 60, interval=0.5, what="alerte vue par Flink (shadow)")
        flink_delay = time.time() - t0
        wait_until(lambda: analytics("SELECT active FROM alerts WHERE alert_key = %s AND active", (key,)), 90, interval=1, what="alerte vue par Spark (propriétaire)")
        spark_delay = time.time() - t0
        print(f"\ndélai d'ouverture mesuré depuis l'envoi des événements : Flink {flink_delay:.1f} s, Spark {spark_delay:.1f} s")
        assert flink_delay < 30
        incidents = analytics("SELECT engine FROM alert_incidents WHERE alert_key = %s", (key,))
        assert incidents == [("SPARK",)], "un seul incident, ouvert par le propriétaire de la règle ; le mode shadow n'ouvre rien"
        assert analytics("SELECT active FROM alerts_shadow WHERE alert_key = %s AND engine = 'SPARK'", (key,)) == [(True,)], "le propriétaire trace aussi son résultat (V10) : sans incident supplémentaire"
        generate("--scenario", "restock", "--product", str(s["expected"]["low_stock_product"]))
        wait_until(lambda: analytics("SELECT active FROM alerts_shadow WHERE engine = 'FLINK' AND alert_key = %s", (key,)) == [(False,)], 60, interval=0.5, what="résolution vue par Flink")
        wait_until(lambda: analytics("SELECT active FROM alerts WHERE alert_key = %s", (key,)) == [(False,)], 90, interval=1, what="résolution vue par Spark")


def test_switching_the_owner_moves_the_writes_and_the_incident_follows_the_new_owner():
    start = owner()
    target = "SPARK" if start == "FLINK" else "FLINK"
    other = start
    try:
        set_owner(target)
        s = generate("--scenario", "lowstock")
        p = s["expected"]["low_stock_product"]
        key = f"LOW_STOCK:{p}:1"
        wait_until(lambda: analytics("SELECT active FROM alerts WHERE alert_key = %s AND active", (key,)), 90, interval=0.5, what=f"alerte écrite par {target} devenu propriétaire")
        assert analytics("SELECT engine FROM alert_incidents WHERE alert_key = %s", (key,)) == [(target,)]
        wait_until(lambda: analytics("SELECT active FROM alerts_shadow WHERE engine = %s AND alert_key = %s AND active", (other, key)), 90, interval=1, what=f"{other} rétrogradé en shadow")
        generate("--scenario", "restock", "--product", str(p))
        wait_until(lambda: analytics("SELECT active FROM alerts WHERE alert_key = %s", (key,)) == [(False,)], 90, interval=0.5, what=f"résolution écrite par {target}")
        changes = analytics("SELECT from_engine, to_engine, changed_by FROM alert_rule_engine_changes WHERE alert_type = 'LOW_STOCK' ORDER BY id DESC LIMIT 1")
        assert changes == [(start, target, "recette")]
    finally:
        set_owner(start, f"rétablissement du propriétaire d'origine ({start}) après essai")
    assert owner() == start


def test_an_engine_that_does_not_own_the_rule_writes_in_shadow_and_cannot_change_ownership():
    key = "LOW_STOCK:TST-SHADOW:" + uuid.uuid4().hex[:8]
    non_owner = "FLINK" if owner() == "SPARK" else "SPARK"
    with pg_connect("analytics_writer") as c:
        route = c.execute("SELECT write_alert(%s, %s, 'LOW_STOCK', 'WARNING', 's', 'm', now(), TRUE)", (non_owner, key)).fetchone()[0]
        assert route == "SHADOW", "l'écriture du moteur qui n'est pas propriétaire va dans alerts_shadow"
        assert c.execute("SELECT count(*) FROM alerts WHERE alert_key = %s", (key,)).fetchone()[0] == 0
        with pytest.raises(Exception, match="permission denied"):
            c.execute("SELECT set_alert_rule_engine('LOW_STOCK', 'FLINK', 'moteur', 'tentative')")
        c.rollback()
        with pytest.raises(Exception, match="permission denied"):
            c.execute("UPDATE alert_rule_engines SET owner_engine = 'FLINK'")
        c.rollback()
        with pytest.raises(Exception, match="moteur inconnu"):
            c.execute("SELECT write_alert('KAFKA', %s, 'LOW_STOCK', 'WARNING', 's', 'm', now(), TRUE)", (key,))
        c.rollback()
    with pg_superuser() as c:
        c.execute("SET search_path = analytics")
        c.execute("DELETE FROM alerts_shadow WHERE alert_key = %s", (key,))
        with pytest.raises(Exception, match="acteur et motif obligatoires"):
            c.execute("SELECT set_alert_rule_engine('LOW_STOCK', 'FLINK', 'recette', '  ')")
        c.rollback()
        c.commit()


def test_the_job_survives_the_loss_of_its_task_manager_without_changing_the_result():
    before = flink_output()
    assert len(before) > 1000
    docker("restart", TASK_MANAGER)
    wait_until(lambda: job_state() in ("RESTARTING", "FAILING", "RUNNING"), 60, interval=1, what="le JobManager constate la perte")
    wait_until(lambda: job_state() == "RUNNING", 240, interval=5, what="job relancé après la perte du TaskManager")
    wait_until(lambda: flink_output() == before, 180, interval=5, what="même résultat après reprise (aucune alerte perdue ni inventée)")
    s = generate("--scenario", "lowstock")
    key = f"LOW_STOCK:{s['expected']['low_stock_product']}:1"
    wait_until(lambda: key in flink_output(), 90, interval=1, what="un nouvel événement est traité après la reprise")


def test_flink_metrics_are_exposed_to_prometheus():
    out = docker("exec", TASK_MANAGER, "curl", "-s", "http://localhost:9249/metrics").stdout
    for name in ("alerts_active_emitted", "duplicate_events", "baseline_loads"):
        assert name in out, f"mesure absente : {name}"
    config = (os.path.dirname(__file__) + "/../../../Backend/observability/prometheus/prometheus.yml")
    assert "flink-jobmanager:9249" in open(config, encoding="utf-8").read()
