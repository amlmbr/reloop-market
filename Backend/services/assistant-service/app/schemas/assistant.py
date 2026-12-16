"""Schémas d'entrée de l'API de l'assistant (chat, accusés d'actions) et des brouillons d'achat. `extra="forbid"` : aucun champ inattendu n'est toléré."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ChatBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: uuid.UUID | None = None
    ui_language: Literal["fr", "en"] | None = None      # langue de l'interface : sert seulement à départager un message court ou ambigu (services/language.py)

    @field_validator("message")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("le message ne peut pas être vide")
        return v.strip()


class AckBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: Literal["executed", "failed", "cancelled"]
    detail: str | None = Field(default=None, max_length=500)


class ProposalCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    budget_eur: float = Field(ge=1, le=200000)
    parts: Literal["single", "multi"] = "single"     # « single » : comportement historique (une pièce par dossier) ; « multi » : plan multi-pièces (toutes les pièces de chaque dossier)


class ApproveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    content_hash: str = Field(min_length=64, max_length=64)


class NoteBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str | None = Field(default=None, max_length=500)


class EditBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    remove_product_ids: list[int] = Field(min_length=1, max_length=50)


class ReportCreate(BaseModel):
    """Demande de rapport. daily/weekly : période calculée par le serveur (jours civils Europe/Paris) ; on_demand : période nommée OU bornes explicites (92 jours au plus)."""
    model_config = ConfigDict(extra="forbid")
    kind: Literal["daily", "weekly", "on_demand"] = "on_demand"
    period: Literal["today", "yesterday", "7d", "30d"] | None = None
    start: datetime | None = None
    end: datetime | None = None
    sections: list[Literal["orders", "repairs", "low_stock"]] = Field(default_factory=lambda: ["orders", "repairs", "low_stock"], min_length=1, max_length=3)
    formats: list[Literal["json", "csv", "md", "xlsx"]] = Field(default_factory=lambda: ["json", "csv", "md", "xlsx"], min_length=1, max_length=4)
    status: str | None = Field(default=None, max_length=30, description="filtre : statut de commande")

    @field_validator("start", "end")
    @classmethod
    def aware(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            raise ValueError("la date doit porter un fuseau horaire (ex. 2026-11-01T00:00:00Z)")
        return v


class ReceiptUpload(BaseModel):
    """Document de réception : JSON et CSV en texte, XLSX en base64. L'identité de l'appelant vient du jeton ; aucun champ ne désigne un utilisateur."""
    model_config = ConfigDict(extra="forbid")
    format: Literal["json", "csv", "xlsx"]
    content: str = Field(min_length=1, max_length=1_400_000)
    encoding: Literal["text", "base64"] = "text"
    receipt_ref: str | None = Field(default=None, max_length=80)
    name: str | None = Field(default=None, max_length=120)
    review_only: bool = Field(default=False, description="vrai : jamais d'application automatique, une personne valide")

    @model_validator(mode="after")
    def xlsx_is_binary(self):
        if self.format == "xlsx" and self.encoding != "base64":
            raise ValueError("un classeur XLSX doit être envoyé en base64 (encoding=base64)")
        return self


class ReceiptLineRefs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    line_refs: list[str] | None = Field(default=None, max_length=5000)


class ReceiptReject(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=3, max_length=200)


class ReceiptCorrection(BaseModel):
    """Lève une ambiguïté d'identification. La quantité, l'unité et le numéro de série ne se corrigent pas : une ligne erronée se rejette."""
    model_config = ConfigDict(extra="forbid")
    product_id: int | None = Field(default=None, ge=1)
    warehouse_id: int | None = Field(default=None, ge=1)


class ReceiptPolicyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    auto_apply_enabled: bool
    allowed_roles: list[Literal["admin", "logistics"]] = Field(min_length=1, max_length=2)
    allowed_warehouses: list[int] = Field(max_length=100)
    allowed_formats: list[Literal["json", "csv", "xlsx"]] = Field(min_length=1, max_length=3)
    max_lines: int = Field(ge=1, le=5000)
    max_quantity_per_line: int = Field(ge=1, le=100000)
    max_total_quantity: int = Field(ge=1, le=1000000)

    @model_validator(mode="after")
    def coherent(self):
        if self.auto_apply_enabled and not self.allowed_warehouses:
            raise ValueError("activer l'application automatique exige au moins un entrepôt autorisé (liste vide = aucun entrepôt autorisé)")
        if self.max_quantity_per_line > self.max_total_quantity:
            raise ValueError("la limite par ligne ne peut dépasser la limite totale")
        return self


PREFERENCE_VALUES = {"language": ("fr",), "report_period": ("today", "yesterday", "7d", "30d"), "report_format": ("json", "csv", "md", "xlsx"), "detail_level": ("short", "detailed")}


class PreferenceBody(BaseModel):
    """Préférence EXPLICITE (jamais déduite de l'historique) : clé et valeur dans une liste fermée."""
    model_config = ConfigDict(extra="forbid")
    key: Literal["language", "report_period", "report_format", "detail_level"]
    value: str = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def allowed(self):
        if self.value not in PREFERENCE_VALUES[self.key]:
            raise ValueError(f"valeur non admise pour {self.key} : {', '.join(PREFERENCE_VALUES[self.key])}")
        return self
