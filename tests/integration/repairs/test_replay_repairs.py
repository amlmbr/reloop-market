"""Rejeu des écritures de repairs : relancer une recherche qui ne change rien ou accepter deux fois n'ajoute ni historique ni événement."""
import uuid

import httpx
from conftest import REPAIRS, auth, certified_unit, create_repair, make_product, new_model, repair, unit
from common import pg_superuser


def _events(rid: str) -> list[str]:
    with pg_superuser() as c, c.cursor() as cur:
        cur.execute("SELECT event_type FROM repairs.outbox_events WHERE aggregate_id = %s ORDER BY occurred_at", (rid,))
        return [r[0] for r in cur.fetchall()]


def _matched(tokens):
    model = new_model()
    unit_id = certified_unit(tokens, make_product(tokens, "Pompe rejeu", 4000, [(model, True)]), "A")["id"]
    created = create_repair(tokens, "customer", model).json()
    assert created["status"] == "MATCHED", created
    return created["id"], unit_id


def post(tokens, path, **kw):
    headers = {**auth(tokens["customer"]), **kw.pop("headers", {})}
    return httpx.post(f"{REPAIRS}{path}", headers=headers, timeout=60, **kw)


def test_matching_again_without_any_change_writes_nothing(tokens):
    rid, _ = _matched(tokens)
    before = repair(tokens, "customer", rid).json()
    events = _events(rid)
    for _ in range(2):
        again = post(tokens, f"/v1/repairs/{rid}/match")
        assert again.status_code == 200 and again.json()["status"] == "MATCHED"
    after = repair(tokens, "customer", rid).json()
    assert [p["id"] for p in after["proposals"]] == [p["id"] for p in before["proposals"]]
    assert after.get("history") == before.get("history") and _events(rid) == events


def test_accepting_twice_with_the_same_key_reserves_once(tokens):
    rid, unit_id = _matched(tokens)
    proposal = repair(tokens, "customer", rid).json()["proposals"][0]["id"]
    key = {"Idempotency-Key": f"rejeu-{uuid.uuid4().hex}"}
    first, second = (post(tokens, f"/v1/repairs/{rid}/proposals/{proposal}/accept", headers=key) for _ in range(2))
    assert first.status_code == 200 and second.status_code == 200, second.text
    assert _events(rid).count("repair.accepted") == 1
    assert [h["event_type"] for h in unit(tokens, unit_id)["history"]].count("RESERVED") == 1
