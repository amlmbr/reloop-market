"""Évaluation HORS LIGNE des recommandations de pièces (A4, V1) sur des données SYNTHÉTIQUES, avec découpage TEMPOREL (aucune fuite du futur).

ATTENTION — ce que cette évaluation prouve et ne prouve pas :
  * elle prouve que la chaîne (éligibilité -> score -> diversité) fonctionne, que le taux de violation d'éligibilité est NUL, et que l'ordre produit est cohérent avec les achats futurs
    DANS UN MONDE SIMULÉ où seules les pièces compatibles et en stock peuvent être acquises ;
  * elle NE prouve PAS une performance réelle : le générateur choisit les achats selon la compatibilité (le signal que V1 exploite), donc V1 y est avantagée par construction.
    Aucun apprentissage « significatif » n'est revendiqué à partir de ces fixtures ; la comparaison utile est avec la popularité seule, pas un score absolu.

Définition de la pertinence : un produit est PERTINENT pour une requête s'il a été effectivement acquis (proposition acceptée) pour cette requête dans la fenêtre de TEST.
  * requête « repair »  : (atelier, semaine de test, modèle) -> pertinent = le produit acquis ;
  * requête « workshop » : (atelier) à la coupure -> pertinent = ensemble des produits acquis par l'atelier pendant toute la fenêtre de test ; entrée = historique d'APPRENTISSAGE seul.
Mesures : Precision@K, Recall@K, NDCG@K (pertinence binaire), couverture (part des produits éligibles jamais recommandés), taux de violation (pièce recommandée incompatible, sans stock ou non publiée).

Usage :  python eval/eval_recommendations.py [--seeds 5] [--out chemin.json]   (aucune base ni réseau ; résultats déterministes pour une graine donnée)
"""
from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.part_recommendations import Need, history_need, norm, popularity_signal, recommend  # noqa: E402

CATS = ["PUMP", "ELECTRONIC_BOARD", "MOTOR", "SENSOR", "ACCESSORY"]
NOW = datetime(2026, 11, 6, tzinfo=timezone.utc)
KS = (3, 5, 10)
WEEKS, TRAIN_WEEKS = 24, 16


def make_world(seed: int) -> dict:
    r = random.Random(seed)
    models = [f"Machine {chr(65 + i)}" for i in range(12)]
    products, stock = [], {}
    for pid in range(1, 41):
        comp = r.sample(models, r.randint(1, 4))
        products.append({"productId": pid, "sku": f"P{pid:03d}", "name": f"Pièce {pid}", "category": r.choice(CATS), "priceCents": r.randint(2000, 30000), "status": "ACTIVE", "lifecycle": "PUBLISHED",
                         "compatibility": [{"equipmentModel": m, "validated": r.random() < 0.7} for m in comp]})
        stock[pid] = [{"id": f"u{pid}", "status": "IN_STOCK", "grade": r.choice("AAB" + "BC"), "serial_number": f"S{pid}", "certified_at": "2026-01-01"}] if r.random() < 0.85 else []
    # produits pièges : populaires mais inéligibles (non publié, archivé) -> mesurent le taux de violation de la popularité seule
    products.append({"productId": 41, "sku": "P041", "name": "Pièce brouillon", "category": "PUMP", "priceCents": 4000, "status": "ACTIVE", "lifecycle": "DRAFT",
                     "compatibility": [{"equipmentModel": m, "validated": True} for m in models[:6]]})
    stock[41] = [{"id": "u41", "status": "IN_STOCK", "grade": "A", "serial_number": "S41", "certified_at": "2026-01-01"}]
    workshops = []
    for w in range(60):
        fleet = r.sample(models, r.choice([2, 2, 3]))
        workshops.append({"id": w, "fleet": fleet, "rate": r.choice([0.15, 0.3, 0.45])})
    # historique d'achats : le choix favorise la compatibilité validée, le grade, et un attachement préférentiel (les pièces déjà choisies le sont plus souvent)
    events, bought = [], {p["productId"]: 0 for p in products}
    for week in range(WEEKS):
        for w in workshops:
            if r.random() > w["rate"]:
                continue
            model = r.choices(w["fleet"], weights=[1 / (i + 1) for i in range(len(w["fleet"]))])[0]
            cands = []
            for p in products:
                if p["lifecycle"] != "PUBLISHED" or not stock[p["productId"]]:
                    continue
                c = next((c for c in p["compatibility"] if c["equipmentModel"] == model), None)
                if c is None:
                    continue
                g = stock[p["productId"]][0]["grade"]
                cands.append((p["productId"], (3.0 if c["validated"] else 1.0) * {"A": 1.5, "B": 1.2, "C": 1.0}[g] * (1 + 0.3 * bought[p["productId"]])))
            if not cands:
                continue
            pid = r.choices([c[0] for c in cands], weights=[c[1] for c in cands])[0]
            bought[pid] += 1
            events.append({"week": week, "workshop": w["id"], "model": model, "product": pid})
    return {"models": models, "products": products, "stock": stock, "workshops": workshops, "events": events}


