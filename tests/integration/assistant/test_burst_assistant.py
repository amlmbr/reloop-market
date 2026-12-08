"""Envois SIMULTANÉS des écritures de l'assistant (pile réelle, demandes traitées par règles) : un seul effet, jamais de 5xx."""
import importlib.util
import random
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from assistant_support import ASSISTANT, H

_here = Path(__file__).resolve().parent
sys.path.insert(0, str(_here.parent))
from burst import burst, first_ok  # noqa: E402


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


replay = _load("burst_replay", _here / "test_replay_assistant.py")
proposals, receipts = replay.proposals, replay.receipts
reports = _load("burst_reports", _here / "test_reports.py")
rc = proposals.rc
world, waiting = replay.world, replay.waiting          # fixtures réutilisées
INTERNAL, CUSTOMER, post, finished = replay.INTERNAL, replay.CUSTOMER, replay.post, replay.finished

AUDIENCES = pytest.mark.parametrize("api,role,message", [(INTERNAL, "admin", "Affiche les commandes en échec aujourd'hui"), (CUSTOMER, "customer", "Ouvre mon panier")],
                                    ids=["personnel", "client"])


def count(sql: str, *params) -> int:
    return rc.su_query(sql, params)[0][0]


@AUDIENCES
def test_the_same_message_sent_at_once_creates_one_task(tokens, api, role, message):
    key = {"Idempotency-Key": uuid.uuid4().hex}
    answers, codes = burst(lambda: post(f"{api}/chat", tokens[role], json={"message": message}, headers=key))
    # Un envoi arrivé pendant que le premier est pris en charge est refusé « en cours » : il se renvoie, il ne crée rien.
    assert all(a.status_code == 202 or a.json()["code"] == "REQUEST_IN_PROGRESS" for a in answers), [a.text[:200] for a in answers]
    accepted = first_ok(answers, 202).json()
    assert {a.json()["task_id"] for a in answers if a.status_code == 202} == {accepted["task_id"]}
    assert count("SELECT count(*) FROM assistant.tasks WHERE conversation_id = %s", accepted["conversation_id"]) == 1
    again = post(f"{api}/chat", tokens[role], json={"message": message}, headers=key)
    assert again.status_code == 202 and again.json()["task_id"] == accepted["task_id"]


@AUDIENCES
def test_resume_cancel_and_ack_sent_at_once_act_once(tokens, api, role, message):
    token = tokens[role]
    task_id, task = finished(api, token, message)
    action = task["result"]["actions"][0]["action_id"]
    _, codes = burst(lambda: post(f"{api}/actions/{action}/ack", token, json={"state": "executed"}))
    assert codes == [200] + [409] * 5, codes

    # Tâche remise « interrompue » (ce que fait un redémarrage du service) : une seule reprise doit partir.
    rc.su_query("UPDATE assistant.tasks SET state = 'interrupted' WHERE id = %s RETURNING id", (task_id,))
    _, codes = burst(lambda: post(f"{api}/tasks/{task_id}/resume", token))
    assert codes == [202] + [409] * 5, codes
    assert count("SELECT resume_count FROM assistant.tasks WHERE id = %s", task_id) == 1

    other_id, _ = finished(api, token, message)
    rc.su_query("UPDATE assistant.tasks SET state = 'awaiting_approval' WHERE id = %s RETURNING id", (other_id,))
    answers, codes = burst(lambda: post(f"{api}/tasks/{other_id}/cancel", token))
    assert first_ok(answers) and set(codes) <= {200, 409}, codes
    assert httpx.get(f"{api}/tasks/{other_id}", headers=H(token), timeout=30).json()["state"] == "cancelled"


def test_the_same_report_asked_at_once_is_stored_once(tokens):
    start = datetime.now(timezone.utc) - timedelta(days=random.randint(10, 80), minutes=random.randint(0, 1400))
    body = {"kind": "on_demand", "start": start.isoformat(), "end": (start + timedelta(days=3)).isoformat()}
    answers, codes = burst(lambda: reports.create(tokens["admin"], **body))
    assert set(codes) <= {200, 201}, [a.text[:200] for a in answers]
    assert len({a.json()["id"] for a in answers}) == 1


def test_automations_run_at_once_process_each_window_once(tokens):
    def run():
        return httpx.post(f"{reports.AUTO}/run", headers=H(tokens["admin"]), timeout=180)

    assert run().status_code == 200          # les fenêtres échues ont maintenant une ligne
    windows = {w["automation"]: w["window"] for w in httpx.get(reports.AUTO, headers=H(tokens["admin"]), timeout=30).json()["due_windows"]}
    for name, window in windows.items():     # remises « à reprendre » : sans cela les six envois seraient tous ignorés et ne prouveraient rien
        rc.su_query("UPDATE assistant.automation_runs SET state = 'failed', started_at = now() - interval '1 hour', detail = detail || '{\"attempts\": 1}' "
                    "WHERE automation = %s AND window_key = %s RETURNING id", (name, window))
    answers, codes = burst(run)
    assert codes == [200] * 6, codes
    for name in windows:
        states = [r["state"] for a in answers for r in a.json()["results"] if r["automation"] == name]
        assert len(states) == 6 and states.count("skipped") == 5, (name, states)


