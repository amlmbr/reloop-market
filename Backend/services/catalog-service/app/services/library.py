"""Règles PURES de la bibliothèque d'images : métadonnées, identité d'une image (par son CONTENU, pour ne pas importer deux fois la même), entrée enregistrée sur une fiche.

Une image de la bibliothèque est partagée : la retirer d'un produit ne supprime ni l'image ni son fichier. Elle n'est supprimée que si plus aucun produit ne l'affiche."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any

from ..exceptions import ValidationFailure
from .images import REPRESENTATIONS
from .referentials import Referentials

URL_PREFIX = "/v1/catalog/images/"
TEXT_LIMITS = {"title": 120, "description": 600, "alt": 300, "license": 200, "credit": 200, "source": 300, "author": 120, "manufacturer": 80, "model": 80}
REQUIRED = ("title", "alt", "license", "credit")
MAX_PAGE_SIZE = 48


def content_id(content: bytes) -> str:
    """Identifiant d'une image : empreinte du fichier NORMALISÉ (réencodé). La même photo envoyée pour deux produits n'existe qu'une fois."""
    return hashlib.sha256(content).hexdigest()[:32]


async def clean_metadata(values: dict[str, Any], refs: Referentials, partial: bool = False) -> dict[str, Any]:
    """Champs texte bornés, représentation connue, secteurs et catégories du référentiel. `partial` : seuls les champs fournis (modification)."""
    out: dict[str, Any] = {}
    for field, limit in TEXT_LIMITS.items():
        if partial and values.get(field) is None:
            continue
        value = str(values.get(field) or "").strip()
        if field in REQUIRED and not value:
            raise ValidationFailure([f"{field} : obligatoire"])
        if len(value) > limit:
            raise ValidationFailure([f"{field} : {limit} caractères au plus"])
        out[field] = value
    if not partial or values.get("representation") is not None:
        if values.get("representation") not in REPRESENTATIONS:
            raise ValidationFailure(["representation : « instance » (exemplaire), « model » (modèle exact) ou « family » (illustration de famille)"])
        out["representation"] = values["representation"]
    for field, kind in (("sectors", "sector"), ("categories", "category")):
        if partial and values.get(field) is None:
            continue
        raw = values.get(field) or []
        codes = [c.strip() for c in (raw.split(",") if isinstance(raw, str) else raw) if c and c.strip()]
        out[field] = sorted({await refs.require(kind, c) for c in codes})
    return out


def new_document(image_id: str, metadata: dict, width: int, height: int, uploaded_by: str) -> dict:
    now = datetime.now(timezone.utc)
    return {"_id": image_id, "path": f"{URL_PREFIX}{image_id}.jpg", **metadata, "source": metadata.get("source") or "Envoyée depuis le back-office",
            "rights_declared": True, "origin": "upload", "uploaded_by": uploaded_by, "width": width, "height": height, "created_at": now, "updated_at": now}


def product_entry(media: dict) -> dict:
    """Ce qui est recopié sur la fiche produit (le contrat public d'une image ne change pas) ; `library_id` relie à la bibliothèque."""
    asset = media["_id"] if media.get("origin") == "seed" else f"UP-{media['_id']}"
    return {"path": media["path"], "alt": media["alt"], "source": media.get("source") or "", "license": media["license"], "is_placeholder": False, "credit": media["credit"],
            "asset_id": asset, "representation": media["representation"], "width": media.get("width"), "height": media.get("height"), "library_id": media["_id"]}


def same_image(entry: dict, image_id: str) -> bool:
    """L'entrée d'une fiche désigne-t-elle cette image ? (lien de bibliothèque, identifiant d'asset, ou adresse du fichier)."""
    return entry.get("library_id") == image_id or entry.get("asset_id") in (image_id, f"UP-{image_id}") or entry.get("path") == f"{URL_PREFIX}{image_id}.jpg"


def public(media: dict, used_by: list[int] | None = None) -> dict:
    return {"id": media["_id"], "path": media["path"], "title": media["title"], "description": media.get("description") or "", "alt": media["alt"],
            "representation": media["representation"], "license": media["license"], "credit": media["credit"], "source": media.get("source") or "", "author": media.get("author") or "",
            "sectors": [s.upper() for s in media.get("sectors", [])], "categories": [c.upper() for c in media.get("categories", [])], "manufacturer": media.get("manufacturer") or "",
            "model": media.get("model") or "", "origin": media.get("origin"), "width": media.get("width"), "height": media.get("height"), "usedBy": used_by or []}
