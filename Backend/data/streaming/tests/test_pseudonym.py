"""Tests unitaires de la pseudonymisation (sans Spark, sans réseau). Les identités ci-dessous sont FICTIVES (domaine réservé .invalid)."""
import hashlib
import json
import re
from pathlib import Path

import pytest

import pseudonym as ps

ALICE = "alice.martin@example.invalid"


def test_the_same_customer_always_gets_the_same_code_and_different_customers_differ():
    assert ps.customer_code(42) == ps.customer_code("42") == ps.customer_code(" 42 ")
    assert ps.customer_code(42) != ps.customer_code(43)
    assert re.fullmatch(r"cus\.t1\.[0-9a-f]{24}", ps.customer_code(42))


def test_the_code_depends_on_the_secret_key_and_cannot_be_recomputed_without_it(monkeypatch):
    before = ps.customer_code(42)
    monkeypatch.setenv("PSEUDO_KEY", "une-autre-cle-fictive-0123456789-abcdef")
    ps._KEY_CACHE.clear()
    assert ps.customer_code(42) != before
    plain = hashlib.sha256(b"42").hexdigest()[:24]            # un simple SHA-256 d'identifiant numérique se retrouve par énumération : ce n'est pas le mécanisme
    assert before.split(".")[-1] != plain


def test_the_key_id_is_part_of_the_code_so_a_rotation_is_visible(monkeypatch):
    old = ps.customer_code(7)
    monkeypatch.setenv("PSEUDO_KEY_ID", "t2")
    assert ps.customer_code(7).split(".")[1] == "t2" and ps.customer_code(7) != old


def test_no_key_or_a_short_key_stops_the_pipeline_instead_of_writing_in_clear(monkeypatch):
    for value in ("", "trop-court"):
        monkeypatch.setenv("PSEUDO_KEY", value)
        ps._KEY_CACHE.clear()
        with pytest.raises(ps.PseudonymKeyError):
            ps.require_key()


def test_the_key_can_come_from_a_secret_file(monkeypatch):
    f = Path(__file__).with_name("_cle_fictive.tmp")
    f.write_text("cle-dans-un-fichier-secret-0123456789\n", encoding="utf-8")
    try:
        monkeypatch.delenv("PSEUDO_KEY", raising=False)
        monkeypatch.setenv("PSEUDO_KEY_FILE", str(f))
        ps._KEY_CACHE.clear()
        assert ps.customer_code(1).startswith("cus.t1.")
    finally:
        f.unlink(missing_ok=True)


def test_an_email_is_replaced_by_a_code_whatever_its_case_and_the_same_email_gives_the_same_code():
    assert ps.email_code(ALICE) == ps.email_code(" ALICE.Martin@Example.INVALID ")
    assert ps.email_code(ALICE) != ps.email_code("bob@example.invalid")
    assert "@" not in ps.email_code(ALICE) and "alice" not in ps.email_code(ALICE)


def test_payload_loses_customer_id_and_email_keys_and_gains_codes_keeping_the_analytic_link():
    out = ps.redact_payload({"order_id": 5, "customer_id": 42, "customer_email": ALICE, "total_cents": 1500, "note": f"contact : {ALICE}"})
    assert "customer_id" not in out and "customer_email" not in out
    assert out["customer_code"] == ps.customer_code(42) and out["customer_email_code"] == ps.email_code(ALICE)
    assert out["order_id"] == 5 and out["total_cents"] == 1500                           # les mesures métier ne bougent pas
    assert ALICE not in json.dumps(out) and ps.email_code(ALICE) in out["note"]           # adresse repérée dans un texte libre : remplacée par son code


def test_nested_structures_are_cleaned_too():
    out = ps.redact_payload({"items": [{"product_id": 1, "buyer": {"mail": ALICE, "customer_id": 9}}]})
    assert ALICE not in json.dumps(out) and '"customer_id"' not in json.dumps(out)


def test_an_envelope_is_cleaned_in_its_payload_and_its_other_fields_survive():
    env = {"event_id": "e1", "event_type": "order.created", "occurred_at": "2026-11-23T10:00:00Z", "payload": {"order_id": 1, "customer_id": 42}}
    out = json.loads(ps.redact_text(json.dumps(env)))
    assert out["event_id"] == "e1" and out["payload"] == {"order_id": 1, "customer_code": ps.customer_code(42)}
    env2 = {"event_id": "e2", "payload": {"customer_email": ALICE}}
    assert json.loads(ps.redact_text(json.dumps(env2)))["payload"] == {"customer_email_code": ps.email_code(ALICE)}


def test_a_payload_given_alone_is_cleaned_too():
    out = json.loads(ps.redact_text(json.dumps({"order_id": 1, "customer_id": 42, "customer_email": ALICE})))
    assert "customer_id" not in out and "customer_email" not in out and out["customer_code"] == ps.customer_code(42)
    assert out["customer_email_code"] == ps.email_code(ALICE)                       # un seul codage : le code de l'adresse, pas le code d'un code


def test_text_that_is_not_valid_json_keeps_no_content_in_the_quarantine_zone():
    """Politique (chantier 1 de l'audit) : un message illisible n'est pas « nettoyé » par expressions régulières ; la quarantaine n'en garde que la longueur et une empreinte à clé."""
    broken = f'{{"payload": {{"customer_id": 42, "customer_email": "{ALICE}", ' + "oups"
    out = ps.redact_text(broken)
    assert ALICE not in out and "customer_id" not in out
    assert set(json.loads(out)) == {"unreadable", "bytes", "keyed_digest"}


def test_none_stays_none_and_events_without_customer_are_untouched():
    assert ps.redact_text(None) is None and ps.customer_code(None) is None and ps.customer_code("") is None
    assert json.loads(ps.redact_text('{"order_id": 1}')) == {"order_id": 1}


def test_the_lake_schema_no_longer_has_a_clear_customer_id_column_and_the_pipeline_requires_the_key():
    src = (Path(__file__).resolve().parents[1] / "pipeline.py").read_text(encoding="utf-8")
    assert "customer_id BIGINT" not in src and "customer_code STRING" in src                # DDL des zones staging et curated
    assert "pseudonym.require_key()" in src                                                 # arrêt franc sans clé
    assert 'PSEUDO_TEXT(F.col("value"))' in src                                              # la quarantaine est pseudonymisée aussi


def test_the_key_is_never_hard_coded_in_the_repository_files():
    root = Path(__file__).resolve().parents[1]
    for f in list(root.glob("*.py")) + [root / "Dockerfile"]:
        assert not re.search(r"PSEUDO_KEY\s*=\s*['\"][^'\"]{8,}", f.read_text(encoding="utf-8")), f.name
