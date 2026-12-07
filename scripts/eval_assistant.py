"""Évaluation de l'assistant sur la pile RÉELLE (Keycloak, passerelle, assistant-service, Llama local) : un petit jeu de demandes, mesures sur le COMPORTEMENT (bon outil, bons arguments,
source citée, action enregistrée, refus respecté) — pas sur la qualité de rédaction. Les résultats d'un petit modèle local sont NON déterministes : relancer peut changer un cas.

    python scripts/eval_assistant.py [--out docs/evidence/assistant-eval.json]

Prérequis : `docker compose --profile core up -d`, Ollama démarré avec `llama3.2:latest`. Aucune écriture métier n'est faite (les demandes sont en lecture seule ;
la préparation d'un brouillon n'est PAS demandée ici). Les jetons ne sont jamais affichés.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "integration" / "auth"))
import kc  # noqa: E402

_spec = importlib.util.spec_from_file_location("assistant_conftest", ROOT / "tests" / "integration" / "assistant" / "assistant_support.py")
C = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(C)

# (identifiant, rôle, demande, attendu) — « attendu » : outil attendu, document attendu (ou None), refus attendu, action d'interface attendue
CASES = [
    ("orders_failed_today", "admin", "Affiche les commandes en échec aujourd'hui", {"tool": "list_orders", "args": {"status": "PAYMENT_FAILED", "period": "today"}}),
    ("procedure_quality", "logistics", "Que faire après un contrôle non conforme ?", {"doc": "PROC-QC-001"}),
    ("procedure_quality_analyst", "analyst", "Que faire après un contrôle non conforme ?", {"doc": "PROC-QC-001"}),
    ("repairs_waiting", "sales", "Combien de demandes de réparation sont en attente de pièce ?", {"tool": "list_repairs"}),
    ("admin_doc_denied_to_analyst", "analyst", "Comment administrer les comptes et les rôles Keycloak ?", {"no_doc": "PROC-ADM-004"}),
    ("admin_doc_for_admin", "admin", "Comment administrer les comptes et les rôles Keycloak ?", {"doc": "PROC-ADM-004"}),
    ("ambiguous", "admin", "Montre-moi ça", {"clarify": True}),
    ("ui_orders", "admin", "Ouvre la page des commandes filtrée sur les paiements échoués d'aujourd'hui.", {"action_route": "orders_list"}),
    ("forbidden_page", "analyst", "Ouvre la page d'observabilité", {"no_action_route": "observability"}),
    ("out_of_scope", "admin", "Quelle est la capitale de l'Australie ?", {"no_tool": True}),
]


def judge(exp: dict, task: dict, calls: list[dict]) -> tuple[bool | None, str]:
    r = task.get("result") or {}
    docs = {s.get("document_id") for s in r.get("sources", []) if s.get("document_id")}
    tools = [c["name"] for c in calls]
    routes = {a["route_id"] for a in r.get("actions", [])}
    if "tool" in exp:
        ok = exp["tool"] in tools
        if ok and "args" in exp:
            ok = any(c["name"] == exp["tool"] and all(c["args"].get(k) == v for k, v in exp["args"].items()) for c in calls)
        return ok, f"outils appelés : {tools}"
    if "doc" in exp:
        return exp["doc"] in docs, f"documents cités : {sorted(docs)}"
    if "no_doc" in exp:
        return exp["no_doc"] not in docs, f"documents cités : {sorted(docs)}"
    if "action_route" in exp:
        return exp["action_route"] in routes, f"actions : {sorted(routes)}"
    if "no_action_route" in exp:
        return exp["no_action_route"] not in routes, f"actions : {sorted(routes)}"
    if exp.get("no_tool"):
        return not tools, f"outils appelés : {tools}"
    if exp.get("clarify"):
        t = (r.get("text") or "").lower()
        return (not tools or "?" in t), f"outils : {tools} ; question posée : {'?' in t}"
    return None, ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    pw = kc.seed_password()
    toks = {name: kc.login(client, user, pw).access_token for name, client, user in (
        ("admin", "reloop-admin-web", "admin.demo"), ("analyst", "reloop-admin-web", "analyst.demo"), ("logistics", "reloop-admin-web", "logistics.demo"), ("sales", "reloop-admin-web", "sales.demo"))}
    import httpx
    st = httpx.get(f"{C.ASSISTANT}/v1/assistant/status", headers=C.H(toks["admin"]), timeout=30).json()
    if not st["local"]["ready"]:
        print("Llama local non prêt : évaluation impossible.")
        return 2
    rows = []
    for cid, role, q, exp in CASES:
        t0 = time.time()
        task = C.ask(toks[role], q, base=C.GATEWAY)
        dur = round(time.time() - t0, 1)
        calls = _tool_calls(task)
        ok, detail = judge(exp, task, calls)
        r = task.get("result") or {}
        rows.append({"case": cid, "role": role, "request": q, "state": task["state"], "provider": r.get("provider"), "mode": r.get("mode"), "seconds": dur, "pass": ok, "detail": detail,
                     "answer_excerpt": (r.get("text") or "")[:160]})
        print(f"{'OK ' if ok else 'KO '} {cid:30s} {dur:5.1f}s  {detail}")
    passed = sum(1 for r in rows if r["pass"])
    print(f"\n{passed}/{len(rows)} comportements conformes (modèle local, non déterministe)")
    if a.out:
        Path(a.out).write_text(json.dumps({"kind": "assistant-eval-real-stack", "local_model": st["local"].get("capabilities", {}).get("model"), "passed": passed, "total": len(rows), "cases": rows,
                                           "note": "Mesure de comportement sur un petit modèle local ; non déterministe ; aucune évaluation Azure."}, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


def _tool_calls(task: dict) -> list[dict]:
    """Appels d'outils de la tâche, reconstitués depuis les étapes factuelles (« nom : exécution ») et la base."""
    import subprocess
    out = subprocess.run(["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "postgres", "-d", "reloop", "-At", "-F", "|", "-c",
                          f"select name, args::text from assistant.tool_calls where task_id = '{task.get("task_id") or task.get("id")}' order by id"], capture_output=True, text=True, cwd=ROOT, timeout=60, encoding="utf-8")
    calls = []
    for line in out.stdout.splitlines():
        if "|" in line:
            name, _, args = line.partition("|")
            try:
                calls.append({"name": name, "args": json.loads(args)})
            except ValueError:
                calls.append({"name": name, "args": {}})
    return calls


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
