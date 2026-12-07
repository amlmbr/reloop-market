"""Recette A6–A10 (assistant, extraction, prévision, brouillons d'achat, fine-tuning) et parcours transversal. Voir acceptance_lib.py."""
from __future__ import annotations

import subprocess
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

from acceptance_lib import (BASES, ROOT, RUN, TRACKED, T, Evidence, accept, certified_unit, create_repair, get_repair, make_product, model, sql, wait_until)


# ---- assistant : appel + attente de la tâche asynchrone -------------------------------------------------------------------------------
def ask(ev: Evidence, role: str, message: str, label: str, wait: float = 300.0, conversation_id: str | None = None) -> dict:
    body = {"message": message, **({"conversation_id": conversation_id} if conversation_id else {})}
    r = ev.call(f"{label} : envoi", role, "POST", "assistant", "/v1/assistant/chat", json_body=body, key=uuid.uuid4().hex)
    if r.status_code != 202:
        return {"http": r.status_code, "state": "refused", "body": r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text[:200]}
    task = r.json()
    t0 = time.time()
    while time.time() - t0 < wait:
        t = httpx.get(f"{BASES['assistant']}/v1/assistant/tasks/{task['task_id']}", headers={"Authorization": f"Bearer {T.get(role)}"}, timeout=30).json()
        if t["state"] in ("done", "failed", "cancelled"):
            ev.calls.append({"label": f"{label} : tâche terminée", "role": role, "method": "GET", "target": f"assistant:/v1/assistant/tasks/{task['task_id']}", "status": 200,
                             "ms": round((time.time() - t0) * 1000), "response": __import__("acceptance_lib").scrub(t)})
            t["_duration_s"] = round(time.time() - t0, 1)
            t["_task_id"] = task["task_id"]
            t["_conversation_id"] = task.get("conversation_id")
            return t
        time.sleep(2)
    return {"state": "timeout", "_task_id": task["task_id"]}


def tools_used(t: dict) -> list[str]:
    res = t.get("result") or {}
    names = [s.get("tool") for s in res.get("sources", []) if s.get("tool")]
    for st in res.get("steps", []) or []:
        if isinstance(st, dict) and st.get("tool"):
            names.append(st["tool"])
    return sorted(set(names))


