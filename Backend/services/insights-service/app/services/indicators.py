"""Indicateurs du tableau de bord : fonctions pures (testées sans base).

Règle : aucune valeur n'est inventée (si le pipeline n'a rien produit, `available=false`) ; chaque indicateur porte sa définition,
sa période et sa fraîcheur.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from ..repositories.analytics_repository import Snapshot


def default_range(start: datetime | None, end: datetime | None, max_days: int) -> tuple[datetime, datetime]:
    end = end or datetime.now(timezone.utc)
    start = start or end - timedelta(hours=24)
    if start >= end:
        raise ValueError("`from` doit précéder `to`")
    if end - start > timedelta(days=max_days):
        raise ValueError(f"période limitée à {max_days} jours")
    return start, end


def indicator(name: str, definition: str, start: datetime, end: datetime, *, value: float | int | None, unit: str, computed_at: datetime | None, source: str) -> dict:
    return {"name": name, "available": value is not None, "value": value, "unit": unit, "definition": definition,
            "period": {"from": start.isoformat(), "to": end.isoformat()}, "computed_at": computed_at.isoformat() if computed_at else None, "source": source}


def build_indicators(s: Snapshot, start: datetime, end: datetime, now: datetime, stale_after: int) -> list[dict]:
    proc = s.pipeline.get("process")
    ran = proc is not None and proc["last_batch_id"] >= 0  # tant que le pipeline n'a jamais traité de lot, AUCUN chiffre n'est présenté
    at = proc["processed_at"] if ran else None
    beat = proc.get("heartbeat_at") if proc else None
    src = "analytics.* (pipeline Spark)"
    v = lambda x: x if ran else None  # noqa: E731
    total_pay = s.pay_succeeded + s.pay_declined
    lag = (now - beat).total_seconds() if beat else None
    return [
        indicator("orders_created", "Commandes créées : événements order.created uniques (dédupliqués par event_id), comptés par minute de temps événementiel.", start, end,
                  value=v(s.orders), unit="commandes", computed_at=at, source=src),
        indicator("order_value", "Montant des commandes créées (somme des total_cents des order.created), quel que soit le statut de paiement.", start, end,
                  value=v(s.order_value_cents), unit="centimes", computed_at=at, source=src),
        indicator("payments_succeeded", "Paiements acceptés : événements payment.succeeded uniques.", start, end,
                  value=v(s.pay_succeeded), unit="paiements", computed_at=at, source=src),
        indicator("payments_declined", "Paiements refusés : événements payment.declined uniques.", start, end,
                  value=v(s.pay_declined), unit="paiements", computed_at=at, source=src),
        indicator("payment_decline_rate", "Refus ÷ (refus + acceptations) sur la période ; indisponible s'il n'y a eu aucun paiement.", start, end,
                  value=round(100 * s.pay_declined / total_pay, 1) if ran and total_pay else None, unit="%", computed_at=at, source=src),
        indicator("low_stock_references", "Couples référence × entrepôt dont le disponible (physique − réservé, reconstitué depuis les mouvements) est sous le seuil d'alerte du pipeline.", start, end,
                  value=v(s.low_stock_alerts), unit="lignes", computed_at=at, source=src),
        indicator("pipeline_lag", f"Secondes écoulées depuis le dernier signe de vie du pipeline, lot vide compris (au-delà de {stale_after} s : fraîcheur dégradée, le pipeline est arrêté ou bloqué).", start, end,
                  value=round(lag, 1) if lag is not None else None, unit="s", computed_at=beat, source="analytics.pipeline_status"),
    ]
