"""Référentiels métier du catalogue : SECTEURS, CATÉGORIES et NATURES de produit. Ce sont des données (collection MongoDB `referentials`), pas du code : un administrateur
ajoute un secteur sans redéployer. Les valeurs ci-dessous ne sont que l'AMORÇAGE : posées une fois si elles manquent, jamais réécrites ensuite.

`priority` ordonne l'affichage (petit = d'abord) : ReLoop Market accueille plusieurs secteurs, avec priorité à l'automobile et à l'aéronautique, sans exclure les autres.
Un secteur présent au référentiel dit que la plateforme peut l'ACCUEILLIR, pas qu'elle a des produits : `product_count` le précise à part."""
from __future__ import annotations

import logging
import re
import time
from typing import Any, Protocol

from ..exceptions import Conflict, NotFound, ValidationFailure

log = logging.getLogger("reloop.catalog")

KINDS = ("sector", "category", "nature")
CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
CACHE_SECONDS = 15.0


def _entry(kind: str, code: str, label: str, label_en: str, priority: int) -> dict[str, Any]:
    return {"_id": f"{kind}:{code}", "kind": kind, "code": code, "label": label, "label_en": label_en, "priority": priority, "active": True}


DEFAULTS: tuple[dict[str, Any], ...] = (
    _entry("sector", "automotive", "Automobile", "Automotive", 10),
    _entry("sector", "aeronautics", "Aéronautique civile", "Civil aerospace", 20),
    _entry("sector", "industrial", "Industrie et maintenance", "Industry and maintenance", 30),
    _entry("sector", "rail", "Ferroviaire", "Rail", 25),
    _entry("sector", "maritime", "Maritime et naval", "Maritime and naval", 26),
    _entry("sector", "home_appliances", "Électroménager", "Home appliances", 40),
    _entry("sector", "agriculture", "Agriculture", "Agriculture", 50),
    _entry("sector", "construction", "Construction", "Construction", 60),
    _entry("sector", "other", "Autres secteurs", "Other sectors", 900),
    _entry("category", "pump", "Pompes", "Pumps", 10),
    _entry("category", "electronic_board", "Cartes électroniques", "Electronic boards", 20),
    _entry("category", "motor", "Moteurs", "Motors", 30),
    _entry("category", "sensor", "Capteurs", "Sensors", 40),
    _entry("category", "accessory", "Accessoires", "Accessories", 50),
    _entry("nature", "part", "Pièce", "Part", 10),
    _entry("nature", "motor", "Moteur", "Motor", 20),
    _entry("nature", "equipment", "Équipement", "Equipment", 30),
    _entry("nature", "material", "Matériel", "Material", 40),
)


class ReferentialStore(Protocol):
    async def all(self) -> list[dict]: ...

    async def add_missing(self, entry: dict) -> None: ...

    async def insert(self, entry: dict) -> None: ...

    async def update(self, key: str, sets: dict) -> dict | None: ...


class MemoryReferentialStore:
    """Référentiels en mémoire : tests unitaires, et repli sûr quand aucun stockage n'est fourni."""

    def __init__(self, entries: tuple[dict, ...] | list[dict] = DEFAULTS):
        self.entries = {e["_id"]: dict(e) for e in entries}

    async def all(self) -> list[dict]:
        return [dict(e) for e in self.entries.values()]

    async def add_missing(self, entry: dict) -> None:
        self.entries.setdefault(entry["_id"], dict(entry))

    async def insert(self, entry: dict) -> None:
        if entry["_id"] in self.entries:
            raise Conflict("ce code existe déjà")
        self.entries[entry["_id"]] = dict(entry)

    async def update(self, key: str, sets: dict) -> dict | None:
        if key not in self.entries:
            return None
        self.entries[key].update(sets)
        return dict(self.entries[key])


class Referentials:
    def __init__(self, store: ReferentialStore | None = None, clock=time.monotonic):
        self.store = store or MemoryReferentialStore()
        self._clock = clock
        self._cache: tuple[float, list[dict]] | None = None

    async def ensure_defaults(self) -> None:
        for entry in DEFAULTS:
            await self.store.add_missing(entry)
        self._cache = None

    async def entries(self, kind: str | None = None) -> list[dict]:
        if self._cache is None or self._clock() - self._cache[0] > CACHE_SECONDS:
            found = await self.store.all()
            if not found:                                   # base neuve jamais amorcée : on amorce plutôt que de refuser toute saisie
                await self.ensure_defaults()
                found = await self.store.all()
            self._cache = (self._clock(), found)
        rows = self._cache[1]
        return sorted((dict(e) for e in rows if kind is None or e["kind"] == kind), key=lambda e: (e["kind"], e["priority"], e["label"]))

    async def require(self, kind: str, code: str) -> str:
        """Le code (en minuscules) s'il désigne une entrée ACTIVE de ce référentiel ; sinon refus qui liste les valeurs possibles."""
        value = (code or "").strip().lower()
        active = [e["code"] for e in await self.entries(kind) if e.get("active", True)]
        if value not in active:
            raise ValidationFailure([f"{kind} : une valeur parmi {', '.join(c.upper() for c in active)}"])
        return value

    async def create(self, kind: str, code: str, label: str, label_en: str | None, priority: int) -> dict:
        code, label = (code or "").strip().lower(), (label or "").strip()
        if kind not in KINDS:
            raise ValidationFailure([f"référentiel inconnu : {kind}"])
        if not CODE_RE.fullmatch(code):
            raise ValidationFailure(["code : 2 à 40 caractères, lettres minuscules, chiffres ou « _ », commençant par une lettre"])
        if not label or len(label) > 80:
            raise ValidationFailure(["label : 1 à 80 caractères"])
        entry = _entry(kind, code, label, (label_en or label).strip()[:80], int(priority))
        await self.store.insert(entry)
        self._cache = None
        return entry

    async def change(self, kind: str, code: str, changes: dict[str, Any]) -> dict:
        sets: dict[str, Any] = {}
        for field in ("label", "label_en"):
            if changes.get(field) is not None:
                value = str(changes[field]).strip()
                if not value or len(value) > 80:
                    raise ValidationFailure([f"{field} : 1 à 80 caractères"])
                sets[field] = value
        if changes.get("priority") is not None:
            sets["priority"] = int(changes["priority"])
        if changes.get("active") is not None:
            sets["active"] = bool(changes["active"])
        updated = await self.store.update(f"{kind}:{code.lower()}", sets)
        if updated is None:
            raise NotFound("entrée de référentiel introuvable")
        self._cache = None
        return updated