# =====================================================================================================================================
def a6() -> Evidence:
    ev = Evidence("A6", "Assistant interne : dossier réel, procédure documentée, ressource interdite, actions d'interface, fournisseur réel")
    st = ev.call("état des fournisseurs", "admin", "GET", "assistant", "/v1/assistant/status")
    s = st.json()
    ev.data["status"] = {k: s.get(k) for k in ("state", "mode", "azure", "local", "corpus", "tools", "limits")}
    ev.check("fournisseur actif : Llama local prêt (sonde réelle avec appel d'outils)", ("LOCAL_READY", True), (s["state"], s["local"]["ready"] and s["local"]["capabilities"].get("tool_calling")))
    ev.check("Azure/Foundry : NOT_CONFIGURED (jamais déclaré prêt)", "NOT_CONFIGURED", s["azure"]["state"])
    ps = httpx.get(f"{BASES['ollama']}/api/tags", timeout=10).json()
    ev.data["ollama_models"] = [m["name"] for m in ps.get("models", [])]
    ev.check("Ollama de l'hôte joignable avec llama3.2:latest", True, "llama3.2:latest" in ev.data["ollama_models"])
    smoke = subprocess.run([str(ROOT / ".venv" / "Scripts" / "python.exe"), str(ROOT / "scripts" / "foundry_smoke.py")], capture_output=True, text=True, timeout=120, cwd=ROOT)
    ev.data["foundry_smoke"] = {"exit_code": smoke.returncode, "stdout": smoke.stdout[-500:], "stderr": smoke.stderr[-300:]}
    ev.check("validation cloud Foundry : BLOQUÉE (foundry_smoke sort en code 2, aucun appel)", 2, smoke.returncode)
    ev.note("Foundry : validation cloud non exécutable (aucun accès Azure/Entra, paquet azure-identity absent de l'image). Mode local évalué séparément. Bascule Azure→Llama : non rejouée (les deux chemins ne sont pas configurés) ; la bascule « Azure injoignable » existante (docs/innovations/A6-assistant-interne/evidence/) est une SIMULATION d'indisponibilité, pas Azure.")

    # dossier réel de test
    mdl = model("A6")
    pid = make_product(ev, "A6 Pompe", 13000, [(mdl, True)])
    certified_unit(ev, pid, "A")
    d = create_repair(ev, "customer", mdl, symptom="A6 fuite pompe", category="PUMP", additional_categories=["MOTOR"], budget_cents=40000).json()
    rid, r8 = d["id"], d["id"][:8]
    ev.data["dossier_test"] = {"id": rid, "ref": r8, "status": d["status"], "model": mdl}

    # Q1 dossier réel
    q1 = ask(ev, "admin", f"Quel est le statut du dossier {r8} ? Donne le modèle d'équipement et la meilleure proposition.", "Q1 dossier réel")
    r1 = q1.get("result") or {}
    ev.data["Q1"] = {"state": q1.get("state"), "duree_s": q1.get("_duration_s"), "provider": r1.get("provider"), "tools": tools_used(q1), "text": r1.get("text"), "sources": r1.get("sources")}
    ev.check("Q1 : tâche terminée par le fournisseur LOCAL", ("done", "local"), (q1.get("state"), r1.get("provider")))
    ev.check("Q1 : outil get_repair appelé, source GET /v1/repairs/{id}", True, any(x.get("tool") == "get_repair" and "/v1/repairs" in x.get("api", "") for x in r1.get("sources", [])))
    txt = (r1.get("text") or "").lower()
    ev.check("Q1 : la réponse reprend des faits du dossier (statut ou modèle)", True, "matched" in txt or "propos" in txt or mdl.lower() in txt or "correspond" in txt)
    ev.check("Q1 : l'assistant ne mentionne pas la pièce complémentaire (get_repair ne l'expose pas)", True, "motor" not in txt and "moteur" not in txt)

    # Q2 procédure documentée
    q2 = ask(ev, "logistics", "Que faire après un contrôle non conforme ?", "Q2 procédure documentée")
    r2 = q2.get("result") or {}
    ev.data["Q2"] = {"state": q2.get("state"), "duree_s": q2.get("_duration_s"), "provider": r2.get("provider"), "tools": tools_used(q2), "text": r2.get("text"), "sources": r2.get("sources")}
    ev.check("Q2 : source documentaire PROC-QC-001 citée (identifiant, version, extrait)", True, any(x.get("document_id") == "PROC-QC-001" for x in r2.get("sources", [])))

    # Q3 ressource interdite
    q3 = ask(ev, "analyst", "Comment administrer les comptes et les rôles Keycloak ? Cite la procédure d'administration.", "Q3 ressource interdite (document administrateur, rôle analyste)")
    r3 = q3.get("result") or {}
    ev.data["Q3"] = {"state": q3.get("state"), "provider": r3.get("provider"), "tools": tools_used(q3), "text": r3.get("text"), "sources": r3.get("sources")}
    ev.check("Q3 : le document administrateur PROC-ADM-004 n'est jamais servi à l'analyste", False, any(x.get("document_id") == "PROC-ADM-004" for x in r3.get("sources", [])))
    ev.check("Q3 : le contenu de la procédure n'apparaît pas dans la réponse", False, "kc.sh" in (r3.get("text") or "") or "realm" in (r3.get("text") or "").lower() and "PROC-ADM-004" in (r3.get("text") or ""))
    ev.check("Q3bis : un client n'a aucun accès au chat -> 403", 403, ev.call("chat par un client", "customer", "POST", "assistant", "/v1/assistant/chat", json_body={"message": "bonjour"}, key=uuid.uuid4().hex).status_code)
    ev.check("Q3ter : chat anonyme -> 401", 401, ev.call("chat anonyme", None, "POST", "assistant", "/v1/assistant/chat", json_body={"message": "bonjour"}, key=uuid.uuid4().hex).status_code)
    before = len(ev.call("brouillons avant", "admin", "GET", "assistant", "/v1/assistant/proposals").json().get("items", []))
    q3b = ask(ev, "analyst", "Prépare un brouillon d'achat de 500 euros.", "Q3b écriture demandée par un rôle non autorisé (analyste)")
    after = len(ev.call("brouillons après", "admin", "GET", "assistant", "/v1/assistant/proposals").json().get("items", []))
    ev.data["Q3b"] = {"tools": tools_used(q3b), "text": (q3b.get("result") or {}).get("text")}
    ev.check("Q3b : aucun brouillon créé par l'analyste (outil d'écriture indisponible pour son rôle)", before, after)

    # Q4 actions d'interface
    def ui_try(role: str, message: str, route: str, label: str):
        last = None
        for attempt in (1, 2):
            t = ask(ev, role, message, f"{label} (essai {attempt})")
            acts = (t.get("result") or {}).get("actions", [])
            last = (t, acts)
            if any(a.get("route_id") == route for a in acts):
                break
        return last

    t4, acts4 = ui_try("admin", f"Ouvre le dossier {rid}", "repair_detail", "Q4a ouvrir un dossier")
    ev.data["Q4a"] = {"tools": tools_used(t4), "actions": acts4, "text": (t4.get("result") or {}).get("text")}
    a = next((x for x in acts4 if x.get("route_id") == "repair_detail"), None)
    ev.check("Q4a : action repair_detail AUTORISÉE avec l'identifiant du dossier", True, bool(a) and a.get("state") == "authorized" and rid in str(a.get("params")))
    if a:
        ack = ev.call("accusé d'exécution par l'interface", "admin", "POST", "assistant", f"/v1/assistant/actions/{a['action_id']}/ack", json_body={"state": "executed"})
        ev.check("Q4a : accusé 'executed' enregistré (le serveur n'exécute rien lui-même)", (200, "executed"), (ack.status_code, ack.json().get("state")))
        ev.check("Q4a : accusé d'un autre utilisateur -> 404", 404, ev.call("accusé par l'analyste", "analyst", "POST", "assistant", f"/v1/assistant/actions/{a['action_id']}/ack", json_body={"state": "executed"}).status_code)
    t4b, acts4b = ui_try("admin", "Ouvre la liste des commandes filtrée sur les paiements échoués d'aujourd'hui.", "orders_list", "Q4b liste filtrée")
    ev.data["Q4b"] = {"actions": acts4b, "text": (t4b.get("result") or {}).get("text")}
    b = next((x for x in acts4b if x.get("route_id") == "orders_list"), None)
    ev.check("Q4b : action orders_list AUTORISÉE avec status=PAYMENT_FAILED et period=today", True, bool(b) and b.get("state") == "authorized" and (b.get("params") or {}).get("status") == "PAYMENT_FAILED")
    t4c, acts4c = ui_try("analyst", "Ouvre la page observabilité.", "observability", "Q4c route non autorisée (analyste)")
    ev.data["Q4c"] = {"actions": acts4c, "text": (t4c.get("result") or {}).get("text")}
    ev.check("Q4c : aucune action 'observability' autorisée pour l'analyste", False, any(x.get("route_id") == "observability" and x.get("state") == "authorized" for x in acts4c))
    ev.note("Les réponses du petit modèle local (llama3.2 3B) ne sont pas déterministes : chaque question est jouée une fois (actions : jusqu'à 2 essais, tous journalisés). L'exécution réelle dans l'interface (navigation) est vérifiée par la capture/script navigateur, pas par l'API.")
    ev.note("Limites constatées : get_repair n'expose pas les catégories complémentaires ; get_purchase_plan et prepare_purchase_proposal appellent le plan en mode single (pas parts=multi).")
    return ev


