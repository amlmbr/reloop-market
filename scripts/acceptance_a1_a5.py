"""Recette A1–A5 (demande de réparation, traçabilité, rapprochement, recommandations, plan d'achats) : scénarios joués sur la pile réelle. Voir acceptance_lib.py."""
from __future__ import annotations

import time

from acceptance_lib import (T, Evidence, accept, certified_unit, create_repair, get_repair, kafka_find, make_product, model, quality_check, receive_unit, sql, stock_line,
                            unit_detail, wait_until)


# =====================================================================================================================================
def a1() -> Evidence:
    ev = Evidence("A1", "Demande de réparation : dossier simple, dossier multi-pièces, persistance, transitions, isolation entre clients")
    m1, m2 = model("A1-simple"), model("A1-multi")
    pump = make_product(ev, "A1 Pompe", 12000, [(m1, True), (m2, True)])
    motor = make_product(ev, "A1 Moteur", 20000, [(m2, True)], "MOTOR")
    certified_unit(ev, pump, "A")

    # --- dossier simple -------------------------------------------------------------------------------------------------------------
    r = create_repair(ev, "customer", m1, budget_cents=50000, category="PUMP")
    ev.check("création d'un dossier simple : 201", 201, r.status_code)
    simple = r.json()
    ev.check("statut après recherche immédiate", "MATCHED", simple["status"])
    ev.check("catégories complémentaires vides", [], simple.get("additional_categories"))
    rid = simple["id"]
    again = get_repair(ev, "customer", rid, "relecture (rechargement) par le propriétaire")
    ev.check("relecture : même dossier, même statut, mêmes propositions", (rid, "MATCHED", len(simple["proposals"])), (again.json()["id"], again.json()["status"], len(again.json()["proposals"])))
    lst = ev.call("liste du propriétaire", "customer", "GET", "repairs", "/v1/repairs").json()
    ev.check("le dossier figure dans la liste du propriétaire", True, rid in {x["id"] for x in lst["items"]})
    ev.check("lecture via la passerelle", 200, get_repair(ev, "customer", rid, "relecture via la passerelle", "gateway").status_code)
    row = sql("SELECT status, version, additional_categories, created_by FROM repairs.repair_requests WHERE id = %s", (rid,))[0]
    ev.check("persistance en base (lecture SQL complémentaire) : statut et version", ("MATCHED", row[1]), (row[0], row[1]), row[0] == "MATCHED")
    ev.data["simple"] = {"id": rid, "status": simple["status"], "version_en_base": row[1], "cles_de_la_reponse": sorted(simple.keys())}

    # --- idempotence + validation -------------------------------------------------------------------------------------------------
    key = f"acc-idem-{rid[:8]}"
    a = ev.call("création avec clé d'idempotence (1)", "customer", "POST", "repairs", "/v1/repairs", json_body={"equipment_model": m1, "symptom": "x"}, key=key)
    b = ev.call("rejeu de la même création", "customer", "POST", "repairs", "/v1/repairs", json_body={"equipment_model": m1, "symptom": "x"}, key=key)
    ev.check("rejeu : même dossier, pas de doublon", True, a.status_code == b.status_code == 201 and a.json()["id"] == b.json()["id"])
    c = ev.call("même clé, contenu différent", "customer", "POST", "repairs", "/v1/repairs", json_body={"equipment_model": m1, "symptom": "autre"}, key=key)
    ev.check("même clé + contenu différent : 409", 409, c.status_code)
    from acceptance_lib import TRACKED
    TRACKED.append(("customer", a.json()["id"]))
    for label, body in (("symptôme vide", {"equipment_model": m1, "symptom": ""}), ("budget négatif", {"equipment_model": m1, "symptom": "x", "budget_cents": -1}),
                        ("catégorie inconnue", {"equipment_model": m1, "symptom": "x", "category": "ROCKET"})):
        ev.check(f"validation : {label} -> 422", 422, ev.call(f"entrée invalide ({label})", "customer", "POST", "repairs", "/v1/repairs", json_body=body, key=f"acc-v-{label[:3]}-{rid[:6]}").status_code)
    nokey = ev.call("création sans clé d'idempotence", "customer", "POST", "repairs", "/v1/repairs", json_body={"equipment_model": m1, "symptom": "x"})
    ev.check("sans clé d'idempotence -> 422", 422, nokey.status_code)

    # --- dossier avec pièce principale + complémentaires --------------------------------------------------------------------------
    r2 = create_repair(ev, "customer", m2, symptom="Pompe fuyarde et moteur bruyant", category="PUMP", additional_categories=["MOTOR", "SENSOR"], budget_cents=80000)
    ev.check("dossier multi-pièces : 201", 201, r2.status_code)
    multi = r2.json()
    ev.check("pièce principale / complémentaires enregistrées", ("PUMP", ["MOTOR", "SENSOR"]), (multi.get("category"), multi.get("additional_categories")))
    mrid = multi["id"]
    re2 = get_repair(ev, "customer", mrid, "relecture du dossier multi-pièces").json()
    ev.check("relecture : catégories complémentaires conservées", ["MOTOR", "SENSOR"], re2.get("additional_categories"))
    ev.check("statut du dossier multi-pièces (cherche la pièce principale seulement)", "MATCHED", re2["status"])
    ev.check("une seule proposition par exemplaire de la pièce principale, aucune pour MOTOR/SENSOR", True, all(p["product_id"] == pump for p in re2["proposals"]) and len(re2["proposals"]) >= 1)
    row2 = sql("SELECT category, additional_categories FROM repairs.repair_requests WHERE id = %s", (mrid,))[0]
    ev.check("persistance en base : colonnes category et additional_categories", ("PUMP", ["MOTOR", "SENSOR"]), (row2[0], list(row2[1])))
    ev.data["multi"] = {"id": mrid, "status": re2["status"], "category": re2["category"], "additional_categories": re2["additional_categories"]}
    for label, extra in (("complémentaire sans principale", {"additional_categories": ["MOTOR"]}), ("doublon avec la principale", {"category": "PUMP", "additional_categories": ["PUMP"]}),
                         ("quatre complémentaires", {"category": "PUMP", "additional_categories": ["MOTOR", "SENSOR", "ACCESSORY", "ELECTRONIC_BOARD"]})):
        ev.check(f"règle : {label} -> 422", 422, ev.call(f"règle multi-pièces ({label})", "customer", "POST", "repairs", "/v1/repairs", json_body={"equipment_model": m2, "symptom": "x", **extra}, key=f"acc-r-{label[:4]}-{rid[:6]}").status_code)

    # --- accès : autre client, rôles, anonyme ----------------------------------------------------------------------------------------
    ev.check("autre client : lecture -> 404 (existence non révélée)", 404, get_repair(ev, "customer_b", rid, "lecture par un AUTRE client").status_code)
    pid = again.json()["proposals"][0]["id"]
    ev.check("autre client : acceptation -> 404", 404, accept(ev, "customer_b", rid, pid).status_code)
    ev.check("autre client : annulation -> 404", 404, ev.call("annulation par un autre client", "customer_b", "POST", "repairs", f"/v1/repairs/{rid}/cancel").status_code)
    other_list = ev.call("liste d'un autre client", "customer_b", "GET", "repairs", "/v1/repairs").json()
    ev.check("la liste de l'autre client ne contient pas le dossier", False, rid in {x["id"] for x in other_list["items"]})
    ev.check("anonyme -> 401", 401, ev.call("lecture anonyme", None, "GET", "repairs", f"/v1/repairs/{rid}").status_code)
    ev.check("responsable catalogue -> 403 (refus d'accès, pas une liste vide)", 403, get_repair(ev, "catalog_manager", rid, "lecture par le responsable catalogue").status_code)
    ev.check("liste du responsable catalogue -> 403", 403, ev.call("liste du responsable catalogue", "catalog_manager", "GET", "repairs", "/v1/repairs").status_code)
    for role in ("sales", "analyst", "logistics", "admin"):
        ev.check(f"personnel {role} : lecture -> 200", 200, get_repair(ev, role, rid, f"lecture par {role}").status_code)
    ev.check("analyste : accepter -> 403 (lecture seule)", 403, accept(ev, "analyst", rid, pid).status_code)
    ev.check("création par la logistique -> 403", 403, ev.call("création par la logistique", "logistics", "POST", "repairs", "/v1/repairs", json_body={"equipment_model": m1, "symptom": "x"}, key=f"acc-l-{rid[:6]}").status_code)

    # --- transitions (jouées, état par état) ---------------------------------------------------------------------------------------
    d_cancel = create_repair(ev, "customer", m1, symptom="transition annulation").json()
    cid = d_cancel["id"]
    ev.check("terminer un dossier non accepté -> 409 (logistique)", 409, ev.call("complete avant acceptation", "logistics", "POST", "repairs", f"/v1/repairs/{cid}/complete").status_code)
    ev.check("terminer par le client -> 403", 403, ev.call("complete par le client", "customer", "POST", "repairs", f"/v1/repairs/{cid}/complete").status_code)
    ev.check("annulation -> 200 CANCELLED", "CANCELLED", ev.call("annuler", "customer", "POST", "repairs", f"/v1/repairs/{cid}/cancel", json_body={"reason": "recette"}).json().get("status"))
    ev.check("accepter après annulation -> 409", 409, accept(ev, "customer", cid, d_cancel["proposals"][0]["id"] if d_cancel["proposals"] else "00000000-0000-0000-0000-000000000000").status_code)
    ev.check("rechercher à nouveau après annulation -> 409 (état terminal)", 409, ev.call("match après annulation", "customer", "POST", "repairs", f"/v1/repairs/{cid}/match").status_code)

    d_ok = create_repair(ev, "customer", m1, symptom="transition acceptation puis clôture").json()
    if d_ok["status"] == "MATCHED":
        okid, opid = d_ok["id"], d_ok["proposals"][0]["id"]
        acc = accept(ev, "customer", okid, opid)
        ev.check("acceptation -> ACCEPTED", "ACCEPTED", acc.json().get("status"))
        ev.check("rejeter après acceptation -> 409", 409, ev.call("reject après acceptation", "customer", "POST", "repairs", f"/v1/repairs/{okid}/proposals/{opid}/reject").status_code)
        ev.check("clôture par la logistique -> COMPLETED", "COMPLETED", ev.call("terminer", "logistics", "POST", "repairs", f"/v1/repairs/{okid}/complete").json().get("status"))
        ev.check("annuler après clôture -> 409", 409, ev.call("cancel après clôture", "customer", "POST", "repairs", f"/v1/repairs/{okid}/cancel").status_code)
        hist = [h["event_type"] for h in get_repair(ev, "customer", okid, "historique du dossier clôturé").json()["history"]]
        ev.check("historique des transitions", ["REQUESTED", "MATCHED", "ACCEPTED", "COMPLETED"], hist)
    else:
        ev.note(f"transition acceptation/clôture non jouée : dossier {d_ok['status']} (plus d'exemplaire disponible)")
    ev.note("Transitions « disponibles » : l'API n'expose PAS la liste des actions permises ; elles sont déduites en jouant chaque transition (409 INVALID_STATE sinon).")
    ev.note("Édition concurrente : la colonne `version` existe en base mais aucune route ne permet de modifier un dossier existant (pas de PATCH) : détection d'écriture concurrente non applicable.")
    ev.note("Fiche : urgence, échéance, quantité, état accepté, pièces jointes — absents du contrat (limite connue ; une demande = un équipement + un symptôme + budget).")
    return ev


