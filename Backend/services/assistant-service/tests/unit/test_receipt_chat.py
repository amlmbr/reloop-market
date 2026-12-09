"""Liste de réception collée dans la conversation du personnel : lue par le code, jamais par le modèle ; extraction et validation seulement ; droits revérifiés."""
import asyncio
from pathlib import Path

from app.clients.providers.base import ChatResult
from app.core.config import Settings
from app.services import receipt_intent as RI
from app.services import receipts as R
from app.services.agent import Agent, User
from app.services.docs import Corpus
from app.services.router import ProviderRouter
from app.services.tools import ToolContext, build_registry, execute
from conftest import MemoryRepo
from stock_fake import StockFake

CORPUS = Corpus(Path(__file__).resolve().parents[2] / "corpus")
SETTINGS = Settings()
CSV = """Voici la réception du jour :
```csv
receipt_ref;line_ref;sku;warehouse;quantity;unit;serial_number;qc_state;origin
BR-CHAT-001;A1;RL-PUMP-001;WH-PARIS;5;unité;;PASSED;Fournisseur X
BR-CHAT-001;A2;RL-FILTER-002;WH-LYON;2;kg;;PASSED;Fournisseur X
```"""


def run(c):
    return asyncio.run(c)


class NoModel:
    """Routeur qui échoue s'il est appelé : prouve que la liste est traitée par règles, sans modèle."""

    async def chat(self, *a, **k):
        raise AssertionError("le modèle ne devrait pas être appelé pour une liste de réception")


async def ask(repo, stock, sub, roles, text, token="T-ADMIN"):
    ag = Agent(router=NoModel(), registry=build_registry(), repo=repo, corpus=CORPUS, gateway=stock, settings=SETTINGS, pre_hook=RI.staff_pre_hook)
    cid = await repo.create_conversation(sub, "t")
    await repo.add_message(cid, "user", text)
    tid = await repo.create_task(cid, sub)
    return await ag.run(tid, cid, User(sub=sub, username=sub, roles=frozenset(roles), token=token))


def test_the_receipt_block_is_recognised_in_csv_json_and_ignored_in_ordinary_messages():
    assert RI.extract_receipt_block(CSV)[0] == "csv"
    assert RI.extract_receipt_block('{"receipt_ref":"BR-9","lines":[{"sku":"A","warehouse":"1","quantity":2}]}')[0] == "json"
    assert RI.extract_receipt_block("Combien de commandes aujourd'hui ?") is None
    assert RI.extract_receipt_block("sku,quantity\nA,2") is None                                 # un en-tête à une seule colonne séparée ne suffit pas
    assert RI.extract_receipt_block("```\nbonjour; le; monde\n```") is None


def test_a_pasted_list_is_extracted_and_validated_without_the_model_and_nothing_is_written():
    repo, stock = MemoryRepo(), StockFake()
    out = run(ask(repo, stock, "u1", {"admin"}, CSV))
    assert out["mode"] == "deterministic" and out["receipt"]["balance"]["lines"] == 2 and out["receipt"]["balance"]["accepted"] == 1 and out["receipt"]["balance"]["pending"] == 1
    assert "BR-CHAT-001" in out["text"] and "non convertible" in out["text"] and "Rien n'est encore écrit dans le stock" in out["text"]
    assert stock.post_calls == [] and stock.on_hand == {}                                          # aucune écriture depuis la conversation, même avec une politique automatique
    assert any(a["route_id"] == "receipts" for a in out["actions"])


def test_even_with_an_automatic_policy_a_conversation_never_applies_the_list():
    repo, stock = MemoryRepo(), StockFake()
    repo._rc()["policy"].update({"auto_apply_enabled": True, "allowed_warehouses": [1, 2], "allowed_formats": ["csv"]})
    out = run(ask(repo, stock, "u1", {"admin"}, CSV))
    assert stock.post_calls == [] and out["receipt"]["balance"]["applied"] == 0


def test_a_role_without_stock_write_rights_gets_a_refusal_and_nothing_is_read_or_written():
    repo, stock = MemoryRepo(), StockFake()
    out = run(ask(repo, stock, "u2", {"sales"}, CSV, token="T-SALES"))
    assert "pas le droit" in out["text"] and stock.reads == [] and repo._rc()["batches"] == {}


def test_the_status_tool_is_read_only_and_limited_to_stock_roles():
    repo, stock = MemoryRepo(), StockFake()
    from app.security.dependencies import Caller
    from app.services.receipt_service import ReceiptService
    run(ReceiptService(repo, stock).ingest(Caller("u1", "admin.demo", frozenset({"admin"}), "T-ADMIN"), "csv", RI.extract_receipt_block(CSV)[1], None, None, review_only=True))
    reg = build_registry()
    ctx = lambda roles: ToolContext(sub="u1", username="x", roles=frozenset(roles), token="T", gateway=stock, corpus=CORPUS, repo=repo, conversation_id="c", task_id="t", settings=SETTINGS)
    st, out, _ = run(execute(ctx({"logistics"}), reg["get_receipt_status"], {"receipt_ref": "BR-CHAT-001"}))
    assert st == "ok" and out.data["balance"]["lines"] == 2 and out.data["problem_lines"][0]["line_ref"] == "A2"
    assert run(execute(ctx({"sales"}), reg["get_receipt_status"], {"receipt_ref": "BR-CHAT-001"}))[0] == "denied"
    assert run(execute(ctx({"admin"}), reg["get_receipt_status"], {"receipt_ref": "INCONNU-1"}))[0] == "error"
    assert stock.post_calls == []
