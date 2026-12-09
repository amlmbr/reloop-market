#!/usr/bin/env python3
"""Sonde du cycle « stock bas → alerte → réapprovisionnement → alerte résolue » sur la pile RÉELLE, avec les horodatages de chaque étape.

Pour une référence synthétique IDENTIFIÉE (--product, sinon tirée dans une plage réservée), la sonde :
  1. publie `lowstock` (réception de 10, réservation de 8 : disponible 2 ≤ seuil 5) puis, plus tard, `restock` (+20) avec le générateur de la plateforme ;
  2. relève, pour chaque message, topic / partition / offset / clé Kafka / event_id (consommation des offsets publiés) ;
  3. interroge toutes les ~1 s : l'ingestion brute (`analytics.ingest_offsets`), le traitement (`pipeline_status` : lot et dernier événement), l'état reconstitué
     (`stock_levels`), l'alerte en base (`alerts.active`) et l'alerte telle que la renvoie L'API (`GET /v1/alerts`, jeton admin.demo) ;
  4. affiche la chronologie (secondes depuis la publication) et les lots Spark vus dans les journaux pendant la mesure.

    python scripts/probe_stock_alert.py [--product 997123] [--json sortie.json]
Lecture seule côté bases (superutilisateur local de démonstration) ; n'écrit que des événements synthétiques dans Kafka (plage de références réservée aux essais).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "tests" / "integration" / "auth", ROOT / "Backend" / "data" / "database"):
    sys.path.insert(0, str(p))
import kc  # noqa: E402
from common import pg_superuser  # noqa: E402
from confluent_kafka import Consumer, TopicPartition  # noqa: E402

GEN = ROOT / "Backend" / "data" / "event-generator" / "generate.py"
BOOT = "127.0.0.1:19092"
TOPIC = "reloop.inventory.events"
INSIGHTS = "http://127.0.0.1:8005"


def now() -> float:
    return time.time()


def iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%H:%M:%S.%f")[:-3] + "Z"


class Probe:
    def __init__(self, product: int):
        self.pid = product
        self.t0 = 0.0
        self.pg = pg_superuser(autocommit=True)
        self.consumer = Consumer({"bootstrap.servers": BOOT, "group.id": f"probe-{int(now())}", "enable.auto.commit": False, "auto.offset.reset": "latest"})
        self.token = ""
        self.token_at = 0.0

    def api_alert_present(self) -> bool | None:
        if now() - self.token_at > 200:
            self.token = kc.login("reloop-admin-web", "admin.demo", kc.seed_password()).access_token
            self.token_at = now()
        r = httpx.get(f"{INSIGHTS}/v1/alerts", headers={"Authorization": f"Bearer {self.token}"}, timeout=15)
        if r.status_code != 200:
            return None  # ne JAMAIS interpréter un refus comme « absente » : la sonde le dit
        return any(f"Référence {self.pid}," in x.get("message", "") for x in r.json())

    def watermarks(self) -> dict[int, int]:
        meta = self.consumer.list_topics(TOPIC, timeout=10).topics[TOPIC]
        return {p: self.consumer.get_watermark_offsets(TopicPartition(TOPIC, p), timeout=10)[1] for p in meta.partitions}

    def publish(self, scenario: str, *extra: str) -> dict:
        before = self.watermarks()
        t = now()
        out = subprocess.run([sys.executable, str(GEN), "--bootstrap", BOOT, "--scenario", scenario, *extra], capture_output=True, text=True, timeout=120)
        if out.returncode:
            raise SystemExit(out.stderr)
        t_done = now()
        self.consumer.assign([TopicPartition(TOPIC, p, o) for p, o in before.items()])
        found = []
        deadline = now() + 10
        while now() < deadline and not found:
            m = self.consumer.poll(1.0)
            while m is not None:
                if m.error() is None and m.key() and m.key().decode() == f"stock-{self.pid}-1":
                    ev = json.loads(m.value())
                    found.append({"partition": m.partition(), "offset": m.offset(), "key": m.key().decode(), "event_id": ev["event_id"], "occurred_at": ev["occurred_at"],
                                  "type": ev["payload"].get("movement_type"), "qty": ev["payload"].get("quantity_delta"), "reserved": ev["payload"].get("reserved_delta")})
                m = self.consumer.poll(0.2)
        return {"scenario": scenario, "t_publish": t, "t_flushed": t_done, "run": json.loads(out.stdout.strip().splitlines()[-1]), "kafka": found}

    def snapshot(self) -> dict:
        with self.pg.cursor() as c:
            c.execute("SELECT pipeline, last_batch_id, last_event_time, processed_at FROM analytics.pipeline_status")
            st = {r[0]: {"batch": r[1], "last_event": r[2], "processed_at": r[3]} for r in c.fetchall()}
            c.execute("SELECT topic, partition_id, next_offset FROM analytics.ingest_offsets WHERE topic = %s", (TOPIC,))
            ing = {r[1]: r[2] for r in c.fetchall()}
            c.execute("SELECT on_hand, reserved, updated_at FROM analytics.stock_levels WHERE product_id = %s AND warehouse_id = 1", (self.pid,))
            lv = c.fetchone()
            c.execute("SELECT active, severity, last_seen_at FROM analytics.alerts WHERE alert_key = %s", (f"LOW_STOCK:{self.pid}:1",))
            al = c.fetchone()
        return {"status": st, "ingested": ing, "level": lv, "alert": al}

    def wait(self, label: str, msg: dict, want_alert_active: bool, timeout: float) -> dict:
        """Attend que chaque étape soit franchie ; renvoie les instants (s depuis la publication) de la première observation."""
        part, off = msg["partition"], msg["offset"]
        occurred = datetime.fromisoformat(msg["occurred_at"].replace("Z", "+00:00"))
        seen: dict[str, float] = {}
        t_pub = msg["t_publish"]
        deadline = t_pub + timeout
        batches = {}
        while now() < deadline:
            s = self.snapshot()
            t = now() - t_pub
            if "raw_ingested" not in seen and s["ingested"].get(part, 0) > off:
                seen["raw_ingested"] = t
            proc = s["status"].get("process", {})
            if "processed" not in seen and proc.get("last_event") and proc["last_event"] >= occurred:
                seen["processed"] = t; batches["process"] = proc["batch"]
            stk = s["status"].get("stock", {})
            if "stock_stage" not in seen and stk.get("last_event") and stk["last_event"] >= occurred:
                seen["stock_stage"] = t; batches["stock"] = stk["batch"]
            if s["alert"] and s["alert"][0] == want_alert_active and "alert_row" not in seen and (s["level"] is not None):
                seen["alert_row"] = t
            present = self.api_alert_present()
            if present is not None and present == want_alert_active and "api" not in seen:
                seen["api"] = t
            if "api" in seen and "alert_row" in seen and ("stock_stage" in seen or t > seen["api"] + 25):
                break
            time.sleep(0.8)
        seen["batches"] = batches  # type: ignore[assignment]
        seen["state_at_end"] = {k: str(v) for k, v in self.snapshot().items() if k in ("level", "alert")}  # type: ignore[assignment]
        print(f"\n== {label} (clé {msg['key']}, partition {part}, offset {off}, event_id {msg['event_id']}) ==")
        for k in ("raw_ingested", "processed", "stock_stage", "alert_row", "api"):
            print(f"  {k:14s} : {'%.1f s' % seen[k] if k in seen else 'NON ATTEINT dans %d s' % timeout}")
        print(f"  lots : {batches}")
        return seen


def spark_batches(since_iso: str) -> list[str]:
    out = subprocess.run(["docker", "compose", "--profile", "core", "--profile", "data", "logs", "--no-log-prefix", "--since", since_iso, "spark-streaming"], capture_output=True, text=True, cwd=ROOT, timeout=60)
    return [ln.strip()[:170] for ln in out.stdout.splitlines() if re.search(r"pipeline lot|falling behind", ln)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--product", type=int, default=int(996000 + now() % 3000))
    ap.add_argument("--json", default=None)
    ap.add_argument("--timeout", type=float, default=240)
    a = ap.parse_args()
    pr = Probe(a.product)
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"référence synthétique {a.product} · début {started} · état initial : {pr.snapshot()['level']}")
    low = pr.publish("lowstock", "--product", str(a.product))
    msgs = {m["type"] + str(m["qty"]) + "/" + str(m["reserved"]): m for m in low["kafka"]}
    print("lowstock publié :", json.dumps(low["kafka"], default=str))
    first = low["kafka"][-1]  # la dernière (réservation) : l'alerte n'existe qu'une fois les deux traitées
    first = {**first, "t_publish": low["t_publish"]}
    r1 = pr.wait("stock bas -> alerte ouverte", first, True, a.timeout)
    time.sleep(2)
    res = pr.publish("restock", "--product", str(a.product))
    print("restock publié :", json.dumps(res["kafka"], default=str))
    m2 = {**res["kafka"][-1], "t_publish": res["t_publish"]}
    r2 = pr.wait("réapprovisionnement -> alerte résolue", m2, False, a.timeout)
    print("\nlots Spark vus pendant la mesure :")
    for ln in spark_batches(started)[-14:]:
        print("  ", ln)
    if a.json:
        Path(a.json).write_text(json.dumps({"product": a.product, "lowstock": {"publish": low, "stages": r1}, "restock": {"publish": res, "stages": r2}}, default=str, ensure_ascii=False, indent=1), encoding="utf-8")
    ok = "api" in r1 and "api" in r2
    print("\nRÉSULTAT :", "cycle complet observé dans l'API" if ok else "cycle INCOMPLET")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