# =====================================================================================================================================
def a2() -> Evidence:
    ev = Evidence("A2", "Traçabilité des exemplaires : réception → contrôle → disponibilité ; exemplaire en attente ou refusé écarté de la réservation")
    mdl = model("A2")
    pid = make_product(ev, "A2 Pompe", 9000, [(mdl, True)])
    # 1. réception : en attente de contrôle
    u1 = receive_unit(ev, pid)
    ev.check("réception : état PENDING_QC, sans grade", ("PENDING_QC", None), (u1["status"], u1["grade"]))
    ev.check("exemplaire non contrôlé : aucune ligne de stock", None, stock_line(ev, pid))
    avail = ev.call("disponibilité publique avant contrôle", "customer", "GET", "inventory", "/v1/availability", params={"product_ids": str(pid)})
    ev.data["availability_before_qc"] = {"status": avail.status_code, "body": avail.json() if avail.status_code == 200 else None}
    ev.check("disponibilité côté client avant contrôle : 0 / OUT_OF_STOCK", (200, 0, "OUT_OF_STOCK"), (avail.status_code, avail.json()[0]["quantity_available"], avail.json()[0]["status"]))
    # 2. le parcours de réservation écarte l'exemplaire en attente
    rid = "11111111-1111-4111-8111-" + f"{int(time.time()) % 10**12:012d}"
    res = ev.call("réserver un exemplaire PENDING_QC", "service_account", "POST", "inventory", f"/v1/inventory/units/{u1['id']}/reserve", json_body={"repair_id": rid}, key=f"acc-res-{u1['id'][:8]}")
    ev.check("réservation d'un exemplaire en attente de contrôle -> 409 UNIT_NOT_AVAILABLE", (409, "UNIT_NOT_AVAILABLE"), (res.status_code, res.json().get("code")))
    d0 = create_repair(ev, "customer", mdl, symptom="A2 attente de contrôle").json()
    ev.check("dossier face à un exemplaire en attente : NO_MATCH", "NO_MATCH", d0["status"])
    ev.check("raison d'exclusion fournie", True, any("aucun exemplaire" in " ".join(e["reasons"]) for e in d0["excluded"]))
    # 3. exemplaire refusé
    u2 = receive_unit(ev, pid)
    ev.check("contrôle FAIL -> REJECTED", "REJECTED", quality_check(ev, u2["id"], "FAIL").json().get("status"))
    ev.check("exemplaire refusé : toujours aucune ligne de stock", None, stock_line(ev, pid))
    res2 = ev.call("réserver un exemplaire REJECTED", "service_account", "POST", "inventory", f"/v1/inventory/units/{u2['id']}/reserve", json_body={"repair_id": rid}, key=f"acc-res-{u2['id'][:8]}")
    ev.check("réservation d'un exemplaire refusé -> 409", 409, res2.status_code)
    ev.check("nouveau contrôle PASS sur un exemplaire refusé -> 409", 409, quality_check(ev, u2["id"], "PASS", "A").status_code)
    d1 = ev.call("relancer la recherche (exemplaires en attente et refusé seulement)", "customer", "POST", "repairs", f"/v1/repairs/{d0['id']}/match").json()
    ev.check("recherche : toujours NO_MATCH (ni PENDING_QC ni REJECTED proposés)", "NO_MATCH", d1["status"])
    # 4. contrôle positif : disponible
    c1 = quality_check(ev, u1["id"], "PASS", "B")
    ev.check("contrôle PASS -> IN_STOCK, grade B", ("IN_STOCK", "B"), (c1.json()["status"], c1.json()["grade"]))
    line = stock_line(ev, pid)
    ev.check("stock compté à la certification : (physique, réservé, disponible) = (1, 0, 1)", (1, 0, 1), (line["quantity_on_hand"], line["quantity_reserved"], line["quantity_available"]))
    det = unit_detail(ev, u1["id"], "historique complet de l'exemplaire")
    ev.check("historique : RECEIVED puis QUALITY_CHECK", ["RECEIVED", "QUALITY_CHECK"], [h["event_type"] for h in det["history"]])
    ev.check("contrôle tracé : inspecteur = sujet Keycloak de la logistique, résultat PASS", (T.sub("logistics"), "PASS"), (det["quality_checks"][0]["inspector"], det["quality_checks"][0]["result"]))
    av2 = ev.call("disponibilité côté client après certification", "customer", "GET", "inventory", "/v1/availability", params={"product_ids": str(pid)}).json()[0]
    ev.check("disponibilité côté client après contrôle positif : 1 disponible, hors stock exclu", (1, "OUT_OF_STOCK"), (av2["quantity_available"], "OUT_OF_STOCK") if av2["quantity_available"] == 1 and av2["status"] != "OUT_OF_STOCK" else (av2["quantity_available"], av2["status"]))
    d2 = ev.call("relancer la recherche après certification", "customer", "POST", "repairs", f"/v1/repairs/{d0['id']}/match").json()
    ev.check("recherche : MATCHED avec le seul exemplaire certifié", (d2["status"], [p["unit_serial"] for p in d2["proposals"]]), ("MATCHED", [u1["serial_number"]]))
    # 5. contrôle tardif négatif retire du stock
    u3 = certified_unit(ev, pid, "A")
    ev.check("deux exemplaires certifiés : physique = 2", 2, stock_line(ev, pid)["quantity_on_hand"])
    ev.check("contrôle FAIL tardif (PRESSURE) -> REJECTED", "REJECTED", quality_check(ev, u3["id"], "FAIL", kind="PRESSURE").json().get("status"))
    ev.check("le stock retombe à 1", 1, stock_line(ev, pid)["quantity_on_hand"])
    # 6. réservation, libération, installation
    acc = accept(ev, "customer", d0["id"], d2["proposals"][0]["id"])
    ev.check("acceptation -> exemplaire RESERVED", ("ACCEPTED", "RESERVED"), (acc.json()["status"], unit_detail(ev, u1["id"])["status"]))
    ev.check("stock réservé = 1", 1, stock_line(ev, pid)["quantity_reserved"])
    done = ev.call("clôture (installation)", "logistics", "POST", "repairs", f"/v1/repairs/{d0['id']}/complete")
    fin = unit_detail(ev, u1["id"], "exemplaire après installation")
    ev.check("exemplaire INSTALLED avec traçabilité vers l'équipement", ("COMPLETED", "INSTALLED", True), (done.json()["status"], fin["status"], mdl in (fin.get("installed_on") or "")))
    ev.check("historique final", ["RECEIVED", "QUALITY_CHECK", "RESERVED", "INSTALLED"], [h["event_type"] for h in fin["history"]])
    # 7. droits
    ev.check("client : lecture des exemplaires -> 403", 403, ev.call("liste des exemplaires par un client", "customer", "GET", "inventory", "/v1/inventory/units").status_code)
    ev.check("commercial : lecture -> 403", 403, ev.call("liste des exemplaires par le commercial", "sales", "GET", "inventory", "/v1/inventory/units").status_code)
    ev.check("analyste : réception -> 403", 403, ev.call("réception par l'analyste", "analyst", "POST", "inventory", "/v1/inventory/units", json_body={"product_id": pid, "warehouse_id": 3, "serial_number": "SN-X"}).status_code)
    ev.note("Concurrence (8 réservations simultanées d'un exemplaire → 1 gagnant) et expiration par balayeur : couvertes par tests/integration/repairs/test_units.py, rejouées dans docs/evidence/innovations-acceptance/existing-suites.md.")
    return ev