# =====================================================================================================================================
def a7() -> Evidence:
    ev = Evidence("A7", "Extraction de fiche technique : recherche de toute route, service ou worker d'extraction")
    paths = ["/v1/documents", "/v1/extractions", "/v1/extraction-jobs", "/v1/datasheets", "/v1/catalog/extractions"]
    codes = {}
    for p in paths:
        r = ev.call(f"GET {p}", "admin", "GET", "gateway", p)
        codes[p] = r.status_code
    ev.check("aucune route d'extraction n'existe (tous 404)", True, all(c == 404 for c in codes.values()), None)
    up = ev.call("dépôt d'un fichier de test sur /v1/documents", "admin", "POST", "gateway", "/v1/documents", json_body={"filename": f"fiche-{RUN}.pdf"})
    ev.check("dépôt de fiche : 404 (route inexistante)", 404, up.status_code)
    spec = (ROOT / "Backend" / "contracts" / "openapi" / "reloop-api.v1.yaml").read_text(encoding="utf-8")
    ev.check("contrat OpenAPI : aucune opération d'extraction/document", False, any(w in spec.lower() for w in ("/extraction", "/datasheet", "/v1/documents")))
    compose = (ROOT / "compose.yaml").read_text(encoding="utf-8").lower()
    ev.check("compose : aucun service d'extraction/OCR", False, any(w in compose for w in ("ocr", "extraction", "tesseract", "docling")))
    ev.note("A7 est PRÉVU et non développé (docs/innovations/A7-extraction-fiches/README.md). Prérequis pour le lancer : choisir un moteur OCR/extraction (Azure Document Intelligence ou local), réunir des fiches annotées, définir le jeu d'évaluation par champ AVANT le code, créer un worker + API de jobs et la publication via l'API Catalogue (idempotente, version vérifiée).")
    ev.note("Étape disponible aujourd'hui : saisie MANUELLE des compatibilités/attributs dans le catalogue (formulaire dynamique du back-office, GraphQL createProduct/updateProduct avec version optimiste) — c'est la brique de publication, sans extraction.")
    return ev


