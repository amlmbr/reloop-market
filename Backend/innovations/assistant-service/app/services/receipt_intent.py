"""Liste de réception collée dans la conversation : reconnue PAR RÈGLES, traitée par le code (extraction + validation), jamais relayée au modèle comme argument d'outil.

Le texte de l'utilisateur n'est pas retapé par un modèle (un modèle pourrait altérer une quantité) : le serveur lit le bloc tel quel. Depuis la conversation, SEULES l'extraction et la validation ont lieu
(`review_only`) ; l'exécution exige une action explicite dans l'écran « Réceptions » (ou l'appel d'API), même si une politique d'application automatique existe.
"""
from __future__ import annotations

import json
import re
from typing import Any

from ..exceptions import Conflict, ReceiptError, ToolDenied, ToolError
from . import receipts as R
from .receipt_service import READER_ROLES, WRITER_ROLES, ReceiptService

FENCE = re.compile(r"```(?:[a-zA-Z]*)\n(.*?)```", re.S)


def _looks_csv(block: str) -> bool:
    head = block.strip().splitlines()[0] if block.strip() else ""
    delim = max((";", ",", "\t"), key=head.count)
    cols = {R.CANON.get(R._header(c)) for c in head.split(delim)}
    return head.count(delim) >= 2 and ("quantity" in cols) and bool(cols & {"sku", "product_id"})


def extract_receipt_block(message: str) -> tuple[str, bytes] | None:
    """(format, octets) d'une liste de réception contenue dans le message, ou None. JSON : objet avec `lines` ; CSV : en-tête reconnu (référence produit + quantité)."""
    m = message.strip()
    candidates = [b for b in FENCE.findall(m)] or [m]
    for block in candidates:
        b = block.strip()
        if b.startswith("{") or b.startswith("["):
            try:
                doc = json.loads(b)
            except ValueError:
                continue
            if (isinstance(doc, dict) and isinstance(doc.get("lines"), list)) or (isinstance(doc, list) and doc and isinstance(doc[0], dict)):
                return "json", b.encode("utf-8")
            continue
        lines = b.splitlines()
        for i, ln in enumerate(lines):
            if _looks_csv(ln):
                return "csv", "\n".join(lines[i:]).strip().encode("utf-8")
    return None


def _explain(v: dict[str, Any]) -> str:
    b = v["balance"]
    out = [f"Document {v['receipt_ref']} : {b['lines']} ligne(s) extraite(s) — {b['accepted']} valide(s), {b['pending']} en attente, {b['rejected']} rejetée(s) ou en doublon."]
    for l in v["lines"]:
        if l["status"] in ("pending", "rejected", "duplicate") and len(out) < 7:
            out.append(f"• ligne {l['line_ref']} ({l['status']}) : {l['reason']}")
    q = b["quantities"]
    out.append(f"Quantités calculées par le code : {q['accepted_not_applied']} à appliquer, {q['pending']} en attente, {q['applied']} déjà appliquée(s). Rien n'est encore écrit dans le stock : "
               "ouvrez l'écran Réceptions pour valider l'application.")
    if v.get("replayed"):
        out.insert(0, "Ce document avait déjà été déposé : voici son état actuel, rien n'a été réécrit.")
    return "\n".join(out)