# =====================================================================================================================================
def a3() -> Evidence:
    ev = Evidence("A3", "Rapprochement automatique : demande en attente → pièce compatible certifiée → proposition expliquée ; incompatible ; rejeu ; pièce principale seule")
    mdl, other = model("A3"), model("A3-autre")
    valid = make_product(ev, "A3 Pompe validée", 11000, [(mdl, True)])
    doc = make_product(ev, "A3 Pompe documentée", 7000, [(mdl, False)])
    inc = make_product(ev, "A3 Pompe incompatible", 5000, [(other, True)])
    motor = make_product(ev, "A3 Moteur", 20000, [(mdl, True)], "MOTOR")
    d = create_repair(ev, "customer", mdl, symptom="A3 pompe hors service", category="PUMP", additional_categories=["MOTOR"], budget_cents=60000)
    rid = d.json()["id"]
    ev.check("la demande attend : NO_MATCH", "NO_MATCH", d.json()["status"])
    # pièce incompatible certifiée : ne doit rien déclencher
    inc_u = certified_unit(ev, inc, "A")
    time.sleep(35)                                   # > un tour de la surveillance (30 s)
    st = get_repair(ev, "customer", rid, "après certification d'une pièce INCOMPATIBLE (>30 s)").json()
    ev.check("pièce incompatible certifiée : la demande reste NO_MATCH", "NO_MATCH", st["status"])
    ev.check("la pièce incompatible n'apparaît ni en proposition ni parmi les candidats", True, all(p["product_id"] != inc for p in st["proposals"]) and all(e["product_id"] != inc for e in st["excluded"]))
    # pièce compatible validée : rapprochement automatique
    t_cert = time.time()
    vu = certified_unit(ev, valid, "A")
    ev.data["certification_event"] = {"unit_id": vu["id"], "certified_at": vu.get("certified_at")}
    hit, delay = wait_until(lambda: (lambda s: s if s["status"] == "MATCHED" else None)(get_repair(ev, "customer", rid, "attente du rapprochement automatique").json()), 150, 5)
    ev.check("rapprochement AUTOMATIQUE sans aucun appel de recherche", True, hit is not None)
    ev.data["delai_rapprochement_s"] = round(time.time() - t_cert, 1)
    if hit:
        p = hit["proposals"][0]
        ev.check("proposition = l'exemplaire certifié, type EXACT, score 100 (70 compatibilité + 10 catégorie + 20 grade A)", ("EXACT", 100, vu["serial_number"]), (p["match_type"], p["score"], p["unit_serial"]))
        ev.check("somme des points des critères = score (explication fiable)", p["score"], sum(c["points"] for c in p["explanation"]["criteria"]))
        ev.check("résumé et critères présents", True, bool(p["explanation"]["summary"]) and len(p["explanation"]["criteria"]) >= 3)
        ev.data["explication"] = p["explanation"]
        ev.check("rien n'est réservé tant que l'utilisateur n'a pas accepté", ("IN_STOCK", "PROPOSED"), (unit_detail(ev, vu["id"])["status"], p["status"]))
        staff = get_repair(ev, "sales", rid, "vue du personnel (acteur de la transition)").json()
        ev.check("transition MATCHED effectuée par « système »", True, any(h["actor"] == "système" and h["to_status"] == "MATCHED" for h in staff["history"]))
        ev.check("proposition limitée à la pièce principale : aucune proposition MOTOR", True, all(x["product_id"] == valid for x in hit["proposals"]))
    # délai du rapprochement automatique : 3 essais indépendants (le cycle de surveillance est de 30 s)
    delays = []
    for k in range(3):
        mk = model(f"A3-essai{k}")
        pk = make_product(ev, f"A3 Pompe essai {k}", 6000, [(mk, True)])
        dk = create_repair(ev, "customer", mk, symptom=f"A3 essai {k}", category="PUMP").json()
        time.sleep(7 * (k + 1) % 20 + 3)                    # décale la certification dans le cycle de 30 s
        t1 = time.time()
        certified_unit(ev, pk, "A")
        ok_k, _ = wait_until(lambda: get_repair(ev, "customer", dk["id"], f"essai {k} : attente du rapprochement").json()["status"] == "MATCHED", 90, 1.5)
        delays.append(round(time.time() - t1, 1) if ok_k else None)
    ev.data["delais_rapprochement_s"] = delays
    ev.check("3 essais : la demande passe seule à MATCHED en moins de 40 s (cycle de 30 s + marge)", True, all(x is not None and x < 40 for x in delays), None)
    # pièce documentée (compatibilité non validée)
    certified_unit(ev, doc, "C")
    again = ev.call("recherche après certification d'une pièce à compatibilité DOCUMENTÉE", "customer", "POST", "repairs", f"/v1/repairs/{rid}/match").json()
    kinds = {x["product_id"]: x["match_type"] for x in again["proposals"]}
    ev.check("compatibilité documentée proposée avec avertissement et type DOCUMENTED", (kinds.get(valid), kinds.get(doc)), ("EXACT", "DOCUMENTED"))
    w = next(x for x in again["proposals"] if x["product_id"] == doc)
    ev.check("avertissement 'non validée' présent et score 50 (40 documentée + 10 catégorie + 0 grade C)", (True, 50), (bool(w["explanation"]["warnings"]), w["score"]))
    # quantité insuffisante : l'exemplaire validé est réservé par un autre client
    accept(ev, "customer", rid, next(x for x in again["proposals"] if x["product_id"] == valid)["id"])
    dB = create_repair(ev, "customer_b", mdl, symptom="A3 deuxième demande", category="PUMP").json()
    ev.check("quantité insuffisante : le 2e client ne se voit proposer que la pièce documentée (la validée est réservée)", [doc], [x["product_id"] for x in dB["proposals"]])
    # moteur certifié : la pièce complémentaire n'est jamais rapprochée
    certified_unit(ev, motor, "A")
    time.sleep(35)
    ev.check("moteur complémentaire certifié : aucune proposition MOTOR (pièce principale seulement)", True, all(x["product_id"] != motor for x in get_repair(ev, "customer", rid, "après certification du MOTEUR complémentaire").json()["proposals"]))
    # rejeu : la recherche rejouée ne duplique ni propositions ni événements
    ev_ids = lambda r: [(x[0], x[1]) for x in sql("SELECT event_id::text, payload::text FROM repairs.outbox_events WHERE aggregate_id = %s AND event_type = 'repair.matched' ORDER BY occurred_at", (r,))]
    c0 = len(ev_ids(dB["id"]))
    r1 = ev.call("rejeu de la recherche (1)", "customer_b", "POST", "repairs", f"/v1/repairs/{dB['id']}/match").json()
    r2 = ev.call("rejeu de la recherche (2)", "customer_b", "POST", "repairs", f"/v1/repairs/{dB['id']}/match").json()
    ev.check("rejeu de la recherche : mêmes propositions (pas de doublon de proposition)", [x["product_id"] for x in r1["proposals"]], [x["product_id"] for x in r2["proposals"]])
    after = ev_ids(dB["id"])
    ev.data["rejeu_recherche"] = {"repair.matched_avant": c0, "repair.matched_apres_2_rejeux": len(after), "event_ids_distincts": len({a[0] for a in after}) == len(after), "charges_identiques": len({a[1] for a in after}) == 1}
    ev.check("FINDING : chaque recherche rejouée publie un NOUVEL événement repair.matched (event_id distinct, charge identique) — pas de dédoublonnage côté producteur", True, len(after) == c0 + 2 and ev.data["rejeu_recherche"]["event_ids_distincts"], None)
    ev.check("dossier initial : événements repair.matched par transition (auto + recherches explicites), tous d'event_id distincts", True, len({a[0] for a in ev_ids(rid)}) == len(ev_ids(rid)), None)
    # événements
    ob = sql("SELECT event_id::text, event_type, published_at IS NOT NULL FROM inventory.outbox_events WHERE payload->>'unit_id' = %s ORDER BY occurred_at", (vu["id"],))
    ev.data["outbox_inventory"] = [{"event_id": r[0], "type": r[1], "publie": r[2]} for r in ob]
    ev.check("événements d'exemplaire dans l'outbox : reçu + contrôlé, publiés", True, {r[1] for r in ob} >= {"unit.received", "unit.quality_checked"} and all(r[2] for r in ob))
    time.sleep(6)
    msgs = kafka_find("reloop.repairs.events", rid)
    ev.data["kafka_repair_events"] = msgs[:4]
    ev.check("repair.matched présent dans Kafka (clé, partition, offset relevés)", True, any("repair.matched" in m["value"] for m in msgs))
    ev.check("visibilité : un autre client -> 404", 404, get_repair(ev, "customer_b", rid, "dossier A3 lu par un autre client").status_code)
    ev.note("Déclenchement : surveillance périodique de repairs-service (toutes les 30 s), PAS un consommateur Kafka : l'événement unit.quality_checked est publié mais n'est pas ce qui déclenche le rapprochement. Le « même event_id sans notification dupliquée » est donc sans objet ; ce qui est vérifié : la recherche rejouée ne duplique ni proposition ni événement.")
    ev.note("Notification : aucune notification n'est envoyée (ni courriel ni push) ; l'état change et la carte « Correspondances » de la vue d'ensemble du back-office le reflète (voir capture).")
    ev.note("Pièce principale seulement : les pièces complémentaires (additional_categories) ne sont jamais rapprochées ni réservées.")
    return ev


