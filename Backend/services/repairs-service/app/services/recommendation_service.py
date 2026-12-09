"""Cas d'usage de la recommandation et de l'aide à la décision : lire les données (catalogue, stock, dossiers), puis appeler les calculs purs
(basket_model, part_recommendations, purchase_plan, demand_forecast). LECTURE SEULE : rien n'est réservé, acheté ni écrit ici.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from ..clients.neighbours import Neighbours
from ..exceptions import Conflict, NotFound, Upstream
from ..repositories.repair_repository import RepairRepository
from ..security.viewer import Viewer
from .basket_model import BasketModel, load_model
from .demand_forecast import build_forecast, week_start
from .part_recommendations import MAX_LIMIT, Need, history_need, norm, popularity_signal, recommend
from .purchase_plan import Demand, infer_category, plan_purchases, plan_purchases_multipart
from .visibility import load_visible


def applies(products: dict[int, dict], trigger: int, offered: int) -> bool:
    """Même condition que la règle de prix d'orders-service (OfferPricing) : le produit acheté est le plus cher des deux
    (à prix égal, le plus petit identifiant)."""
    if trigger not in products or offered not in products:
        return False
    a, b = products[trigger]["priceCents"], products[offered]["priceCents"]
    return a > b or (a == b and trigger < offered)


class RecommendationService:
    def __init__(self, repo: RepairRepository, neighbours: Neighbours, model: BasketModel | None = None):
        self.repo, self.n = repo, neighbours
        self.model = model or load_model()

    # ---- « souvent acheté avec » (modèle appris sur des paniers) ---------------------------------------------------------------
    def basket(self, product_ids: list[int], limit: int) -> dict:
        """Produits liés à ce panier. Éligibles d'abord (publiés, compatibles avec une même machine qu'un produit du panier, en stock),
        puis classés par le modèle. La remise affichée est celle publiée par orders-service ; le prix facturé est calculé par lui."""
        wanted = list(dict.fromkeys(product_ids))
        products = {p["productId"]: p for p in self.n.products()}
        models = {norm(c["equipmentModel"]) for pid in wanted if pid in products for c in products[pid]["compatibility"]}
        shared = {pid: sorted({c["equipmentModel"] for c in p["compatibility"] if norm(c["equipmentModel"]) in models})
                  for pid, p in products.items() if pid not in wanted}
        model, estimated = self.model.with_new_products({pid: (p["category"], {norm(c["equipmentModel"]) for c in p["compatibility"]}) for pid, p in products.items()})
        scores = model.scores(wanted, [pid for pid, common in shared.items() if common])
        out = {"model_version": self.model.version, "training_data": self.model.data_source, "basket": wanted, "items": [], "offers_available": True,
               "score_note": "Indice de classement appris sur des paniers : ce n'est pas une probabilité d'achat."}
        if not scores:
            return out
        stock = self.n.availability(scores)
        best = sorted((pid for pid in scores if stock.get(pid, 0) > 0), key=lambda pid: (-scores[pid], pid))[: min(limit, MAX_LIMIT)]
        offers: dict[int, dict] = {}
        try:
            for o in self.n.offers(wanted):
                if not applies(products, o["trigger_product_id"], o["offered_product_id"]):
                    continue                        # orders-service ne l'appliquerait pas : ne rien promettre
                kept = offers.get(o["offered_product_id"])
                if kept is None or o["discount_percent"] > kept["discount_percent"]:
                    offers[o["offered_product_id"]] = o
        except Upstream:
            out["offers_available"] = False        # on recommande sans remise plutôt que d'en inventer une
        for pid in best:
            p, offer = products[pid], offers.get(pid)
            out["items"].append({
                "product_id": pid, "sku": p["sku"], "name": p["name"], "category": p["category"], "price_cents": p["priceCents"],
                "score": round(scores[pid], 4), "shared_equipment_models": shared[pid][:3], "estimated": pid in estimated,
                "discount_percent": offer["discount_percent"] if offer else None,
                "with_product_id": offer["trigger_product_id"] if offer else None,
                "discounted_price_cents": p["priceCents"] * (100 - offer["discount_percent"]) // 100 if offer else None})
        return out

    # ---- recommandations de pièces (A4, V1) : ouvertes aux clients (leurs propres données) et au personnel -------------------------------------
    MAX_UNIT_LOOKUPS = 40       # borne des produits dont le stock est lu par requête : l'éligibilité est testée d'abord sur le catalogue, puis sur le stock des seuls candidats

    def recommendations(self, v: Viewer, context: str, repair_id: uuid.UUID | None, product_id: int | None, equipment_model: str | None,
                        category: str | None, budget_cents: int | None, limit: int) -> dict:
        products = self.n.products()
        reference = None
        basis: dict[str, Any] = {}
        if context == "repair":
            model = (equipment_model or "").strip()
            if repair_id is not None:
                with self.repo.connection() as c:
                    row = load_visible(self.repo, c, repair_id, v)  # 404 si le dossier n'est pas visible : mêmes règles que le détail d'un dossier
                model = row["equipment_model"]
                category = category or row["category"]
                budget_cents = budget_cents if budget_cents is not None else row["budget_cents"]
                basis["repair_id"] = str(repair_id)
            if not model:
                raise Conflict("MODEL_REQUIRED", "indiquez un dossier de réparation ou un modèle d'équipement")
            need = Need(models={norm(model): 1.0}, category=category, budget_cents=budget_cents, explicit=True)
            basis["equipment_model"] = model
        elif context == "workshop":
            with self.repo.connection() as c:
                rows = self.repo.workshop_history(c, v.sub)
            if rows:
                need = history_need([(r["equipment_model"], 1) for r in rows], category=category, budget_cents=budget_cents)
                basis["history_requests"] = len(rows)
            else:
                model = (equipment_model or "").strip()
                need = Need(models={norm(model): 1.0} if model else {}, category=category, budget_cents=budget_cents, explicit=bool(model or category))
                basis["history_requests"] = 0
                if model:
                    basis["equipment_model"] = model
        elif context == "similar":
            reference = next((p for p in products if p["productId"] == product_id), None)
            if reference is None:
                raise NotFound()
            need = Need()
            basis["product_id"] = product_id
        else:
            raise Conflict("UNKNOWN_CONTEXT", "contexte inconnu")
        basis["category"] = category
        # pré-sélection sur le catalogue (aucun appel réseau) puis stock des seuls candidats : l'éligibilité réelle est revérifiée par la fonction pure
        models = set(need.models) | ({norm(c["equipmentModel"]) for c in reference.get("compatibility", [])} if reference else set())
        def prefilter(p: dict) -> bool:
            if p.get("status") != "ACTIVE" or p.get("lifecycle") != "PUBLISHED":
                return False
            if reference is not None and p["productId"] == reference["productId"]:
                return False
            if models and not any(norm(c["equipmentModel"]) in models for c in p.get("compatibility", [])):
                return False
            cat = category or (reference.get("category") if reference else None)
            return not cat or p.get("category") == cat
        candidates = [p for p in products if prefilter(p)]
        truncated = len(candidates) > self.MAX_UNIT_LOOKUPS
        candidates = candidates[: self.MAX_UNIT_LOOKUPS]
        units = self.n.certified_units(p["productId"] for p in candidates)
        with self.repo.connection() as c:
            counts = self.repo.accepted_counts(c)
        out = recommend(context, need, candidates, units, popularity_signal(counts), min(limit, MAX_LIMIT), reference=reference)
        out["basis"] = basis
        if truncated:
            out.setdefault("limits", []).append(f"examen limité aux {self.MAX_UNIT_LOOKUPS} premiers candidats du catalogue")
        return out

    # ---- aide à la décision (A5, A8) : réservée au personnel -------------------------------------------------------------------
    UNMET_STATES = ("SUBMITTED", "MATCHED", "NO_MATCH")   # demandes qui attendent encore une pièce (ACCEPTED : déjà servie)

    def _open_demands(self) -> list[Demand]:
        with self.repo.connection() as c:
            rows = self.repo.demand_rows(c, self.UNMET_STATES)
        return [Demand(id=str(r["id"]), equipment_model=r["equipment_model"], category=r["category"], budget_cents=r["budget_cents"], created_at=r["created_at"],
                       label=r["requester_label"] or "", additional_categories=tuple(r["additional_categories"] or ())) for r in rows]

    def purchase_plan(self, v: Viewer, budget_cents: int, cost_ratio: float, multipart: bool = False) -> dict:
        if not v.is_staff:
            raise PermissionError("réservé au personnel")
        demands = self._open_demands()
        products = self.n.products()
        wanted = {p["productId"] for p in products if any(c["equipmentModel"] for c in p.get("compatibility", []))}
        available = {pid: len(units) for pid, units in self.n.certified_units(wanted).items()} if demands else {}
        planner = plan_purchases_multipart if multipart else plan_purchases
        out = planner(demands, products, available, budget_cents, datetime.now(timezone.utc), cost_ratio)
        out["generated_at"] = datetime.now(timezone.utc).isoformat()
        return out

    def forecast(self, v: Viewer, weeks: int) -> dict:
        if not v.is_staff:
            raise PermissionError("réservé au personnel")
        products = self.n.products()
        category_of = {p["productId"]: p["category"] for p in products}
        unmet: dict[str, int] = {}
        for d in self._open_demands():
            cat = infer_category(d, products)
            if cat:
                unmet[cat] = unmet.get(cat, 0) + 1
        today = datetime.now(timezone.utc).date()
        first = week_start(today) - timedelta(days=7 * weeks)       # premier lundi de la fenêtre (voir weekly_demand)
        out = build_forecast(self.n.consumed_since(datetime(first.year, first.month, first.day, tzinfo=timezone.utc)), category_of, unmet, today, weeks)
        out["generated_at"] = datetime.now(timezone.utc).isoformat()
        return out
