"""Complément A6 : variantes de formulation pour « ouvrir une liste filtrée » (le modèle local n'est pas déterministe). Ajoute `Q4b_variantes` à docs/evidence/innovations-acceptance/A6.json."""
import json, sys
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from acceptance_lib import OUT, Evidence
from acceptance_a6_a10 import ask, tools_used

ev = Evidence("A6x", "variantes Q4b")
phr = ["Ouvre la page des commandes avec le filtre statut Paiement échoué.",
       "Navigue vers la liste des commandes filtrée sur les paiements échoués.",
       "Montre-moi dans l'interface les commandes au statut Paiement échoué sur les 7 derniers jours."]
res = []
for p in phr:
    t = ask(ev, "admin", p, p[:40])
    r = t.get("result") or {}
    acts = r.get("actions", [])
    res.append({"phrase": p, "outils": tools_used(t), "actions": [{"route_id": a.get("route_id"), "state": a.get("state"), "params": a.get("params"), "type": a.get("type")} for a in acts], "texte": (r.get("text") or "")[:240]})
    print(res[-1]["outils"], [a["route_id"] for a in res[-1]["actions"]], flush=True)
doc = json.loads((OUT / "A6.json").read_text(encoding="utf-8"))
doc["data"]["Q4b_variantes"] = res
ok = [x for x in res if any(a["route_id"] == "orders_list" and a["state"] == "authorized" for a in x["actions"])]
doc["notes"].append(f"Q4b : {len(ok)}/{len(phr)} formulations supplémentaires ont produit une action orders_list autorisée (en plus des 2 essais initiaux qui ont échoué).")
(OUT / "A6.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
print(len(ok), "/", len(phr))
