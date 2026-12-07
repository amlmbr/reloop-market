"""Pseudonymisation dès la zone staging (consigne du sujet : « remplacez l'email du client par un code dès la zone staging » ; ADR-015).
Démonstration avec des clients FICTIFS mais identifiables (adresses en `.invalid`, identifiants 9 000 001 et 9 000 002) publiés dans Kafka puis suivis dans toutes les zones.
Le test n'affirme PAS l'anonymisation : il vérifie la pseudonymisation (même client = même code, clé nécessaire pour ré-identifier)."""
import json
import os
import re
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from confluent_kafka import Producer

from conftest import KAFKA, ROOT, delta, table, wait_until

sys.path.insert(0, str(ROOT / "Backend" / "data-platform" / "streaming"))
import pseudonym  # noqa: E402

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")
ALICE, ALICE_ID, ALICE_MAIL = "Alice Fictive", 9000001, "alice.fictive@example.invalid"
BOB_ID, BOB_MAIL = 9000002, "bob.fictif@example.invalid"
RUN = uuid.uuid4().hex[:8]


def _event(oid, customer_id, mail, *, total=2500, drop_total=False, note=None):
    payload = {"order_id": oid, "customer_id": customer_id, "customer_email": mail, "synthetic": True, "run_id": f"pseudo-{RUN}"}
    if not drop_total:
        payload["total_cents"] = total
    if note:
        payload["note"] = note
    return {"event_id": str(uuid.uuid4()), "event_type": "order.created", "schema_version": 1,
            "occurred_at": (datetime.now(timezone.utc) - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%S.000Z"),   # ancien : hors fenêtres en cours, ne fausse aucun chiffre
            "aggregate_id": f"order-{oid}", "correlation_id": f"pseudo-{RUN}", "payload": payload}


@pytest.fixture(scope="module")
def injected():
    """Deux commandes d'Alice (une avec son adresse dans un texte libre), une de Bob, et un événement INVALIDE d'Alice (total manquant) destiné à la quarantaine."""
    base = 990_000_000 + int(RUN, 16) % 1_000_000
    evs = {"alice1": _event(base + 1, ALICE_ID, ALICE_MAIL), "alice2": _event(base + 2, ALICE_ID, ALICE_MAIL, note=f"livrer à {ALICE} ({ALICE_MAIL})"),
           "bob": _event(base + 3, BOB_ID, BOB_MAIL, total=4100), "bad": _event(base + 4, ALICE_ID, ALICE_MAIL, drop_total=True)}
    p = Producer({"bootstrap.servers": KAFKA})
    for ev in evs.values():
        p.produce("reloop.orders.events", key=ev["aggregate_id"], value=json.dumps(ev).encode())
    assert p.flush(30) == 0
    ids = {k: v["event_id"] for k, v in evs.items()}
    good = {ids["alice1"], ids["alice2"], ids["bob"]}
    wait_until(lambda: len([r for r in table("curated", "events") if r["event_id"] in good]) == 3, 180, 3, "3 événements fictifs dans curated")
    wait_until(lambda: [r for r in table("staging", "quarantine") if f"order-{base + 4}" in (r["value"] or "")], 120, 3, "événement invalide en quarantaine")
    return {"events": evs, "ids": ids, "base": base}


def _all_text(rows):
    return "\n".join(json.dumps(r, default=str, ensure_ascii=False) for r in rows)


def test_raw_is_the_restricted_untouched_copy_while_staging_curated_and_quarantine_hold_codes(injected):
    ids, base = injected["ids"], injected["base"]
    raw = [r for r in table("raw", "events") if ids["alice1"] in (r["value"] or "")]
    assert raw and ALICE_MAIL in raw[0]["value"]                                    # raw = copie brute des messages (accès restreint) : non modifiée, par conception
    wanted = {ids["alice1"], ids["alice2"], ids["bob"]}
    staging = [r for r in table("staging", "events_valid") if r["event_id"] in wanted]
    curated = [r for r in table("curated", "events") if r["event_id"] in wanted]
    quarantine = [r for r in table("staging", "quarantine") if f"order-{base + 4}" in (r["value"] or "")]
    assert len(staging) >= 3 and len(curated) == 3 and len(quarantine) == 1
    for zone, rows in (("staging", staging), ("curated", curated), ("quarantine", quarantine)):
        text = _all_text(rows)
        assert ALICE_MAIL not in text and BOB_MAIL not in text and not EMAIL_RE.search(text), f"adresse e-mail en clair en {zone}"
        assert str(ALICE_ID) not in text and str(BOB_ID) not in text, f"identifiant client en clair en {zone}"
        assert '"customer_id"' not in text and "customer_email" not in text.replace("customer_email_code", ""), f"champ personnel en clair en {zone}"


def test_the_same_customer_keeps_the_same_code_in_every_zone_and_two_customers_differ(injected):
    ids = injected["ids"]
    wanted = {ids["alice1"], ids["alice2"], ids["bob"]}
    cur = {r["event_id"]: r for r in table("curated", "events") if r["event_id"] in wanted}
    a1, a2, b = cur[ids["alice1"]], cur[ids["alice2"]], cur[ids["bob"]]
    assert a1["customer_code"] == a2["customer_code"] == pseudonym.customer_code(ALICE_ID)       # code attendu, recalculé avec la clé
    assert b["customer_code"] == pseudonym.customer_code(BOB_ID) != a1["customer_code"]
    stg = {r["event_id"]: r for r in table("staging", "events_valid") if r["event_id"] in wanted}
    assert stg[ids["alice1"]]["customer_code"] == a1["customer_code"]                              # staging puis curated : même code
    pay = json.loads(a2["payload"])
    assert pay["customer_email_code"] == pseudonym.email_code(ALICE_MAIL) and "customer_id" not in pay
    assert pseudonym.email_code(ALICE_MAIL) in pay["note"] and ALICE_MAIL not in pay["note"]        # adresse dans un texte libre : remplacée par son code
    assert re.fullmatch(r"cus\.[A-Za-z0-9]+\.[0-9a-f]{24}", a1["customer_code"])


def test_analytic_links_survive_orders_per_customer_and_distinct_customers(injected):
    ids = injected["ids"]
    wanted = {ids["alice1"], ids["alice2"], ids["bob"]}
    rows = [r for r in table("curated", "events") if r["event_id"] in wanted]
    per_customer: dict[str, int] = {}
    for r in rows:
        per_customer[r["customer_code"]] = per_customer.get(r["customer_code"], 0) + 1
    assert sorted(per_customer.values()) == [1, 2] and len(per_customer) == 2                        # Alice : 2 commandes, Bob : 1 ; 2 clients distincts
    assert sum(r["total_cents"] for r in rows) == 2500 + 2500 + 4100                                  # les mesures métier sont intactes


def test_no_personal_value_exists_in_any_curated_staging_or_consumption_table(injected):
    for bucket, name in (("staging", "events_valid"), ("staging", "quarantine"), ("curated", "events")):
        cols = {f.name for f in delta(bucket, name).schema().fields}
        assert "customer_id" not in cols, f"colonne customer_id encore présente dans {bucket}/{name}"
        assert not EMAIL_RE.search(_all_text(table(bucket, name))), f"adresse e-mail dans {bucket}/{name}"
    for name in ("sales_by_minute", "payments_by_minute", "stock_levels", "alerts"):
        cols = {f.name for f in delta("consumption", name).schema().fields}
        assert not {c for c in cols if "customer" in c or "email" in c}, f"colonne personnelle dans consumption/{name}"


def test_the_pipeline_refuses_to_start_without_the_key_instead_of_writing_in_clear():
    r = subprocess.run(["docker", "run", "--rm", "-e", "PSEUDO_KEY=", "--entrypoint", "python3", "reloop-spark-streaming:4.0.5", "-c",
                        "import pseudonym; pseudonym.require_key()"], capture_output=True, text=True, timeout=120)
    assert r.returncode != 0 and "PSEUDO_KEY absente" in (r.stderr + r.stdout)


def test_the_key_is_only_in_the_environment_never_in_the_image_or_the_repository():
    img = subprocess.run(["docker", "inspect", "reloop-spark-streaming:4.0.5", "--format", "{{json .Config.Env}}"], capture_output=True, text=True, timeout=60).stdout
    assert "PSEUDO_KEY" not in img                                                                   # absente de la définition de l'image (fournie au démarrage par compose)
    key = os.environ["PSEUDO_KEY"]
    skip = ("node_modules", ".venv", "dist", "target", "test-results", "evidence", ".expo", "backups")
    hits = [str(p.relative_to(ROOT)) for p in ROOT.rglob("*") if p.is_file() and p.suffix in {".py", ".md", ".yaml", ".yml", ".json", ".sh", ".ps1", ".cjs", ".ts", ".tsx", ".example"}
            and not any(x in p.parts for x in skip) and key in p.read_text(encoding="utf-8", errors="ignore")]
    assert hits == [], f"la clé figure dans le dépôt : {hits}"


def test_reidentification_works_with_the_key_and_fails_with_another_one():
    script = ROOT / "scripts" / "pseudonym_reidentify.py"
    code = pseudonym.customer_code(1)
    ok = subprocess.run([sys.executable, str(script), "--code", code], capture_output=True, text=True, timeout=60)
    assert ok.returncode == 0 and "n° 1" in ok.stdout                                                  # le détenteur de la clé retrouve le client interne
    bad = subprocess.run([sys.executable, str(script), "--code", code], capture_output=True, text=True, timeout=60,
                         env={**os.environ, "PSEUDO_KEY": "une-autre-cle-fictive-0123456789-abcdef"})
    assert bad.returncode == 1 and "aucun client" in bad.stdout                                         # sans la bonne clé : aucun résultat
