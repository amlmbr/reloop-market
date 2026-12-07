"""Recette fonctionnelle des innovations A1–A10 de ReLoop Market : point d'entrée.

Usage (pile Docker démarrée, profil core ; Ollama sur l'hôte pour A6) :
    .venv/Scripts/python scripts/acceptance_innovations.py                # tout : A1…A10 puis le parcours transversal
    .venv/Scripts/python scripts/acceptance_innovations.py A3 A5 T        # une sélection
Sortie : docs/evidence/innovations-acceptance/<ID>.json (appels HTTP expurgés + contrôles attendu/observé) et summary.json.
Aucune modification du code applicatif ; données de test isolées (modèles « Machine ACC… », produits RL-TST-ACC-*) ; achats/paiements/envois SIMULÉS.
"""
from __future__ import annotations

import json
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import acceptance_a1_a5 as p1  # noqa: E402
import acceptance_a6_a10 as p2  # noqa: E402
from acceptance_lib import REGISTRY, OUT, RUN, T, Evidence, certified_unit, cleanup, create_repair, get_repair, make_product, model, wait_until  # noqa: E402


def transversal() -> Evidence:
    ev = Evidence("T", "Parcours transversal d'un seul dossier multi-pièces : demande → proposition → assistant → plan multi → brouillon avec le moteur → validation simulée")
    steps: list[dict] = []
    PL = "/v1/repairs/recommendations/purchases"

    def step(name: str, expected, obtained, ok: bool, ident: str, tests: str):
        steps.append({"etape": name, "lignes_attendues": expected, "lignes_obtenues": obtained, "resultat": "OK" if ok else "ÉCART", "identifiant_de_preuve": ident, "tests_executes": tests})
        ev.check(f"étape « {name} »", True, ok, None)

    mdl = model("T")
    pump = make_product(ev, "T Pompe", 14000, [(mdl, True)])
    motor = make_product(ev, "T Moteur", 22000, [(mdl, True)], "MOTOR")
    # 1. demande multi-pièces
    r = create_repair(ev, "customer", mdl, symptom="Parcours transversal : pompe HS et moteur à remplacer", category="PUMP", additional_categories=["MOTOR"], budget_cents=80000)
    d = r.json()
    rid = d["id"]
    step("1. demande multi-pièces", {"statut": "NO_MATCH", "principale": "PUMP", "complementaires": ["MOTOR"]}, {"http": r.status_code, "statut": d["status"], "principale": d.get("category"), "complementaires": d.get("additional_categories")},
         r.status_code == 201 and d["status"] == "NO_MATCH" and d.get("additional_categories") == ["MOTOR"], f"repair_id={rid}", "A1 (45 contrôles API), test_multipart.py (saisie, 422, contrainte SQL)")
    # 2. contrôle de la pompe, 3. proposition
    t0 = time.time()
    u = certified_unit(ev, pump, "A")
    hit, _ = wait_until(lambda: (lambda s: s if s["status"] == "MATCHED" else None)(get_repair(ev, "customer", rid, "attente du rapprochement automatique").json()), 150, 5)
    delay = round(time.time() - t0, 1)
    props = [(p["product_id"], p["match_type"], p["score"], p["status"]) for p in (hit or {}).get("proposals", [])]
    step("2. contrôle de la pompe", {"statut": "IN_STOCK", "grade": "A"}, {"statut": u["status"], "grade": u["grade"]}, u.get("status") == "IN_STOCK", f"unit_id={u['id']} série={u['serial_number']}", "A2 (27 contrôles), test_units.py")
    step("3. proposition (pièce principale seule)", [(pump, "EXACT", 100, "PROPOSED")], props, props == [(pump, "EXACT", 100, "PROPOSED")], f"proposal_id={hit['proposals'][0]['id'] if hit else '-'} ; MATCHED en {delay} s", "A3 (21 contrôles), test_repairs.py")
    # 4. assistant : lecture du dossier et de son approvisionnement
    q1 = p2.ask(ev, "admin", f"Quel est le statut du dossier {rid[:8]} ? Donne les pièces demandées.", "T4a consultation du dossier")
    r1 = q1.get("result") or {}
    g = (r1.get("tool_outputs") or {}).get("get_repair") or (r1.get("tool_outputs") or {}).get("get_repair_procurement") or {}
    q2 = p2.ask(ev, "admin", f"Pour le dossier {rid[:8]}, quelles pièces sont déjà couvertes par le stock, quels achats sont proposés et où en est le brouillon ?", "T4b approvisionnement du dossier")
    r2 = q2.get("result") or {}
    pr = (r2.get("tool_outputs") or {}).get("get_repair_procurement") or {}
    got_parts = [(x["role"], x["category"], x["coverage"]) for x in pr.get("parts", [])]
    exp_parts = [("principale", "PUMP", "STOCK"), ("complémentaire", "MOTOR", "PURCHASE")]
    step("4. consultation par l'assistant", {"get_repair": {"principale": "PUMP", "complementaires": ["MOTOR"]}, "approvisionnement": exp_parts, "brouillons": []},
         {"get_repair": {"principale": g.get("main_part_category"), "complementaires": g.get("additional_categories")}, "approvisionnement": got_parts, "brouillons": pr.get("drafts"), "fournisseur": r2.get("provider"), "modele": r2.get("model"),
          "outils": [p2.tools_used(q1), p2.tools_used(q2)], "texte": r2.get("text")},
         g.get("main_part_category") == "PUMP" and g.get("additional_categories") == ["MOTOR"] and got_parts == exp_parts and r2.get("provider") == "local",
         f"task_id={q1.get('_task_id')} puis {q2.get('_task_id')}", "test_procurement_and_navigation.py (Llama réel), test_multipart_procurement.py (outils)")
    # 5. plan multi
    single = ev.call("plan single", "admin", "GET", "repairs", PL, params={"budget_cents": 20_000_000, "parts": "single"}).json()
    multi = ev.call("plan multi", "admin", "GET", "repairs", PL, params={"budget_cents": 20_000_000, "parts": "multi"}).json()
    mine = lambda p: sorted((l["product_id"], l["quantity"], l["unit_cost_cents"]) for l in p["lines"] if any(c["demand_id"] == rid for c in l["covers"]))
    dos = next((x for x in multi["dossiers"] if x["demand_id"] == rid), {"parts": [], "status": None})
    cov = [(x["category"], x["coverage"]) for x in dos["parts"]]
    step("5. plan d'achats multi-pièces", {"achats": [(motor, 1, 22000)], "couverture": [("PUMP", "STOCK"), ("MOTOR", "PURCHASE")], "dossier": "FUNDED"}, {"achats": mine(multi), "couverture": cov, "dossier": dos["status"], "single_achats": mine(single)},
         mine(multi) == [(motor, 1, 22000)] and cov == [("PUMP", "STOCK"), ("MOTOR", "PURCHASE")] and dos["status"] == "FUNDED", f"GET {PL}?parts=multi (dossier {rid[:8]})", "A5 (24 contrôles), test_multipart.py (coverage STOCK/PURCHASE)")
    # 6. brouillon avec le moteur, soumis
    key = f"acct-{RUN}-{uuid.uuid4().hex[:8]}"
    c = ev.call("brouillon multi (commercial, 50 000 €)", "sales", "POST", "assistant", "/v1/assistant/proposals", json_body={"budget_eur": 50000, "parts": "multi"}, key=key)
    pid = c.json().get("proposal_id")
    det = ev.call("détail du brouillon", "admin", "GET", "assistant", f"/v1/assistant/proposals/{pid}").json()
    lines = sorted((l["product_id"], l["quantity"], l["unit_cost_cents"]) for l in det["content"]["lines"] if rid in l["demands"])
    cv = next((x for x in det["content"]["coverage"] if x["demand_id"] == rid), {"parts": []})
    sub = ev.call("soumission à validation", "sales", "POST", "assistant", f"/v1/assistant/proposals/{pid}/submit")
    cvr = [(x["category"], x["coverage"]) for x in cv["parts"]]
    step("6. brouillon avec le moteur, soumis", {"lignes_du_dossier": [(motor, 1, 22000)], "couverture": [("PUMP", "STOCK"), ("MOTOR", "PURCHASE")], "statut": "PENDING_APPROVAL", "pompe_en_ligne_d_achat": False},
         {"lignes_du_dossier": lines, "couverture": cvr, "statut": sub.json().get("status"), "pompe_en_ligne_d_achat": any(l[0] == pump for l in lines), "total_cents": det["content"]["total_cents"], "mode": det["content"].get("parts_mode")},
         lines == [(motor, 1, 22000)] and cvr == [("PUMP", "STOCK"), ("MOTOR", "PURCHASE")] and sub.json().get("status") == "PENDING_APPROVAL", f"proposal_id={pid}", "test_multipart_proposals.py (7 tests pile réelle), test_multipart_procurement.py (16 unitaires)")
    ev.data["brouillon_lignes_du_dossier"] = lines
    # 6b. l'assistant voit le brouillon soumis
    q3 = p2.ask(ev, "admin", f"Pour le dossier {rid[:8]}, quelles pièces sont déjà couvertes par le stock, quels achats sont proposés et où en est le brouillon ?", "T6b brouillon vu par l'assistant")
    r3 = q3.get("result") or {}
    dr = [(x["proposal_id"], x["status"], x["mode"]) for x in ((r3.get("tool_outputs") or {}).get("get_repair_procurement") or {}).get("drafts", [])]
    step("6b. brouillon soumis, vu par l'assistant", [(pid, "PENDING_APPROVAL", "multi")], dr, (pid, "PENDING_APPROVAL", "multi") in dr and r3.get("provider") == "local", f"task_id={q3.get('_task_id')}", "test_procurement_and_navigation.py")
    ev.data["assistant_texte_4b"], ev.data["assistant_texte_6b"] = r2.get("text"), r3.get("text")
    # 7. validation simulée
    body = {"version": det["version"], "content_hash": det["content_hash"]}
    refused = ev.call("approbation par le créateur", "sales", "POST", "assistant", f"/v1/assistant/proposals/{pid}/approve", json_body=body)
    ap = ev.call("approbation par l'administrateur", "admin", "POST", "assistant", f"/v1/assistant/proposals/{pid}/approve", json_body=body)
    ex = f"exe-{uuid.uuid4().hex}"
    e1 = ev.call("exécution simulée", "admin", "POST", "assistant", f"/v1/assistant/proposals/{pid}/execute", key=ex)
    e2 = ev.call("rejeu de l'exécution", "admin", "POST", "assistant", f"/v1/assistant/proposals/{pid}/execute", key=ex)
    jr = [e["event_type"] for e in ev.call("journal", "admin", "GET", "assistant", f"/v1/assistant/proposals/{pid}").json()["events"]]
    step("7. validation simulée", {"createur": 403, "approbation": "APPROVED", "execution": "COMPLETED", "rejeu": "Idempotent-Replay", "journal": ["created", "submitted", "approved", "executing", "completed"]},
         {"createur": refused.status_code, "approbation": ap.json().get("status"), "execution": e1.json().get("status"), "rejeu": e2.headers.get("Idempotent-Replay"), "journal": jr, "note": e1.json().get("note")},
         refused.status_code == 403 and ap.json().get("status") == "APPROVED" and e1.json().get("status") == "COMPLETED" and e2.headers.get("Idempotent-Replay") == "true" and jr == ["created", "submitted", "approved", "executing", "completed"],
         f"proposal_id={pid} ; execution_ref={e1.json().get('execution_ref') or e1.json().get('ref')}", "A9 (29 contrôles), test_multipart_proposals.py")
    ev.data["etapes"] = steps
    ev.note("Parcours rejoué APRÈS correction : le moteur complémentaire arrive jusqu'au brouillon soumis (ligne, quantité, coût), la pompe en stock reste identifiable sans devenir un achat, l'assistant voit pièces, achats et brouillon. Avant correction : brouillon sans ligne pour ce dossier (voir a5-a9-link-before.json).")
    return ev


