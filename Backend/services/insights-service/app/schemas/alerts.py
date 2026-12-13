"""Corps des requêtes du centre d'alertes (validation Pydantic ; les refus deviennent des réponses 422 au format Problem)."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

TEAM = Literal["logistics", "admin", "catalog_manager", "analyst", "sales"]
ALERT_TYPE = Literal["LOW_STOCK", "WAREHOUSE_SATURATION", "PAYMENT_FAILURE", "ORDER_SPIKE", "CART_ABANDONED"]
SEVERITY = Literal["INFO", "WARNING", "CRITICAL"]
EMAIL_PATTERN = r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$"


class AssignBody(BaseModel):
    assignee: str | None = Field(default=None, min_length=1, max_length=120)
    team: TEAM | None = None


class CommentBody(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class DeferBody(BaseModel):
    until: datetime
    reason: str = Field(min_length=1, max_length=300)


class DismissBody(BaseModel):
    reason: str = Field(min_length=1, max_length=300)


class SubscriptionBody(BaseModel):
    team: TEAM
    email: str = Field(pattern=EMAIL_PATTERN, max_length=200)
    alert_types: list[ALERT_TYPE] | None = Field(default=None, min_length=1, max_length=5)
    min_severity: SEVERITY = "WARNING"
    notify_resolution: bool = True
    remind_after_min: int | None = Field(default=None, ge=5, le=1440)


class ActiveBody(BaseModel):
    active: bool
