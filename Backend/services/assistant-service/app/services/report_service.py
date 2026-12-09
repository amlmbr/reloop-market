"""Génération d'un rapport : calcul déterministe, exports générés puis RELUS, enregistrement atomique. Utilisé par l'API, les outils de l'assistant et (étape D) les automatisations."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from . import exports, reporting

SECTION_NAMES = ("orders", "repairs", "low_stock")


async def generate_and_store(gw: Any, repo: Any, owner: str, token: str, kind: str, period: str | None, *, filters: dict | None = None, start: datetime | None = None,
                             end: datetime | None = None, sections: tuple[str, ...] = SECTION_NAMES, formats: tuple[str, ...] = exports.FORMATS, trigger: str = "user",
                             correlation_id: str | None = None, now: datetime | None = None, period_ref: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    report = await reporting.build_report(gw, token, kind, period, now, filters, start, end, sections, period_ref)
    files = exports.render_all(report, formats)
    stored = await repo.save_report(owner, report, files, trigger, correlation_id)
    stored["suggested_actions"] = reporting.draft_actions(report)         # brouillons : non persistés, rien n'est exécuté
    return stored