PHASES = {"A1": p1.a1, "A2": p1.a2, "A3": p1.a3, "A4": p1.a4, "A5": p1.a5, "A6": p2.a6, "A7": p2.a7, "A8": p2.a8, "A9": p2.a9, "A10": p2.a10, "T": transversal}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    wanted = [a.upper() for a in sys.argv[1:] if not a.startswith("--")] or list(PHASES)
    summary = {"run": RUN, "phases": []}
    last = None
    for name in wanted:
        t0 = time.time()
        print(f"== {name} …", flush=True)
        start = len(REGISTRY)
        try:
            ev = PHASES[name]()
        except Exception:  # noqa: BLE001 : une phase en échec ne doit pas empêcher les autres ; les preuves déjà recueillies sont conservées
            import traceback
            ev = REGISTRY[start] if len(REGISTRY) > start else Evidence(name, f"ERREUR D'EXÉCUTION du script de recette pour {name}")
            ev.check("exécution du scénario sans exception (erreur du SCRIPT de recette, à corriger)", True, False, None)
            ev.note("exception : " + traceback.format_exc()[-1500:])
        res = ev.save()
        res["seconds"] = round(time.time() - t0, 1)
        summary["phases"].append(res)
        print(f"   {res['checks_ok']}/{res['checks_total']} contrôles OK en {res['seconds']} s" + (f" ; écarts : {res['failed']}" if res["failed"] else ""), flush=True)
        last = ev
    if "--no-cleanup" not in sys.argv:
        ev = Evidence("cleanup", "Nettoyage des dossiers de recette")
        summary["cleanup"] = cleanup(ev)
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
