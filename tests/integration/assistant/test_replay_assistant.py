"""Rejeu des écritures de l'assistant : second envoi refusé (409) ou sans effet. Demandes traitées par règles : aucun modèle nécessaire."""
import importlib.util
import time
import uuid
from pathlib import Path

import httpx
import pytest

from assistant_support import ASSISTANT, H

_here = Path(__file__).resolve().parent


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


proposals = _load("replay_proposals", _here / "test_proposals.py")
receipts = _load("replay_receipts", _here / "test_receipts.py")
world, waiting = receipts.world, proposals.waiting          # fixtures réutilisées

INTERNAL, CUSTOMER = f"{ASSISTANT}/v1/assistant", f"{ASSISTANT}/v1/customer-assistant"


def post(url, token, **kw):
    headers = H(token, **kw.pop("headers", {}))
    return httpx.post(url, headers=headers, timeout=60, **kw)


def finished(api, token, message):
    sent = post(f"{api}/chat", token, json={"message": message})
    assert sent.status_code == 202, sent.text
    for _ in range(120):
        task = httpx.get(f"{api}/tasks/{sent.json()['task_id']}", headers=H(token), timeout=30).json()
        if task["state"] in ("done", "failed", "cancelled"):
            return sent.json()["task_id"], task
        time.sleep(1)
    raise AssertionError("tâche non terminée")


def test_the_customer_chat_key_replays_the_same_task(tokens):
    key = {"Idempotency-Key": uuid.uuid4().hex}
    first, second = (post(f"{CUSTOMER}/chat", tokens["customer"], json={"message": "Ouvre mon panier"}, headers=key) for _ in range(2))
    assert first.status_code == 202 and second.json()["task_id"] == first.json()["task_id"]


@pytest.mark.parametrize("api,role,message", [(INTERNAL, "admin", "Affiche les commandes en échec aujourd'hui"), (CUSTOMER, "customer", "Ouvre mon panier")],
                         ids=["personnel", "client"])
def test_cancel_resume_and_ack_cannot_act_twice(tokens, api, role, message):
    token = tokens[role]
    task_id, task = finished(api, token, message)
    resumed = [post(f"{api}/tasks/{task_id}/resume", token).status_code for _ in range(2)]
    assert resumed == [409, 409], "une tâche terminée ne se reprend pas"
    cancelled = [post(f"{api}/tasks/{task_id}/cancel", token).status_code for _ in range(2)]
    assert cancelled[0] == cancelled[1] and cancelled[0] in (200, 409)
    assert httpx.get(f"{api}/tasks/{task_id}", headers=H(token), timeout=30).json()["state"] == task["state"]
    action = task["result"]["actions"][0]["action_id"]
    acks = [post(f"{api}/actions/{action}/ack", token, json={"state": "executed"}).status_code for _ in range(2)]
    assert acks == [200, 409]


def test_a_draft_is_submitted_approved_or_rejected_only_once(tokens, waiting):
    url = proposals.P
    for decision in ("approve", "reject"):
        draft = proposals.create(tokens, "sales").json()
        pid, bound = draft["proposal_id"], {"version": draft["version"], "content_hash": draft["content_hash"]}
        assert [post(f"{url}/{pid}/submit", tokens["sales"]).status_code for _ in range(2)] == [200, 409]
        body = bound if decision == "approve" else {"note": "essai de rejeu"}
        assert [post(f"{url}/{pid}/{decision}", tokens["admin"], json=body).status_code for _ in range(2)] == [200, 409], decision


def test_receipt_revalidation_line_rejection_and_cancellation_never_move_stock(tokens, world):
    admin, reference = tokens["admin"], receipts.ref()
    line = f"A1;{world['sku']};{world['wcode']};3;piece;;;fournisseur"
    sent = receipts.upload(admin, "csv", receipts.csv(reference, line))
    assert sent.status_code in (200, 201), sent.text
    batch = f"{receipts.RC}/{sent.json()['id']}"
    before = receipts.stock_of(admin, world["pid"], world["wid"])
    assert [post(f"{batch}/revalidate", admin).status_code for _ in range(2)] == [200, 200]
    assert [post(f"{batch}/lines/A1/reject", admin, json={"reason": "essai de rejeu"}).status_code for _ in range(2)] == [200, 200]
    done = [post(f"{batch}/cancel", admin) for _ in range(2)]
    assert [r.status_code for r in done] == [200, 200] and done[1].json()["state"] == "cancelled"
    assert receipts.stock_of(admin, world["pid"], world["wid"]) == before


def test_probing_twice_only_tests_the_provider_again(tokens):
    """Fournisseur non configuré : refus identique, aucune écriture métier. La route locale dépréciée et sa remplaçante répondent pareil."""
    admin = tokens["admin"]
    assert [post(f"{INTERNAL}/providers/openrouter/probe", admin).status_code for _ in range(2)] == [409, 409]
    assert [post(f"{INTERNAL}/{path}", admin).status_code for path in ("local/probe", "providers/local/probe")] == [202, 202]
