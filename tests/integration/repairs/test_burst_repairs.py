"""Envois SIMULTANÉS des écritures de repairs (pile réelle) : une seule demande, une seule réservation, une seule ligne d'historique, jamais de 5xx."""
import sys
import uuid
from pathlib import Path

from conftest import accept, certified_unit, create_repair, make_product, new_model, post, repair, stock, su_query, unit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from burst import burst, first_ok  # noqa: E402


def _history(rid: str, event_type: str) -> int:
    return su_query("SELECT count(*) FROM repairs.repair_events WHERE request_id = %s AND event_type = %s", (rid, event_type))[0][0]


def _events(rid: str, event_type: str) -> int:
    return su_query("SELECT count(*) FROM repairs.outbox_events WHERE aggregate_id = %s AND event_type = %s", (rid, event_type))[0][0]


def _scene(tokens, units: int = 1):
    model = new_model()
    pid = make_product(tokens, "Pompe simultanée", 4000, [(model, True)])
    return model, pid, [certified_unit(tokens, pid, "A")["id"] for _ in range(units)]


def test_the_same_request_sent_at_once_creates_one_repair(tokens):
    model, _, _ = _scene(tokens)
    key = f"burst-{uuid.uuid4().hex}"
    answers, codes = burst(lambda: create_repair(tokens, "customer", model, key=key))
    assert codes == [201] * 6, [a.text[:200] for a in answers]
    assert len({a.json()["id"] for a in answers}) == 1
    assert su_query("SELECT count(*) FROM repairs.repair_requests WHERE equipment_model = %s", (model,)) == [(1,)]


def test_matching_sent_at_once_writes_one_new_round(tokens):
    model = new_model()
    pid = make_product(tokens, "Pompe attendue", 4000, [(model, True)])
    rid = create_repair(tokens, "customer", model).json()["id"]
    certified_unit(tokens, pid, "A")          # l'exemplaire arrive après la demande : la relance doit écrire un tour, un seul
    answers, codes = burst(lambda: post(tokens, "customer", f"/v1/repairs/{rid}/match"))
    assert codes == [200] * 6 and {a.json()["status"] for a in answers} == {"MATCHED"}, codes
    assert len(repair(tokens, "customer", rid).json()["proposals"]) == 1
    assert su_query("SELECT count(*) FROM repairs.repair_events WHERE request_id = %s AND event_type = 'MATCHED' AND to_status = 'MATCHED'", (rid,)) == [(1,)]


def test_accepting_at_once_reserves_once_and_keeps_the_reservation(tokens):
    """Double clic sur « accepter » : l'exemplaire reste réservé pour la demande."""
    for _ in range(3):          # trois essais : la course dépend de l'ordonnancement
        model, pid, (unit_id,) = _scene(tokens)
        rid = create_repair(tokens, "customer", model).json()["id"]
        proposal = repair(tokens, "customer", rid).json()["proposals"][0]["id"]
        key = f"burst-{uuid.uuid4().hex}"
        answers, codes = burst(lambda: accept(tokens, "customer", rid, proposal, key=key))
        assert codes == [200] * 6, [a.text[:200] for a in answers]
        d = repair(tokens, "customer", rid).json()
        assert d["status"] == "ACCEPTED" and d["accepted_proposal_id"] == proposal
        assert unit(tokens, unit_id)["status"] == "RESERVED" and stock(tokens, pid)["quantity_reserved"] == 1
        assert _history(rid, "ACCEPTED") == 1 and _events(rid, "repair.accepted") == 1
        assert _history(rid, "PROPOSAL_UNAVAILABLE") == 0


def test_rejecting_at_once_records_one_refusal(tokens):
    model, _, _ = _scene(tokens, units=2)
    rid = create_repair(tokens, "customer", model).json()["id"]
    proposal = repair(tokens, "customer", rid).json()["proposals"][0]["id"]
    answers, codes = burst(lambda: post(tokens, "customer", f"/v1/repairs/{rid}/proposals/{proposal}/reject"))
    assert codes == [200] + [409] * 5, codes
    assert first_ok(answers) and _history(rid, "PROPOSAL_REJECTED") == 1


def test_cancelling_at_once_releases_once(tokens):
    model, pid, (unit_id,) = _scene(tokens)
    rid = create_repair(tokens, "customer", model).json()["id"]
    assert accept(tokens, "customer", rid, repair(tokens, "customer", rid).json()["proposals"][0]["id"]).status_code == 200
    answers, codes = burst(lambda: post(tokens, "customer", f"/v1/repairs/{rid}/cancel"))
    assert codes == [200] * 6 and {a.json()["status"] for a in answers} == {"CANCELLED"}, [a.text[:200] for a in answers]
    assert _history(rid, "CANCELLED") == 1 and _events(rid, "repair.cancelled") == 1
    assert unit(tokens, unit_id)["status"] == "IN_STOCK" and stock(tokens, pid)["quantity_reserved"] == 0
    assert [h["event_type"] for h in unit(tokens, unit_id)["history"]].count("RELEASED") == 1