def dcg(rels: list[int]) -> float:
    return sum(rel / math.log2(i + 2) for i, rel in enumerate(rels))


def metrics(ranked: list[int], relevant: set[int], k: int) -> tuple[float, float, float]:
    top = ranked[:k]
    hits = [1 if p in relevant else 0 for p in top]
    prec = sum(hits) / k
    rec = sum(hits) / len(relevant) if relevant else 0.0
    ideal = dcg([1] * min(k, len(relevant)))
    return prec, rec, (dcg(hits) / ideal if ideal else 0.0)


def violates(pid: int, world: dict, model: str | None) -> bool:
    p = next(x for x in world["products"] if x["productId"] == pid)
    if p["lifecycle"] != "PUBLISHED" or p["status"] != "ACTIVE" or not world["stock"][pid]:
        return True
    return model is not None and not any(c["equipmentModel"] == model for c in p["compatibility"])


def evaluate(seed: int) -> dict:
    w = make_world(seed)
    train = [e for e in w["events"] if e["week"] < TRAIN_WEEKS]
    test = [e for e in w["events"] if e["week"] >= TRAIN_WEEKS]
    counts: dict[int, int] = {}
    for e in train:
        counts[e["product"]] = counts.get(e["product"], 0) + 1
    pop_rank = [pid for pid, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]
    for p in w["products"]:                                      # produits jamais achetés en apprentissage : ajoutés à la fin (ordre stable)
        if p["productId"] not in counts:
            pop_rank.append(p["productId"])
    pop = popularity_signal(counts)
    by_pid = {p["productId"]: p for p in w["products"]}
    out: dict[str, dict] = {}

    def add(method: str, ctx: str, k: int, vals: tuple[float, float, float]):
        d = out.setdefault(f"{ctx}|{method}|{k}", {"p": [], "r": [], "n": []})
        d["p"].append(vals[0]); d["r"].append(vals[1]); d["n"].append(vals[2])

    viol = {}
    recommended: dict[str, set[int]] = {}

    # ---- requêtes « repair » : (atelier, modèle) de la fenêtre de test -------------------------------------------------------------------------
    for e in test:
        need = Need(models={norm(e["model"]): 1.0}, explicit=True)
        v1 = [i["product_id"] for i in recommend("repair", need, w["products"], w["stock"], pop, limit=20, now=NOW)["items"]]
        popular_all = pop_rank                                    # (a) popularité seule, sans aucune éligibilité
        popular_elig = [pid for pid in pop_rank if not violates(pid, w, e["model"])]   # (b) popularité filtrée par éligibilité
        for name, ranked in (("popularite_seule", popular_all), ("popularite+eligibilite", popular_elig), ("V1_regles", v1)):
            for k in KS:
                add(name, "repair", k, metrics(ranked, {e["product"]}, k))
            top = ranked[:5]
            vk = viol.setdefault(name, [0, 0])
            vk[0] += sum(violates(pid, w, e["model"]) for pid in top)
            vk[1] += len(top)
            recommended.setdefault(name, set()).update(top)

    # ---- requêtes « workshop » : historique d'apprentissage -> achats de toute la fenêtre de test --------------------------------------------------
    for ws in w["workshops"]:
        relevant = {e["product"] for e in test if e["workshop"] == ws["id"]}
        hist = [e for e in train if e["workshop"] == ws["id"]]
        if not relevant:
            continue
        hist_models = [(e["model"], 1) for e in sorted(hist, key=lambda e: -e["week"])]
        if hist_models:
            v1 = [i["product_id"] for i in recommend("workshop", history_need(hist_models), w["products"], w["stock"], pop, limit=20, now=NOW)["items"]]
            cold = False
        else:
            v1, cold = [], True                                   # démarrage à froid : V1 ne devine pas (aucune recommandation, annoncé) -> compté séparément
        if cold:
            out.setdefault("workshop_cold_start_without_need", {"n": 0})["n"] += 1
            continue
        for name, ranked in (("popularite_seule", pop_rank), ("V1_regles", v1)):
            for k in KS:
                add(name, "workshop", k, metrics(ranked, relevant, k))

    result: dict = {"seed": seed, "events_train": len(train), "events_test": len(test), "metrics": {}, "violation_rate_top5_repair": {}, "coverage_repair": {}}
    eligible_universe = {p["productId"] for p in w["products"] if not violates(p["productId"], w, None)}
    for key, d in out.items():
        if "|" not in key:
            result[key] = d["n"]
            continue
        result["metrics"][key] = {"precision": round(statistics.fmean(d["p"]), 4), "recall": round(statistics.fmean(d["r"]), 4), "ndcg": round(statistics.fmean(d["n"]), 4), "queries": len(d["p"])}
    for name, (bad, tot) in viol.items():
        result["violation_rate_top5_repair"][name] = round(bad / tot, 4) if tot else None
    for name, s in recommended.items():
        result["coverage_repair"][name] = round(len(s & eligible_universe) / len(eligible_universe), 4)
    return result


