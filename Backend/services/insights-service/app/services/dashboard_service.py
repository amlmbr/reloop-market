"""Cas d'usage du tableau de bord : résumé d'indicateurs, série de ventes, état du pipeline, alertes.

Le service décide (période, fraîcheur, validation) ; le dépôt ne fait que lire le schéma `analytics`. Aucune valeur n'est inventée : si le pipeline n'a rien produit,
l'indicateur porte `available=false`.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ..core.config import Settings
from ..repositories.analytics_repository import ALERT_TYPES, Repository
from .indicators import build_indicators, default_range


class DashboardService:
    def __init__(self, repo: Repository, settings: Settings):
        self.repo, self.settings = repo, settings

    def summary(self, hours: int) -> dict:
        end = datetime.now(timezone.utc)
        start = end - timedelta(hours=hours)
        snap = self.repo.snapshot(start, end)
        lines = self.repo.low_stock_lines(20) if "process" in snap.pipeline else []
        return {"indicators": build_indicators(snap, start, end, datetime.now(timezone.utc), self.settings.stale_after_seconds),
                "low_stock_products": [{"product_id": x["product_id"], "warehouse_id": x["warehouse_id"], "quantity_on_hand": max(x["on_hand"], 0),
                                        "quantity_reserved": max(x["reserved"], 0), "quantity_available": x["available"], "reorder_threshold": 5, "is_low": True} for x in lines]}

    def sales_series(self, from_: datetime | None, to: datetime | None) -> list[dict]:
        """Lève ValueError si la période est incohérente ou trop longue (la route la traduit en 422)."""
        start, end = default_range(from_, to, self.settings.max_range_days)
        return [{"hour": x["hour"].isoformat(), "orders": x["orders"], "revenue_cents": x["revenue_cents"]} for x in self.repo.sales_series(start, end)]

    def pipeline(self) -> dict:
        now = datetime.now(timezone.utc)
        out = {}
        for name, st in self.repo.pipeline_status().items():
            beat = st.get("heartbeat_at")
            age = (now - beat).total_seconds() if beat else None
            out[name] = {"last_batch_id": st["last_batch_id"], "last_event_time": st["last_event_time"].isoformat() if st["last_event_time"] else None,
                         "processed_at": st["processed_at"].isoformat(), "age_seconds": round(age, 1) if age is not None else None,
                         "data_age_seconds": round((now - st["processed_at"]).total_seconds(), 1) if st["last_batch_id"] >= 0 else None,
                         "stale": age is None or age > self.settings.stale_after_seconds,
                         "events_valid": st["events_valid"], "events_invalid": st["events_invalid"], "events_duplicate": st["events_duplicate"], "events_late": st["events_late"]}
        return {"available": any(p["last_batch_id"] >= 0 for p in out.values()), "pipelines": out}

    def alerts(self, kind: str | None) -> list[dict]:
        """Lève ValueError si le type d'alerte est inconnu (la route la traduit en 422)."""
        if kind is not None and kind not in ALERT_TYPES:
            raise ValueError(f"valeurs : {', '.join(ALERT_TYPES)}")
        return [{**x, "raised_at": x["raised_at"].isoformat()} for x in self.repo.alerts(kind)]