def test_a_receipt_uploaded_and_applied_at_once_adds_the_stock_once(tokens, world):
    admin, reference = tokens["admin"], receipts.ref()
    document = receipts.csv(reference, f"A1;{world['sku']};{world['wcode']};3;unité;;PASSED;Fournisseur d'essai")
    before = receipts.stock_of(admin, world["pid"], world["wid"])
    answers, codes = burst(lambda: receipts.upload(admin, "csv", document))
    assert set(codes) <= {200, 201}, [a.text[:200] for a in answers]
    batch = {a.json()["id"] for a in answers}
    assert len(batch) == 1
    url = f"{receipts.RC}/{batch.pop()}"
    answers, codes = burst(lambda: post(f"{url}/apply", admin))
    assert first_ok(answers) and set(codes) <= {200, 409}, [a.text[:200] for a in answers]
    assert receipts.stock_of(admin, world["pid"], world["wid"]) == before + 3
    assert len(receipts.movements_with(admin, world["pid"], world["wid"], f"RCPT:{reference}:A1")) == 1


def test_receipt_revalidation_rejection_and_cancellation_sent_at_once_move_no_stock(tokens, world):
    admin, reference = tokens["admin"], receipts.ref()
    sent = receipts.upload(admin, "csv", receipts.csv(reference, f"A1;{world['sku']};{world['wcode']};3;unité;;PASSED;Fournisseur d'essai"))
    url = f"{receipts.RC}/{sent.json()['id']}"
    before = receipts.stock_of(admin, world["pid"], world["wid"])
    for path, body in (("revalidate", None), ("lines/A1/reject", {"reason": "essai simultané"}), ("cancel", None)):
        answers, codes = burst(lambda: post(f"{url}/{path}", admin, json=body))
        assert first_ok(answers) and set(codes) <= {200, 409}, (path, [a.text[:200] for a in answers])
    assert httpx.get(url, headers=H(admin), timeout=30).json()["state"] == "cancelled"
    assert receipts.stock_of(admin, world["pid"], world["wid"]) == before


def _events(pid: str, event_type: str) -> int:
    return count("SELECT count(*) FROM assistant.proposal_events WHERE proposal_id = %s AND event_type = %s", pid, event_type)


def test_a_purchase_draft_created_decided_and_executed_at_once_counts_once(tokens, waiting):
    key = uuid.uuid4().hex
    answers, codes = burst(lambda: proposals.create(tokens, "sales", key=key))
    assert set(codes) <= {200, 201}, [a.text[:200] for a in answers]
    ids = {a.json()["proposal_id"] for a in answers}
    assert len(ids) == 1
    draft = first_ok(answers).json()
    url = f"{proposals.P}/{draft['proposal_id']}"
    bound = {"version": draft["version"], "content_hash": draft["content_hash"]}

    _, codes = burst(lambda: post(f"{url}/submit", tokens["sales"]))
    assert codes == [200] + [409] * 5, codes
    _, codes = burst(lambda: post(f"{url}/approve", tokens["admin"], json=bound))
    assert codes == [200] + [409] * 5, codes
    execution = {"Idempotency-Key": uuid.uuid4().hex}
    answers, codes = burst(lambda: post(f"{url}/execute", tokens["admin"], headers=execution))
    assert first_ok(answers) and set(codes) <= {200, 409}, [a.text[:200] for a in answers]
    for event_type in ("created", "submitted", "approved", "executing", "completed"):
        assert _events(draft["proposal_id"], event_type) == 1, event_type

    refused = proposals.create(tokens, "sales").json()["proposal_id"]
    assert post(f"{proposals.P}/{refused}/submit", tokens["sales"]).status_code == 200
    _, codes = burst(lambda: post(f"{proposals.P}/{refused}/reject", tokens["admin"], json={"note": "essai simultané"}))
    assert codes == [200] + [409] * 5, codes
    assert _events(refused, "rejected") == 1


@pytest.mark.parametrize("path", ["providers/openrouter/probe", "providers/local/probe"])
def test_probes_sent_at_once_only_test_the_provider(tokens, path):
    answers, codes = burst(lambda: post(f"{INTERNAL}/{path}", tokens["admin"]))
    assert set(codes) <= {202, 409, 429}, [a.text[:200] for a in answers]