def aggregate(runs: list[dict]) -> dict:
    keys = runs[0]["metrics"].keys()
    agg: dict = {"seeds": [r["seed"] for r in runs], "metrics": {}, "violation_rate_top5_repair": {}, "coverage_repair": {}}
    for k in keys:
        agg["metrics"][k] = {m: {"mean": round(statistics.fmean(r["metrics"][k][m] for r in runs), 4),
                                 "std": round(statistics.pstdev([r["metrics"][k][m] for r in runs]), 4)} for m in ("precision", "recall", "ndcg")}
    for name in runs[0]["violation_rate_top5_repair"]:
        agg["violation_rate_top5_repair"][name] = round(statistics.fmean(r["violation_rate_top5_repair"][name] for r in runs), 4)
        agg["coverage_repair"][name] = round(statistics.fmean(r["coverage_repair"][name] for r in runs), 4)
    agg["events_test_mean"] = round(statistics.fmean(r["events_test"] for r in runs), 1)
    agg["workshop_cold_start_without_need_mean"] = round(statistics.fmean(r.get("workshop_cold_start_without_need", 0) for r in runs), 1)
    return agg


def markdown(agg: dict) -> str:
    L = ["# A4 — Résultats de l'évaluation hors ligne (données SYNTHÉTIQUES)", "",
         f"Graines : {agg['seeds']} · événements de test par graine ≈ {agg['events_test_mean']} · découpage temporel : semaines 1–{TRAIN_WEEKS} apprentissage, {TRAIN_WEEKS + 1}–{WEEKS} test.", "",
         "> Le générateur favorise la compatibilité, signal exploité par V1 : ces chiffres valident la chaîne et l'éligibilité, **pas** une performance réelle.", "",
         "| Requête | Méthode | K | Precision@K | Recall@K | NDCG@K |", "|---|---|---|---|---|---|"]
    for key, m in agg["metrics"].items():
        ctx, name, k = key.split("|")
        L.append(f"| {ctx} | {name} | {k} | {m['precision']['mean']} ± {m['precision']['std']} | {m['recall']['mean']} ± {m['recall']['std']} | {m['ndcg']['mean']} ± {m['ndcg']['std']} |")
    L += ["", "| Méthode (requête repair, top 5) | Taux de violation d'éligibilité | Couverture des pièces éligibles |", "|---|---|---|"]
    for name, v in agg["violation_rate_top5_repair"].items():
        L.append(f"| {name} | {v} | {agg['coverage_repair'][name]} |")
    L += ["", f"Ateliers de test sans historique ni besoin indiqué (V1 ne recommande rien et le dit) : ≈ {agg['workshop_cold_start_without_need_mean']} par graine, exclus des métriques « workshop »."]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--out", type=str, default="")
    a = ap.parse_args()
    runs = [evaluate(s) for s in range(1, a.seeds + 1)]
    agg = aggregate(runs)
    md = markdown(agg)
    sys.stdout.reconfigure(encoding="utf-8")
    print(md)
    if a.out:
        Path(a.out).write_text(json.dumps({"generated_at": datetime.now(timezone.utc).isoformat(), "kind": "synthetic-offline", **agg}, ensure_ascii=False, indent=2), encoding="utf-8")
        Path(a.out).with_suffix(".md").write_text(md, encoding="utf-8")