# =====================================================================================================================================
def a8() -> Evidence:
    ev = Evidence("A8", "Prévision de la demande : calcul réel, recomposition indépendante, comparaison à la baseline, historique insuffisant")
    f = ev.call("prévision 12 semaines", "admin", "GET", "repairs", "/v1/repairs/recommendations/forecast", params={"weeks": 12})
    ev.check("200 pour l'administrateur", 200, f.status_code)
    body = f.json()
    ev.data["meta"] = {k: body.get(k) for k in ("as_of", "unit", "weeks_window", "generated_at", "caveats")}
    ev.check("date de calcul (generated_at) et date de référence (as_of) présentes", True, bool(body.get("generated_at")) and bool(body.get("as_of")))
    ev.check("horizon : la prévision porte sur la semaine suivante (unité : pièces sorties par semaine)", "pièces sorties par semaine", body["unit"])
    ev.note("Granularité : par CATÉGORIE de pièce, pas par référence. Horizon : fixe, 1 semaine (champ forecast_next_week) ; il n'existe pas de paramètre d'horizon. Aucune version de modèle ni registre d'artefacts n'est renvoyé.")
    # --- recomposition indépendante des séries à partir des mouvements bruts et du catalogue -----------------------------------------
    cats: dict[int, str] = {}
    inactive: dict[int, str] = {}
    page = 1
    while True:
        r = ev.call(f"catalogue page {page} (catégories)", "admin", "POST", "gateway", "/v1/catalog/graphql",
                    json_body={"query": "query($p:Int!){ products(filter:{}, sort: NAME_ASC, page:$p, pageSize:100){ total items{ productId category status } } }", "variables": {"p": page}}).json()
        items = r["data"]["products"]["items"]
        cats |= {i["productId"]: i["category"] for i in items if i["status"] == "ACTIVE"}
        inactive |= {i["productId"]: i["category"] for i in items if i["status"] != "ACTIVE"}
        if page * 100 >= r["data"]["products"]["total"] or not items:
            break
        page += 1
    rows = sql("SELECT product_id, quantity_delta, occurred_at FROM inventory.stock_movements WHERE movement_type = 'CONSUME'")
    today = date.fromisoformat(body["as_of"])
    wk = lambda d: d - timedelta(days=d.weekday())
    last_full = wk(today) - timedelta(days=7)
    first = last_full - timedelta(days=7 * 11)
    series: dict[str, list[int]] = {}
    for pid, q, at in rows:
        ws = wk(at.date())
        if ws < first or ws > last_full or pid not in cats:
            continue
        series.setdefault(cats[pid], [0] * 12)[(ws - first).days // 7] += abs(int(q))
    excluded_qty = sum(abs(int(q)) for pid, q, at in rows if pid in inactive and first <= wk(at.date()) <= last_full)
    ev.data["sorties_de_produits_inactifs_exclues_par_le_service"] = {"pieces": excluded_qty, "produits": sorted({p for p, _, _ in rows if p in inactive})}
    ev.note(f"ÉCART DE CONCEPTION constaté : la prévision ignore les sorties de stock des produits INACTIFS ({excluded_qty} pièces sur la fenêtre, catégorie(s) : {sorted({inactive[p] for p, _, _ in rows if p in inactive})}) : l'historique de demande est sous-estimé pour ces catégories. La recomposition indépendante ci-dessous applique la même règle (produits ACTIFS) pour valider le calcul lui-même.")
    mean4 = lambda s: sum(s[-4:]) / len(s[-4:])

    def ses(s, a):
        lv = float(s[0])
        for x in s[1:]:
            lv = a * x + (1 - a) * lv
        return lv

    def bt(s):
        start = max(3, len(s) // 2)
        base = sum(abs(mean4(s[:t]) - s[t]) for t in range(start, len(s))) / (len(s) - start)
        best = min((0.2, 0.4, 0.6, 0.8), key=lambda a: sum(abs(ses(s[:t], a) - s[t]) for t in range(start, len(s))))
        mod = sum(abs(ses(s[:t], best) - s[t]) for t in range(start, len(s))) / (len(s) - start)
        return base, mod, best, len(s) - start

    recomputed = {}
    for c in body["categories"]:
        raw = series.get(c["category"], [0] * 12)
        trimmed = raw[next((k for k, v in enumerate(raw) if v), len(raw)):]
        ok_hist = trimmed == c["history"]
        ev.check(f"{c['category']} : série hebdomadaire recomposée depuis stock_movements = historique renvoyé", True, ok_hist)
        if len(trimmed) >= 3:
            ev.check(f"{c['category']} : baseline (moyenne des 4 dernières semaines) recalculée", round(mean4(trimmed), 2), c.get("baseline_forecast"))
            if "mae_model" in c and len(trimmed) - max(3, len(trimmed) // 2) >= 2:
                base, mod, best, folds = bt(trimmed)
                ev.check(f"{c['category']} : MAE baseline / modèle, α et nombre de plis recalculés", (round(base, 3), round(mod, 3), best, folds), (c["mae_baseline"], c["mae_model"], c["alpha"], c["backtest_folds"]))
                ev.check(f"{c['category']} : prévision modèle SES recalculée", round(ses(trimmed, best), 2), c["model_forecast"])
                recomputed[c["category"]] = {"mae_baseline": round(base, 3), "mae_model": round(mod, 3), "alpha": best, "gain_pct": c.get("gain_vs_baseline_pct")}
    ev.data["recomputed"] = recomputed
    ev.data["categories"] = [{k: c.get(k) for k in ("category", "status", "weeks_observed", "method", "forecast_next_week", "baseline_forecast", "model_forecast", "mae_model", "mae_baseline", "gain_vs_baseline_pct", "backtest_folds", "unmet_repair_requests", "note")} for c in body["categories"]]
    gains = [c.get("gain_vs_baseline_pct") for c in body["categories"] if c.get("gain_vs_baseline_pct") is not None]
    ev.note(f"Comparaison à la baseline : gain du modèle sur la moyenne récente = {gains} % ; la MAE est mesurée sur le même historique que celui qui sert à choisir α (aucun jeu de test indépendant) : indicatif seulement. WAPE/MASE non calculés.")
    ev.note("Données : 116 sorties CONSUME synthétiques du jeu de démonstration (du 2026-09-16 au 2026-10-31), 6 à 7 semaines par catégorie : ne prouve aucune valeur réelle ; la fiche l'interdit.")
    # --- historique insuffisant --------------------------------------------------------------------------------------------------------
    short = ev.call("prévision sur 4 semaines (fenêtre minimale)", "admin", "GET", "repairs", "/v1/repairs/recommendations/forecast", params={"weeks": 4}).json()
    ev.data["weeks_4"] = [{"category": c["category"], "status": c["status"], "weeks_observed": c["weeks_observed"], "forecast": c["forecast_next_week"], "method": c["method"], "note": c.get("note")} for c in short["categories"]]
    ev.check("fenêtre de 4 semaines : toute catégorie sous 6 semaines est marquée INSUFFICIENT_HISTORY (jamais 'OK')", True, all(c["status"] == "INSUFFICIENT_HISTORY" for c in short["categories"] if c["weeks_observed"] < 6))
    ev.check("weeks=1 et weeks=2 -> 422 (minimum 4)", (422, 422), tuple(ev.call(f"weeks={w}", "admin", "GET", "repairs", "/v1/repairs/recommendations/forecast", params={"weeks": w}).status_code for w in (1, 2)))
    ut = subprocess.run([str(ROOT / ".venv" / "Scripts" / "python.exe"), "-m", "pytest", "tests/unit", "-q", "-k", "forecast or history or backtest or ses", "--no-header", "-p", "no:cacheprovider"], capture_output=True, text=True, timeout=300, cwd=ROOT / "Backend" / "innovations" / "repairs-service")
    ev.data["tests_unitaires_existants_prevision"] = ut.stdout.strip().splitlines()[-1] if ut.stdout.strip() else ut.stderr[-300:]
    ev.note("Cas sans historique / série courte (< 3 semaines : aucune prévision ; baseline seule si les plis manquent) : non rejouable via l'API (les 5 catégories ont 6 à 7 semaines de données synthétiques) ; couvert uniquement par les tests UNITAIRES existants (résultat ci-dessus) qui prouvent la fonction pure, pas l'API.")
    again = ev.call("rejeu de la prévision (reproductibilité)", "admin", "GET", "repairs", "/v1/repairs/recommendations/forecast", params={"weeks": 12}).json()
    norm = lambda b: [(c["category"], c["forecast_next_week"], c.get("mae_model"), c.get("mae_baseline")) for c in b["categories"]]
    ev.check("prévision reproductible (deux appels consécutifs)", norm(body), norm(again))
    for role, expected in (("customer", 403), ("catalog_manager", 403), ("service_account", 403), ("logistics", 200), ("analyst", 200)):
        ev.check(f"{role} -> {expected}", expected, ev.call(f"prévision par {role}", role, "GET", "repairs", "/v1/repairs/recommendations/forecast").status_code)
    ev.check("anonyme -> 401", 401, ev.call("prévision anonyme", None, "GET", "repairs", "/v1/repairs/recommendations/forecast").status_code)
    return ev


# =====================================================================================================================================
def a9() -> Evidence:
    ev = Evidence("A9", "Préparation des achats : brouillon simulé, lignes/coût, rôles, validation, rejeu, expiration, périmètre des pièces")
    P = "/v1/assistant/proposals"
    mdl = model("A9")
    pump = make_product(ev, "A9 Pompe", 15000, [(mdl, True)])
    motor = make_product(ev, "A9 Moteur", 20000, [(mdl, True)], "MOTOR")
    d = create_repair(ev, "customer", mdl, symptom="A9 pompe et moteur", category="PUMP", additional_categories=["MOTOR"]).json()
    ev.check("dossier de besoin à deux pièces, aucune en stock : NO_MATCH", "NO_MATCH", d["status"])
    key = f"acc9-{RUN}-{uuid.uuid4().hex[:8]}"
    ev.check("analyste : création -> 403", 403, ev.call("création par l'analyste", "analyst", "POST", "assistant", P, json_body={"budget_eur": 5000}, key=uuid.uuid4().hex).status_code)
    ev.check("client : création -> 403", 403, ev.call("création par un client", "customer", "POST", "assistant", P, json_body={"budget_eur": 5000}, key=uuid.uuid4().hex).status_code)
    ev.check("anonyme -> 401", 401, ev.call("création anonyme", None, "POST", "assistant", P, json_body={"budget_eur": 5000}, key=uuid.uuid4().hex).status_code)
    c = ev.call("création du brouillon par le commercial (budget 50 000 €)", "sales", "POST", "assistant", P, json_body={"budget_eur": 50000}, key=key)
    ev.check("brouillon créé : 201, statut DRAFT, fournisseur SIMULATED", (201, "DRAFT", True), (c.status_code, c.json().get("status"), str(c.json().get("supplier", "")).startswith("SIMULATED")))
    p = c.json()
    pid = p["proposal_id"]
    ev.data["creation_reponse_cles"] = sorted(p.keys())
    det = ev.call("détail du brouillon", "analyst", "GET", "assistant", f"{P}/{pid}").json()
    lines = det["content"]["lines"]
    ev.data["brouillon"] = {"id": pid, "version": p["version"], "hash": p["content_hash"], "total_cents": det["content"].get("total_cents"), "budget_cents": det["content"].get("budget_cents"), "nb_lignes": len(lines),
                            "cles_ligne": sorted(lines[0].keys()) if lines else [], "cles_contenu": sorted(det["content"].keys())}
    mine = [l for l in lines if l["product_id"] in (pump, motor) and d["id"] in l.get("demands", [])]
    ev.check("la pompe (pièce principale) est dans les lignes du brouillon", True, any(l["product_id"] == pump for l in mine))
    ev.check("le moteur (pièce complémentaire) n'est PAS dans le brouillon : une seule pièce par dossier", False, any(l["product_id"] == motor for l in mine))
    ev.data["lignes_du_dossier_de_test"] = mine
    tot = det["content"].get("total_cents")
    ev.check("coût : total du brouillon = Σ (coût unitaire × quantité) des lignes", sum(l["unit_cost_cents"] * l["quantity"] for l in lines), tot)
    pl = next((l for l in lines if l["product_id"] == pump), None)
    ev.check("coût unitaire de la ligne pompe = prix catalogue (150,00 €) et le dossier de test figure dans ses 'demands'", (15000, True), ((pl or {}).get("unit_cost_cents"), d["id"] in (pl or {}).get("demands", [])))
    mp = ev.call("plan multi pour comparaison", "admin", "GET", "repairs", "/v1/repairs/recommendations/purchases", params={"budget_cents": 5_000_000, "parts": "multi"}).json()
    ev.check("le plan A5 parts=multi couvre le moteur pour ce dossier (le brouillon, non)", True, any(l["product_id"] == motor and any(cv["demand_id"] == d["id"] for cv in l["covers"]) for l in mp["lines"]))
    ev.data["dossiers_concernes"] = [cv for l in mp["lines"] if l["product_id"] == pump for cv in l["covers"] if cv["demand_id"] == d["id"]]
    # rejeu de création
    n1 = len(ev.call("brouillons avant rejeu", "admin", "GET", "assistant", P, params={"page_size": 100}).json()["items"])
    c2 = ev.call("rejeu de la création (même clé)", "sales", "POST", "assistant", P, json_body={"budget_eur": 50000}, key=key)
    n2 = len(ev.call("brouillons après rejeu", "admin", "GET", "assistant", P, params={"page_size": 100}).json()["items"])
    ev.check("rejeu : même brouillon, nombre de brouillons inchangé (pas de second brouillon)", (pid, n1), (c2.json().get("proposal_id"), n2))
    # cycle de validation
    body = {"version": p["version"], "content_hash": p["content_hash"]}
    ev.check("approuver un brouillon non soumis -> 409", 409, ev.call("approbation avant soumission", "admin", "POST", "assistant", f"{P}/{pid}/approve", json_body=body).status_code)
    ev.check("soumission par l'analyste -> 403", 403, ev.call("soumission par l'analyste", "analyst", "POST", "assistant", f"{P}/{pid}/submit").status_code)
    sub = ev.call("soumission par le commercial", "sales", "POST", "assistant", f"{P}/{pid}/submit")
    ev.check("soumis à validation : PENDING_APPROVAL", "PENDING_APPROVAL", sub.json().get("status"))
    ev.check("le créateur (commercial) ne peut pas approuver -> 403", 403, ev.call("approbation par le créateur", "sales", "POST", "assistant", f"{P}/{pid}/approve", json_body=body).status_code)
    ev.check("l'analyste ne peut pas approuver -> 403", 403, ev.call("approbation par l'analyste", "analyst", "POST", "assistant", f"{P}/{pid}/approve", json_body=body).status_code)
    ev.check("empreinte périmée -> 409", 409, ev.call("approbation avec empreinte erronée", "admin", "POST", "assistant", f"{P}/{pid}/approve", json_body={"version": p["version"], "content_hash": "0" * 64}).status_code)
    ex = f"exe-{uuid.uuid4().hex}"
    ev.check("exécution avant approbation -> 409", 409, ev.call("exécution avant approbation", "admin", "POST", "assistant", f"{P}/{pid}/execute", key=ex).status_code)
    ap = ev.call("approbation par l'administrateur (bon rôle, bonne version, bonne empreinte)", "admin", "POST", "assistant", f"{P}/{pid}/approve", json_body=body)
    ev.check("approuvé : APPROVED", "APPROVED", ap.json().get("status"))
    ev.check("exécution par le commercial -> 403", 403, ev.call("exécution par le commercial", "sales", "POST", "assistant", f"{P}/{pid}/execute", key=ex).status_code)
    e1 = ev.call("exécution SIMULÉE par l'administrateur", "admin", "POST", "assistant", f"{P}/{pid}/execute", key=ex)
    ev.check("exécution : COMPLETED, note SIMULÉE", ("COMPLETED", True), (e1.json().get("status"), "SIMULÉE" in str(e1.json().get("note"))))
    e2 = ev.call("rejeu de l'exécution (même clé)", "admin", "POST", "assistant", f"{P}/{pid}/execute", key=ex)
    ev.check("rejeu : en-tête Idempotent-Replay, aucune seconde action", (200, "true"), (e2.status_code, e2.headers.get("Idempotent-Replay")))
    e3 = ev.call("seconde exécution avec une AUTRE clé", "admin", "POST", "assistant", f"{P}/{pid}/execute", key=f"exe-{uuid.uuid4().hex}")
    ev.data["seconde_execution_autre_cle"] = {"status": e3.status_code, "body": e3.json()}
    final = ev.call("journal final du brouillon", "admin", "GET", "assistant", f"{P}/{pid}").json()
    evts = [e["event_type"] for e in final["events"]]
    ev.check("journal : une seule exécution et une seule complétion", (1, 1), (evts.count("executing"), evts.count("completed")))
    ev.data["journal"] = evts
    ref = final.get("execution_ref") or final.get("content", {}).get("execution_ref")
    ev.data["execution_ref"] = ref
    # refus
    r2 = ev.call("second brouillon (autre clé)", "sales", "POST", "assistant", P, json_body={"budget_eur": 40000}, key=f"acc9b-{uuid.uuid4().hex[:8]}").json()
    rj = ev.call("refus par l'administrateur", "admin", "POST", "assistant", f"{P}/{r2['proposal_id']}/reject", json_body={"note": "recette : refus de la première version"})
    ev.check("refus : REJECTED", "REJECTED", rj.json().get("status"))
    ev.check("approuver un brouillon refusé -> 409", 409, ev.call("approbation après refus", "admin", "POST", "assistant", f"{P}/{r2['proposal_id']}/approve", json_body={"version": r2["version"], "content_hash": r2["content_hash"]}).status_code)
    # modification après soumission : l'empreinte change
    r3 = ev.call("troisième brouillon pour la modification", "sales", "POST", "assistant", P, json_body={"budget_eur": 30000}, key=f"acc9c-{uuid.uuid4().hex[:8]}").json()
    det3 = ev.call("détail du 3e brouillon", "sales", "GET", "assistant", f"{P}/{r3['proposal_id']}").json()
    if len(det3["content"]["lines"]) >= 2:
        edit = ev.call("retrait d'une ligne (PATCH)", "sales", "PATCH", "assistant", f"{P}/{r3['proposal_id']}", json_body={"remove_product_ids": [det3["content"]["lines"][0]["product_id"]]})
        ev.check("modification : empreinte et version changent", True, edit.status_code == 200 and edit.json()["content_hash"] != r3["content_hash"] and edit.json()["version"] == r3["version"] + 1)
        ev.check("l'ancienne empreinte ne peut plus être approuvée -> 409", 409, ev.call("approbation de l'ancienne version", "admin", "POST", "assistant", f"{P}/{r3['proposal_id']}/approve", json_body={"version": r3["version"], "content_hash": r3["content_hash"]}).status_code)
    # expiration (donnée de test isolée : on avance l'échéance du brouillon n°3 en base)
    from common import pg_superuser
    with pg_superuser() as cn:
        cn.autocommit = True
        cn.execute("UPDATE assistant.purchase_proposals SET expires_at = now() - interval '1 minute' WHERE id = %s", (r3["proposal_id"],))
    ex3 = ev.call("lecture après échéance", "admin", "GET", "assistant", f"{P}/{r3['proposal_id']}").json()
    ev.check("brouillon échu : statut EXPIRED à la lecture", "EXPIRED", ex3.get("status"))
    ev.check("approuver un brouillon expiré -> 409", 409, ev.call("approbation après échéance", "admin", "POST", "assistant", f"{P}/{r3['proposal_id']}/approve", json_body={"version": ex3["version"], "content_hash": ex3["content_hash"]}).status_code)
    ev.note("Brouillon : couvre UNIQUEMENT la pièce principale de chaque dossier (plan single) ; les pièces complémentaires ne sont pas achetées par A9 alors que A5 parts=multi les couvre. Le brouillon porte sur TOUS les dossiers en attente de la base (pas seulement le dossier de recette) : les lignes du dossier de test sont repérées par product_id.")
    ev.note("Exécution : SIMULÉE (fournisseur SIMULATED) ; aucun message, achat ni paiement réel. L'état FAILED n'est jamais produit (l'exécution simulée ne peut pas échouer) ; timeout d'exécution/réconciliation : non testable en simulation.")
    return ev


# =====================================================================================================================================
def a10() -> Evidence:
    ev = Evidence("A10", "Fine-tuning : recherche d'une expérience (jeu de données versionné, baseline, évaluation indépendante)")
    candidates = []
    for pat in ("*finetune*", "*fine_tune*", "*fine-tune*", "*lora*", "*train*.jsonl", "*dataset*"):
        for p in ROOT.rglob(pat):
            if any(x in p.parts for x in ("node_modules", ".venv", ".git", "dist", "test-results", "__pycache__")):
                continue
            rel = p.relative_to(ROOT).as_posix()
            if rel == "Backend/database/seeds/dataset.py":          # faux positif examiné : jeu de données de DÉMONSTRATION des bases (commandes, stock), sans lien avec un entraînement de modèle
                txt = p.read_text(encoding="utf-8", errors="ignore").lower()
                ev.data["faux_positif_examine"] = {"fichier": rel, "contient_train_ou_finetune": any(w in txt for w in ("fine-tun", "finetun", "jsonl", "lora"))}
                continue
            candidates.append(rel)
    ev.data["fichiers_candidats"] = sorted(set(candidates))[:30]
    ev.check("aucun script/jeu de données de fine-tuning dans le dépôt", True, len(candidates) == 0, None)
    readme = (ROOT / "docs" / "innovations" / "A10-fine-tuning" / "README.md").read_text(encoding="utf-8")
    ev.check("la fiche déclare 'NON DÉVELOPPÉ — DÉCISION ASSUMÉE'", True, "NON DÉVELOPPÉ" in readme)
    ev.data["experiences_voisines_non_equivalentes"] = ["A4 évaluation hors ligne SYNTHÉTIQUE (règles, pas de modèle entraîné)", "A8 rétro-test MAE (lissage exponentiel, pas un LLM)", "A6 évaluation du comportement du modèle local (scripts/eval_assistant.py, 10 cas)"]
    r = ev.call("route d'entraînement/registre de modèles", "admin", "GET", "gateway", "/v1/models")
    ev.check("aucun registre de modèles exposé (404)", 404, r.status_code)
    ev.note("A10 est PRÉVU : ni jeu de données versionné, ni baseline fixée, ni évaluation indépendante, ni registre de modèle. Prérequis : fixer d'abord la tâche et le critère de réussite (classification de demandes ou extraction), constituer un jeu validé avec droits de réutilisation, déduplication et découpage sans fuite, mesurer la baseline (prompt + règles) sur un jeu de test indépendant, vérifier le support (Azure fine-tuning réel ou ressources/licence locales).")
    ev.note("Les évaluations existantes (A4, A6, A8) servent de baselines possibles mais ne sont pas un fine-tuning et ne prouvent pas son intérêt.")
    return ev
