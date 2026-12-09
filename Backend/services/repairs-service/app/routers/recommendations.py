"""Routes de la recommandation : pièces (A4, /v1/recommendations), produits liés à un panier (/v1/recommendations/basket), plan d'achats (A5)
et prévision (A8) sous /v1/repairs/recommendations/."""
from __future__ import annotations

import uuid
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..security.viewer import Viewer
from ..services.recommendation_service import RecommendationService
from .repairs import READERS


def recs(request: Request) -> RecommendationService:
    return request.app.state.recommendations


def build_recommendations_router(require: Callable) -> APIRouter:
    router = APIRouter()

    # Aide à la décision (extensions A5 et A8) : lecture seule, réservée au personnel (pas aux clients).
    @router.get("/v1/repairs/recommendations/purchases")
    def purchases(budget_cents: int = Query(..., ge=0, le=20_000_000, description="budget d'achat disponible, en centimes"),
                  cost_ratio: float = Query(1.0, ge=0.1, le=2.0, description="coût d'achat estimé = prix catalogue × ce ratio (hypothèse)"),
                  parts: str = Query("single", pattern="^(single|multi)$", description="single : une pièce par dossier (défaut) ; multi : pièces complémentaires prises en compte (allocation exacte)"),
                  v: Viewer = Depends(require("admin", "sales", "analyst", "logistics")), s: RecommendationService = Depends(recs)):
        return s.purchase_plan(v, budget_cents, cost_ratio, multipart=(parts == "multi"))

    @router.get("/v1/repairs/recommendations/forecast")
    def forecast(weeks: int = Query(12, ge=4, le=26), v: Viewer = Depends(require("admin", "sales", "analyst", "logistics")), s: RecommendationService = Depends(recs)):
        return s.forecast(v, weeks)

    # Recommandations de pièces (A4, V1 contenu + règles). Éligibilité stricte d'abord ; le score n'est pas une probabilité de compatibilité.
    @router.get("/v1/recommendations")
    def recommendations(context: str = Query(..., pattern="^(repair|workshop|similar)$"), repair_id: uuid.UUID | None = Query(None), product_id: int | None = Query(None, ge=1),
                        equipment_model: str | None = Query(None, max_length=120), category: str | None = Query(None, pattern="^(PUMP|ELECTRONIC_BOARD|MOTOR|SENSOR|ACCESSORY)$"),
                        budget_cents: int | None = Query(None, ge=1, le=20_000_000), limit: int = Query(10, ge=1, le=20),
                        v: Viewer = Depends(require(*READERS)), s: RecommendationService = Depends(recs)):
        if context == "similar" and product_id is None:
            raise HTTPException(422, "`similar` exige product_id")
        return s.recommendations(v, context, repair_id, product_id, equipment_model, category, budget_cents, limit)

    # « Souvent acheté avec » : modèle appris sur des paniers, filtré par compatibilité et stock.
    @router.get("/v1/recommendations/basket")
    def basket(product_ids: list[int] = Query(..., min_length=1, max_length=50), limit: int = Query(4, ge=1, le=20),
               _: Viewer = Depends(require(*READERS)), s: RecommendationService = Depends(recs)):
        if any(i < 1 for i in product_ids):
            raise HTTPException(422, "product_ids : identifiants positifs")
        return s.basket(product_ids, limit)

    return router