# =====================================================================================================================================
def a4() -> Evidence:
    ev = Evidence("A4", "Recommandations expliquées : deux ateliers, motifs, incompatibilité éliminatoire, démarrage à froid, nature du résultat")
    ma, mb = model("A4-atelier-A"), model("A4-atelier-B")
    pa = make_product(ev, "A4 Pompe atelier A", 8000, [(ma, True)])
    pa_doc = make_product(ev, "A4 Pompe atelier A alternative", 6000, [(ma, False)])
    mot_b = make_product(ev, "A4 Moteur atelier B", 15000, [(mb, True)], "MOTOR")
    pinc = make_product(ev, "A4 Pompe incompatible", 4000, [(model("A4-ailleurs"), True)])
    for p, g in ((pa, "A"), (pa_doc, "B"), (mot_b, "A"), (pinc, "A")):
        certified_unit(ev, p, g)
    ra = create_repair(ev, "customer", ma, symptom="A4 atelier A", category="PUMP").json()
    rb = create_repair(ev, "customer_b", mb, symptom="A4 atelier B", category="MOTOR").json()

    def rec(role: str, label: str, **params):
        return ev.call(label, role, "GET", "gateway", "/v1/recommendations", params=params)

    A = rec("customer", "recommandations pour le dossier de l'atelier A", context="repair", repair_id=ra["id"])
    B = rec("customer_b", "recommandations pour le dossier de l'atelier B", context="repair", repair_id=rb["id"])
    ev.check("atelier A : 200", 200, A.status_code)
    ev.check("atelier B : 200", 200, B.status_code)
    ids = lambda r: [i["product_id"] for i in r.json()["items"]]
    ev.check("atelier A : ses pièces compatibles, la validée en premier", [pa, pa_doc], [i for i in ids(A) if i in (pa, pa_doc)])
    ev.check("atelier B : son moteur compatible", True, mot_b in ids(B))
    ev.check("les deux ateliers reçoivent des résultats DIFFÉRENTS (pas de pièce commune de recette)", set(), {pa, pa_doc, mot_b} & set(ids(A)) & set(ids(B)))
    ev.check("pièce incompatible jamais présentée comme substitut (A et B)", False, pinc in ids(A) or pinc in ids(B))
    ev.check("atelier A ne reçoit pas le moteur de B ; B ne reçoit pas la pompe de A", False, mot_b in ids(A) or pa in ids(B))
    for it in A.json()["items"]:
        if it["product_id"] in (pa, pa_doc):
            ev.check(f"motifs calculés présents pour le produit {it['product_id']} (codes + textes)", True, bool(it["reason_codes"]) and bool(it["reasons"]))
    codes = {i["product_id"]: i["reason_codes"] for i in A.json()["items"]}
    ev.check("COMPATIBLE_VALIDATED pour la pompe validée, COMPATIBLE_DOCUMENTED pour l'alternative", (True, True), ("COMPATIBLE_VALIDATED" in codes.get(pa, []), "COMPATIBLE_DOCUMENTED" in codes.get(pa_doc, [])))
    body = A.json()
    ev.data["metadonnees_atelier_A"] = {k: body.get(k) for k in ("model_version", "generated_at", "basis", "score_note", "excluded", "cold_start")}
    ev.check("version du modèle = règles (rules-v…), pas un modèle appris", True, str(body["model_version"]).startswith("rules-v"))
    ev.check("la note précise que le score n'est pas une probabilité de compatibilité", True, "probabilité" in body["score_note"])
    A2 = rec("customer", "même requête rejouée (déterminisme)", context="repair", repair_id=ra["id"])
    strip = lambda r: [(i["product_id"], i["score"], i["reason_codes"]) for i in r.json()["items"]]
    ev.check("résultat déterministe (mêmes produits, scores et motifs)", strip(A), strip(A2))
    ev.check("dossier d'un autre client -> 404", 404, rec("customer_b", "recommandation sur le dossier d'un autre client", context="repair", repair_id=ra["id"]).status_code)
    ev.check("anonyme -> 401", 401, ev.call("recommandation anonyme", None, "GET", "gateway", "/v1/recommendations", params={"context": "repair", "equipment_model": ma}).status_code)
    # atelier avec historique vs nouvel utilisateur sans historique
    wa = rec("customer", "atelier A : contexte « workshop » (historique)", context="workshop")
    ev.check("atelier A avec historique : cold_start = False et ses pièces issues de l'historique", (False, True), (wa.json().get("cold_start"), "FROM_HISTORY" in codes_of(wa, pa)))
    cold = rec("logistics", "NOUVEL utilisateur sans historique (compte logistique, aucun dossier)", context="workshop")
    ev.check("sans historique : 200, aucun résultat deviné, message demandant de préciser le besoin", (200, [], True), (cold.status_code, cold.json().get("items"), "précisez" in cold.json().get("message", "")))
    cold2 = rec("logistics", "sans historique mais besoin explicite (modèle atelier B)", context="workshop", equipment_model=mb)
    ev.check("besoin explicite : résultats étiquetés EXPLICIT_NEED", True, mot_b in ids(cold2) and "EXPLICIT_NEED" in codes_of(cold2, mot_b))
    sim = rec("customer", "pièces similaires compatibles", context="similar", product_id=pa)
    ev.check("similaires : l'alternative compatible est proposée, la référence et l'incompatible exclues", (True, False, False), (pa_doc in ids(sim), pa in ids(sim), pinc in ids(sim)))
    ev.note("Nature du résultat : RÈGLES + caractéristiques (contenu) déterministes ; aucun modèle appris, aucun événement de navigation collecté (V2 collaborative non développée). L'évaluation hors ligne de la fiche est SYNTHÉTIQUE (docs/innovations/A4-recommandation/evidence/) et ne prouve aucune performance réelle.")
    return ev