async def staff_pre_hook(agent: Any, st: Any, last_user: str, messages: list) -> dict[str, Any] | None:
    """Reconnaît une liste de réception collée par un membre du personnel. None : laisser le comportement habituel."""
    found = extract_receipt_block(last_user)
    if found is None:
        return None
    fmt, data = found
    base = {"provider": None, "model": None, "route": None, "mode": "deterministic", "state": "done", "intent": {"kind": "receipt_list"}, "tool_outputs": {}}
    limits = ["traitement déterministe : le document est lu par le code, jamais par le modèle ; extraction et validation seulement, aucune écriture de stock depuis la conversation"]
    await agent._step(st.task_id, "intent", "liste de réception reconnue par règles")
    if not (set(st.user.roles) & WRITER_ROLES):
        await agent.repo.log_tool_call(st.task_id, st.conversation_id, "receipt_import", {}, "denied", None, "rôle sans droit d'écriture de stock", 0)
        return {**base, "text": "Vous n'avez pas le droit d'enregistrer une réception de stock (réservé à l'administration et à la logistique). Je n'ai rien lu ni écrit.", "sources": [], "actions": [], "limits": limits + ["droit insuffisant"]}
    from ..security.dependencies import Caller
    caller = Caller(st.ctx.sub, st.ctx.username, frozenset(st.ctx.roles), st.ctx.token)
    try:
        v = await ReceiptService(agent.repo, agent.gateway).ingest(caller, fmt, data, None, "conversation", review_only=True, correlation_id=st.task_id)
    except ReceiptError as e:
        await agent.repo.log_tool_call(st.task_id, st.conversation_id, "receipt_import", {"format": fmt}, "error", None, e.code, 0)
        return {**base, "text": f"Je n'ai pas pu traiter ce document : {e.message}. Aucune ligne n'a été enregistrée.", "sources": [], "actions": [], "limits": limits + [f"erreur {e.code}"]}
    except Conflict as e:
        return {**base, "text": f"Document refusé : {e.message}", "sources": [], "actions": [], "limits": limits + [e.code]}
    await agent.repo.log_tool_call(st.task_id, st.conversation_id, "receipt_import", {"format": fmt, "receipt_ref": v["receipt_ref"]}, "ok", {"api": "assistant.receipts"}, f"{v['balance']['lines']} ligne(s)", 0)
    st.sources.append({"tool": "receipt_import", "api": "assistant.receipts", "filters": {"receipt_ref": v["receipt_ref"]}, "fetched_at": v.get("created_at") or ""})
    await agent._call_tool(st, "rcpt-0", "propose_ui_action", {"type": "open_detail", "route_id": "receipts", "params": {"batch_id": v["id"]}})
    actions = await agent.repo.actions_for_task(st.task_id)
    if v["validation"]["state"] != "done":
        limits.append(f"validation indisponible ({v['validation'].get('code')}) : lignes extraites, non validées")
    needs_validation = v["balance"]["by_status"].get("valid", 0) > 0
    return {**base, "state": "awaiting_approval" if needs_validation else "done", "text": _explain(v), "sources": st.sources, "actions": actions, "limits": limits,
            "receipt": {"id": v["id"], "state": v["state"], "balance": v["balance"]}}


async def get_receipt_status(ctx: Any, a: dict) -> Any:
    """Outil de LECTURE : état et bilan d'un lot de réception (par référence de document) pour répondre « où en est la réception X ? »."""
    from .tools import ToolOutput, _src
    if not (set(ctx.roles) & READER_ROLES):
        raise ToolDenied(403, "accès refusé : réceptions réservées à l'administration, à la logistique et à l'analyse")
    ref = a["receipt_ref"].strip()
    rows = [r for r in await ctx.repo.list_receipts(100) if r["receipt_ref"] == ref]
    if not rows:
        raise ToolError(f"aucun lot de réception « {ref} »")
    v = await ReceiptService(ctx.repo, ctx.gateway).view(rows[0]["id"])
    data = {"id": v["id"], "receipt_ref": v["receipt_ref"], "state": v["state"], "mode": v["mode"], "balance": v["balance"],
            "problem_lines": [{"line_ref": l["line_ref"], "status": l["status"], "reason": l["reason"]} for l in v["lines"] if l["status"] in ("pending", "rejected", "duplicate", "failed")][:20]}
    return ToolOutput(data, _src("assistant.receipts", {"receipt_ref": ref}, ctx.now()), f"lot {ref} : {v['state']}, {v['balance']['applied']}/{v['balance']['lines']} ligne(s) appliquée(s)")
