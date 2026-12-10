"""Schémas d'entrée de l'API des réparations (validation Pydantic ; les erreurs deviennent des réponses 422 au format Problem)."""
from __future__ import annotations

import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

CATEGORY = Literal["PUMP", "ELECTRONIC_BOARD", "MOTOR", "SENSOR", "ACCESSORY"]
STATUSES = ("SUBMITTED", "MATCHED", "NO_MATCH", "ACCEPTED", "COMPLETED", "CANCELLED")
URGENCY = Literal["LOW", "NORMAL", "HIGH", "CRITICAL"]
URGENCIES = ("LOW", "NORMAL", "HIGH", "CRITICAL")
DOCUMENT_KIND = Literal["PHOTO", "MANUAL", "QUOTE", "OTHER"]


class RepairDocument(BaseModel):
    """Référence de document (nom, type, lien https facultatif) : AUCUN fichier n'est téléversé ni lu (pas d'extraction de contenu)."""
    name: str = Field(min_length=1, max_length=120)
    kind: DOCUMENT_KIND = "OTHER"
    url: str | None = Field(default=None, max_length=500)

    @field_validator("url")
    @classmethod
    def _https(cls, v):
        if v is not None and not v.lower().startswith("https://"):
            raise ValueError("le lien d'un document doit commencer par https://")
        return v


class RepairCreate(BaseModel):
    equipment_model: str = Field(min_length=1, max_length=120)
    equipment_serial: str | None = Field(default=None, max_length=80)
    category: CATEGORY | None = None
    # Pièces COMPLÉMENTAIRES (A5 multi-pièces) : autres catégories nécessaires au même dossier ; elles n'alimentent que le plan d'achats.
    additional_categories: list[CATEGORY] = Field(default_factory=list, max_length=3)
    symptom: str = Field(min_length=1, max_length=2000)
    budget_cents: int | None = Field(default=None, gt=0, le=100_000_000)
    # Besoin complété : quantité de CHAQUE pièce requise, urgence, échéance (jamais dans le passé), références de documents.
    quantity: int = Field(default=1, ge=1, le=20)
    urgency: URGENCY = "NORMAL"
    due_date: datetime.date | None = None
    documents: list[RepairDocument] = Field(default_factory=list, max_length=5)

    @field_validator("due_date")
    @classmethod
    def _future(cls, v):
        if v is not None and v < datetime.date.today():
            raise ValueError("l'échéance ne peut pas être dans le passé")
        return v

    @model_validator(mode="after")
    def _parts(self):
        if self.additional_categories:
            if self.category is None:
                raise ValueError("des pièces complémentaires exigent une catégorie principale")
            if len(set(self.additional_categories)) != len(self.additional_categories) or self.category in self.additional_categories:
                raise ValueError("catégories complémentaires : sans doublon et différentes de la catégorie principale")
        return self


class CancelBody(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


class CompleteBody(BaseModel):
    installed_on: str | None = Field(default=None, max_length=200)