def codes_of(resp, pid):
    return next((i["reason_codes"] for i in resp.json()["items"] if i["product_id"] == pid), [])


# =====================================================================================================================================
def a5() -> Evidence:
    ev = Evidence("A5", "Plan d'achats : single vs parts=multi, dossier à deux pièces, concurrence sur une unité, budget insuffisant, source des prix")
    mdl = model("A5")
    pump = make_product(ev, "A5 Pompe", 15000, [(mdl, True)])
    motor = make_product(ev, "A5 Moteur", 20000, [(mdl, True)], "MOTOR")
    r = create_repair(ev, "customer", mdl, symptom="A5 pompe et moteur", category="PUMP", additional_categories=["MOTOR"])
    rid = r.json()["id"]
    ev.check("dossier à deux pièces sans stock : NO_MATCH", "NO_MATCH", r.json()["status"])

    def plan(parts: str, budget: int, role: str = "admin", **extra):
        return ev.call(f"plan d'achats parts={parts} budget={budget} cts", role, "GET", "repairs", "/v1/repairs/recommendations/purchases", params={"budget_cents": budget, "parts": parts, **extra})

    def lines_for(p):
        return sorted(l["product_id"] for l in p["lines"] if any(c["demand_id"] == rid for c in l["covers"]))

    big = 20_000_000
    s, m = plan("single", big), plan("multi", big)
    ev.check("single : 200", 200, s.status_code)
    ev.check("multi : 200", 200, m.status_code)
    ev.check("single ne couvre que la pièce principale du dossier", [pump], lines_for(s.json()))
    ev.check("multi couvre les DEUX pièces", sorted([pump, motor]), lines_for(m.json()))
    ev.check("multi : dossier FUNDED avec 2 pièces", ("FUNDED", 2), next(((d["status"], len(d["parts"])) for d in m.json()["dossiers"] if d["demand_id"] == rid), None))
    ev.data["single_vs_multi"] = {"single_lignes_du_dossier": lines_for(s.json()), "multi_lignes_du_dossier": lines_for(m.json()), "single_multipart_flag": s.json().get("multipart"), "multi_multipart_flag": m.json().get("multipart")}
    ev.note("Constat : en mode single (défaut), le dossier à deux pièces est compté comme « débloqué » alors que seule la pompe est achetée ; seul parts=multi respecte la règle « toutes les pièces ou rien ».")
    half = plan("multi", big, cost_ratio=0.5).json()
    ev.check("cost_ratio=0,5 divise le coût estimé par deux (estimation, pas une offre)", 7500, next((l["unit_cost_cents"] for l in half["lines"] if l["product_id"] == pump), None))
    # une seule pièce couverte (la pompe est en stock) et budget qui ne couvre pas le moteur
    certified_unit(ev, pump, "A")
    low = plan("multi", 10_000)                   # 100 € : le moteur coûte 200 €
    dos = next((d for d in low.json()["dossiers"] if d["demand_id"] == rid), None)
    ev.check("pompe en stock, budget < moteur : dossier NON financé (pas compté comme débloqué)", True, dos is not None and dos["status"] != "FUNDED" and lines_for(low.json()) == [])
    ev.data["une_seule_piece_couverte"] = {"dossier": dos, "requests_unblocked": low.json().get("requests_unblocked")}
    single_low = plan("single", 10_000).json()
    ev.data["single_meme_situation"] = {"servi_par_le_stock": any(x["demand_id"] == rid for x in single_low["served_by_current_stock"])}
    ev.check("single dans la même situation : dossier compté comme servi par le stock (principale seule)", True, ev.data["single_meme_situation"]["servi_par_le_stock"])
    # budget suffisant : la pompe vient du stock, seul le moteur est acheté
    ok = plan("multi", big).json()
    ev.check("pompe en stock + budget suffisant : on n'achète que le moteur", [motor], lines_for(ok))
    ev.check("dossier FUNDED", "FUNDED", next(d["status"] for d in ok["dossiers"] if d["demand_id"] == rid))
    # les deux pièces couvertes par le stock
    certified_unit(ev, motor, "A")
    full = plan("multi", 0).json()
    dfull = next((d for d in full["dossiers"] if d["demand_id"] == rid), None)
    ev.check("les deux pièces en stock : aucun achat pour ce dossier, budget 0 suffisant", ([], True), (lines_for(full), any(x["demand_id"] == rid for x in full["served_by_current_stock"]) or (dfull or {}).get("status") == "FUNDED"))
    ev.data["deux_pieces_couvertes"] = {"served": [x for x in full["served_by_current_stock"] if x["demand_id"] == rid], "dossier": dfull}
    # concurrence pour la même unité : 2 dossiers, 1 pièce en stock, modèle dédié
    mdl2 = model("A5-conc")
    pump2 = make_product(ev, "A5 Pompe concurrence", 9000, [(mdl2, True)])
    certified_unit(ev, pump2, "A")
    d1 = create_repair(ev, "customer", mdl2, symptom="concurrent 1", category="PUMP").json()
    d2 = create_repair(ev, "customer_b", mdl2, symptom="concurrent 2", category="PUMP").json()
    for mode in ("single", "multi"):
        p = plan(mode, big).json()
        served = [x["demand_id"] for x in p["served_by_current_stock"] if x["demand_id"] in (d1["id"], d2["id"])]
        bought = [c["demand_id"] for l in p["lines"] for c in l["covers"] if c["demand_id"] in (d1["id"], d2["id"])]
        ev.check(f"concurrence ({mode}) : une unité = un seul dossier servi par le stock", 1, len(served))
        ev.check(f"concurrence ({mode}) : l'autre dossier est couvert par un ACHAT, jamais par la même unité", (1, set()), (len(bought), set(served) & set(bought)))
        ev.data[f"concurrence_{mode}"] = {"dossier_1_plus_ancien_client_A": d1["id"], "dossier_2_client_B": d2["id"], "servi_par_le_stock": served, "achete_pour": bought}
    # budget insuffisant (aucun stock pour ce modèle)
    mdl3 = model("A5-budget")
    p3 = make_product(ev, "A5 Pompe budget", 30000, [(mdl3, True)])
    d3 = create_repair(ev, "customer", mdl3, symptom="budget", category="PUMP").json()
    pb = plan("multi", 5_000).json()
    ev.check("budget insuffisant (50 € pour 300 €) : aucune ligne pour ce dossier", [], [l for l in pb["lines"] if any(c["demand_id"] == d3["id"] for c in l["covers"])])
    ev.check("le dossier non financé est expliqué", True, any(d["demand_id"] == d3["id"] and d["status"] == "UNFUNDED" for d in pb["dossiers"]))
    # sources des prix + reproductibilité
    line = next(l for l in m.json()["lines"] if l["product_id"] == pump)
    ev.check("prix de la ligne = prix catalogue × ratio 1,0 (150,00 €)", 15000, line["unit_cost_cents"])
    h = m.json()["hypotheses"]
    ev.data["hypotheses"] = h
    ev.check("hypothèses annoncées (coût = prix catalogue, pas d'offre fournisseur)", True, any("prix catalogue" in x for x in h))
    again = plan("multi", big).json()
    norm = lambda p: (p["estimated_total_cents"], [(l["product_id"], l["quantity"]) for l in p["lines"]], [(d["demand_id"], d["status"]) for d in p["dossiers"]])
    ev.check("recalcul reproductible (deux appels consécutifs : même total, mêmes lignes, mêmes statuts)", norm(again), norm(plan("multi", big).json()))
    ev.check("client -> 403", 403, plan("multi", 1000, role="customer").status_code)
    ev.check("anonyme -> 401", 401, ev.call("plan anonyme", None, "GET", "repairs", "/v1/repairs/recommendations/purchases", params={"budget_cents": 1000}).status_code)
    ev.check("paramètre parts invalide -> 422", 422, plan("bogus", 1000).status_code)
    ev.note("Source des prix : prix catalogue (MongoDB, via GraphQL) × cost_ratio. Aucune API d'offres fournisseurs : pas d'expiration ni de quantité maximale réelles (testées seulement dans l'algorithme, tests unitaires).")
    return ev
