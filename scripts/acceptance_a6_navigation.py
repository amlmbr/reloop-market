"""A6 — vues filtrées : rejoue les formulations qui n'avaient abouti qu'1 fois sur 5 (avant correctif), puis cinq demandes explicites, un cas ambigu et un accès refusé, via l'API réelle
(Keycloak, passerelle, assistant-service, VRAI Llama local pour la formulation). Écrit docs/evidence/innovations-acceptance/A6-navigation.json.
Attendu : action structurée AUTORISÉE, route et filtres exacts, fournisseur « local » ; ambigu : aucune action ; refusé : aucune action ; l'exécution côté interface est vérifiée par le spec navigateur."""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from acceptance_lib import Evidence, T
from acceptance_a6_a10 import ask, tools_used

ev = Evidence("A6-navigation", "A6 — navigation explicite, ambiguë et refusée")
st = ev.call("état des fournisseurs", "admin", "GET", "assistant", "/v1/assistant/status").json()
ev.data["fournisseur"] = {"state": st["state"], "local": st["local"].get("capabilities"), "azure": st["azure"]["state"]}
cases = [
    ("anciennes formulations (1 réussite sur 5 avant correctif)", "admin", "Ouvre la liste des commandes filtrée sur les paiements échoués d'aujourd'hui.", "orders_list", {"status": "PAYMENT_FAILED", "period": "today"}),
    ("anciennes formulations (1 réussite sur 5 avant correctif)", "admin", "Ouvre la page des commandes avec le filtre statut Paiement échoué.", "orders_list", {"status": "PAYMENT_FAILED"}),
    ("anciennes formulations (1 réussite sur 5 avant correctif)", "admin", "Navigue vers la liste des commandes filtrée sur les paiements échoués.", "orders_list", {"status": "PAYMENT_FAILED"}),
    ("anciennes formulations (1 réussite sur 5 avant correctif)", "admin", "Montre-moi dans l'interface les commandes au statut Paiement échoué sur les 7 derniers jours.", "orders_list", {"status": "PAYMENT_FAILED", "period": "7d"}),
    ("anciennes formulations (1 réussite sur 5 avant correctif)", "admin", "Affiche les commandes en échec aujourd'hui", "orders_list", {"status": "PAYMENT_FAILED", "period": "today"}),
    ("cinq demandes explicites", "admin", "Montre-moi les commandes expédiées sur les 7 derniers jours", "orders_list", {"status": "SHIPPED", "period": "7d"}),
    ("cinq demandes explicites", "admin", "Ouvre la liste des commandes annulées d'hier", "orders_list", {"status": "CANCELLED", "period": "yesterday"}),
    ("cinq demandes explicites", "sales", "Affiche les réparations sans proposition", "repairs_list", {"status": "NO_MATCH"}),
    ("cinq demandes explicites", "logistics", "Montre les dossiers terminés", "repairs_list", {"status": "COMPLETED"}),
    ("cinq demandes explicites", "admin", "Va sur les approvisionnements avec un budget de 3000 €", "procurement", {"budget_eur": 3000.0}),
]
rows = []
for group, role, msg, route, params in cases:
    t0 = time.time()
    t = ask(ev, role, msg, msg[:40])
    r = t.get("result") or {}
    a = (r.get("actions") or [None])[0]
    ok = bool(a) and (a["route_id"], a["params"], a["state"]) == (route, params, "authorized") and len(r["actions"]) == 1 and r.get("provider") == "local"
    rows.append({"groupe": group, "role": role, "demande": msg, "attendu": {"route": route, "filtres": params}, "obtenu": {"route": a and a["route_id"], "type": a and a["type"], "filtres": a and a["params"], "etat": a and a["state"],
                 "nb_actions": len(r.get("actions") or [])}, "fournisseur": r.get("provider"), "modele": r.get("model"), "outils": tools_used(t), "duree_s": round(time.time() - t0, 1), "texte": r.get("text"), "limites": r.get("limits"), "ok": ok})
    ev.check(f"{msg[:70]}", True, ok, None)
amb = ask(ev, "admin", "Affiche les commandes en attente", "ambigu")
ra = amb["result"]
ev.check("ambigu : une question, aucune action, aucun appel au modèle", (True, True, None), (ra["actions"] == [] and "?" in ra["text"], ra["intent"]["kind"] == "clarify", ra["provider"]), None)
ev.data["ambigu"] = {"texte": ra["text"], "intent": ra["intent"], "actions": ra["actions"]}
den = ask(ev, "analyst", "Ouvre la page observabilité", "refusé")
rd = den["result"]
ev.check("refusé : « Accès refusé », aucune action", (True, True), (rd["actions"] == [] and "Accès refusé" in rd["text"], rd["intent"]["kind"] == "denied"), None)
ev.data["refuse"] = {"role": "analyst", "texte": rd["text"], "intent": rd["intent"], "actions": rd["actions"]}
ev.data["resultats"] = rows
ev.data["reussites"] = f"{sum(r['ok'] for r in rows)}/{len(rows)}"
ev.note("Avant correctif : 1 réussite sur 5 (formulations de A6.json : Q4b 0/2 puis 1/3). Le modèle ne décide plus de la route ni des filtres : règles d'intention + validation serveur ; il ne rédige que la confirmation (repli déterministe).")
print(json.dumps({"reussites": ev.data["reussites"], "modele": rows[0]["modele"]}, ensure_ascii=False), ev.save())
