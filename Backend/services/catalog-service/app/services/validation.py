"""Règles de validation des entrées du catalogue (messages exploitables par l'API ; le validateur MongoDB reste le dernier rempart)."""
from __future__ import annotations

from pydantic import ValidationError

from ..exceptions import ValidationFailure
from ..schemas.product import ATTR_MODELS, Sku


def validate_attributes(category: str, attributes: dict, referenced: bool = False) -> dict:
    """`referenced` : la catégorie a été confirmée au référentiel ; sans schéma propre, ses attributs sont alors libres. Sinon une catégorie inconnue est refusée."""
    model = ATTR_MODELS.get(category)
    if model is None:
        if not referenced:
            raise ValidationFailure([f"catégorie inconnue : {category}"])
        if not isinstance(attributes, dict):          # catégorie ajoutée au référentiel : aucun champ inventé n'est exigé
            raise ValidationFailure(["attributes : un objet est attendu"])
        return attributes
    try:
        return model.model_validate(attributes).model_dump()
    except ValidationError as e:
        raise ValidationFailure([f"attributes.{'.'.join(str(x) for x in err['loc'])} : {err['msg']}" for err in e.errors()]) from e


def validate_sku(sku: str) -> str:
    try:
        return Sku(value=sku).value
    except ValidationError as e:
        raise ValidationFailure([f"sku : {e.errors()[0]['msg']}"]) from e


def validate_price(price_cents: int) -> int:
    if price_cents < 0:
        raise ValidationFailure(["priceCents : doit être positif ou nul"])
    return price_cents


_TEXT_LIMITS = {"equipment_family": 120, "brand": 80, "manufacturer_ref": 80}


def validate_optional_text(field: str, value: str | None) -> str | None:
    """Famille d'équipement, marque, référence fabricant : texte court facultatif ; une chaîne vide efface la valeur. (Secteur, catégorie et nature sont des codes de référentiel.)"""
    if value is None:
        return None
    v = value.strip()
    if len(v) > _TEXT_LIMITS[field]:
        raise ValidationFailure([f"{field} : {_TEXT_LIMITS[field]} caractères au plus"])
    return v


def validate_name(name: str) -> str:
    n = name.strip()
    if not n or len(n) > 200:
        raise ValidationFailure(["name : 1 à 200 caractères"])
    return n
