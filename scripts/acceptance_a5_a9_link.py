"""Lien A5 -> A9 : un dossier « pièce principale + moteur complémentaire » est-il repris INTÉGRALEMENT par le brouillon d'achat ?
Usage : acceptance_a5_a9_link.py before|after   -> docs/evidence/innovations-acceptance/a5-a9-link-<label>.json
Étapes tracées pour localiser la perte : (1) plan single, (2) plan multi, (3) canonisation locale du plan multi (fonction pure du service), (4) brouillon créé par l'API
(mode par défaut, puis mode multi s'il existe), (5) cycle submit / approve / execute SIMULÉ, (6) coût.
Deux situations : « sans stock » (les deux pièces à acheter) et « pompe en stock » (seul le moteur est à acheter ; la pompe doit rester identifiable sans devenir une ligne)."""
import json, sys, uuid
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Backend" / "innovations" / "assistant-service"))
from acceptance_lib import OUT, RUN, T, Evidence, certified_unit, create_repair, make_product, model, cleanup
from app.services import proposals as P

label = sys.argv[1] if len(sys.argv) > 1 else "after"
ev = Evidence(f"a5-a9-link-{label}", f"Lien A5 -> A9 ({label})")
PLAN = "/v1/repairs/recommendations/purchases"
PRO = "/v1/assistant/proposals"


def plan(parts, budget=20_000_000):
    return ev.call(f"plan d'achats parts={parts}", "admin", "GET", "repairs", PLAN, params={"budget_cents": budget, "parts": parts}).json()


def lines_of(p, rid):
    return sorted((l["product_id"], l["quantity"], l["unit_cost_cents"]) for l in p["lines"] if any(c["demand_id"] == rid for c in l["covers"]))


results = {}
for case in ("sans_stock", "pompe_en_stock"):
    mdl = model(f"LINK-{case}")
    pump = make_product(ev, f"LINK Pompe {case}", 15000, [(mdl, True)])
    motor = make_product(ev, f"LINK Moteur {case}", 20000, [(mdl, True)], "MOTOR")
    if case == "pompe_en_stock":
        certified_unit(ev, pump, "A")
    rid = create_repair(ev, "customer", mdl, symptom=f"lien A5-A9 {case}", category="PUMP", additional_categories=["MOTOR"]).json()["id"]
    s, m = plan("single"), plan("multi")
    r = {"dossier": rid, "pump": pump, "motor": motor,
         "1_plan_single_lignes_du_dossier": lines_of(s, rid), "2_plan_multi_lignes_du_dossier": lines_of(m, rid),
         "2_plan_multi_dossier": next((d for d in m["dossiers"] if d["demand_id"] == rid), None),
         "2_plan_multi_servi_par_le_stock": [x for x in m["served_by_current_stock"] if x["demand_id"] == rid]}
    # (3) la fonction de canonisation du brouillon, appliquée au plan multi : elle garde-t-elle le moteur ?
    canon = P.canonical(5_000_000, m["lines"])
    r["3_canonical_du_plan_multi_lignes_du_dossier"] = sorted((l["product_id"], l["quantity"], l["unit_cost_cents"]) for l in canon["lines"] if rid in l["demands"])
    # (4) brouillon par l'API : mode par défaut, puis mode multi (si le serveur l'accepte)
    key = f"link-{label}-{case}-{uuid.uuid4().hex[:6]}"
    d = ev.call("brouillon (corps historique : budget seul)", "sales", "POST", "assistant", PRO, json_body={"budget_eur": 50000}, key=key + "-d")
    r["4a_brouillon_defaut_http"] = d.status_code
    def mine(pid_):
        det = ev.call("détail du brouillon", "admin", "GET", "assistant", f"{PRO}/{pid_}").json()
        c = det["content"]
        return det, sorted((l["product_id"], l["quantity"], l["unit_cost_cents"]) for l in c["lines"] if rid in l.get("demands", []))
    if d.status_code == 201:
        det, got = mine(d.json()["proposal_id"])
        r["4a_brouillon_defaut_lignes_du_dossier"] = got
        r["4a_brouillon_defaut_cles_contenu"] = sorted(det["content"].keys())
    mm = ev.call("brouillon parts=multi", "sales", "POST", "assistant", PRO, json_body={"budget_eur": 50000, "parts": "multi"}, key=key + "-m")
    r["4b_brouillon_multi_http"] = mm.status_code
    if mm.status_code == 201:
        det, got = mine(mm.json()["proposal_id"])
        r["4b_brouillon_multi_lignes_du_dossier"] = got
        r["4b_brouillon_multi_cles_contenu"] = sorted(det["content"].keys())
        r["4b_brouillon_multi_couverture_du_dossier"] = next((c for c in det["content"].get("coverage", []) if c["demand_id"] == rid), None)
        r["4b_brouillon_multi_deja_couvert"] = [x for x in det["content"].get("already_covered", []) if x.get("demand_id") == rid]
        r["4b_total_cents"] = det["content"]["total_cents"]
        r["4b_total_ligne_somme"] = sum(l["quantity"] * l["unit_cost_cents"] for l in det["content"]["lines"])
        r["4b_proposal_id"] = mm.json()["proposal_id"]
    else:
        r["4b_erreur"] = mm.json()
    # attendu
    expected = [(motor, 1, 20000)] + ([(pump, 1, 15000)] if case == "sans_stock" else [])
    r["attendu_lignes_du_dossier"] = sorted(expected)
    results[case] = r
ev.data["resultats"] = results
for case, r in results.items():
    got = r.get("4b_brouillon_multi_lignes_du_dossier", r.get("4a_brouillon_defaut_lignes_du_dossier"))
    ev.check(f"{case} : le plan multi identifie les lignes attendues", r["attendu_lignes_du_dossier"], r["2_plan_multi_lignes_du_dossier"])
    ev.check(f"{case} : la canonisation locale du plan multi conserve ces lignes (la perte n'est PAS dans la canonisation)", r["attendu_lignes_du_dossier"], r["3_canonical_du_plan_multi_lignes_du_dossier"])
    ev.check(f"{case} : le brouillon obtenu par l'API contient les lignes attendues", r["attendu_lignes_du_dossier"], got)
print(json.dumps({c: {k: v for k, v in r.items() if k[0] in "1234a" and k != "2_plan_multi_dossier"} for c, r in results.items()}, ensure_ascii=False, indent=1, default=str)[:3500])
ev.note(cleanup(ev).__str__())
print(ev.save())
