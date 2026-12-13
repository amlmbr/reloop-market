"""Règle « panier abandonné » (ADR-039) : fonctions PURES, sans Spark ni base, donc testables seules.

Un panier est ABANDONNÉ quand le DERNIER événement `cart.updated` d'un client :
  * contient au moins un article (un panier vidé n'est pas abandonné) ;
  * date d'au moins IDLE_MINUTES minutes (session de 30 minutes sans activité) ;
  * n'est suivi d'aucune commande `order.created` du même client (une commande passée à l'instant du panier ou après le clôt).
Les instants sont des secondes depuis l'époque (entiers) : aucune ambiguïté de fuseau horaire ni d'arrondi flottant dans la décision.
Au-delà de HORIZON_HOURS, un panier n'est plus signalé (l'alerte est alors résolue) : un panier de la semaine dernière n'intéresse plus personne.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

ALERT_TYPE = "CART_ABANDONED"
IDLE_MINUTES = int(os.environ.get("CART_IDLE_MINUTES", "30"))
HORIZON_HOURS = int(os.environ.get("CART_HORIZON_HOURS", "24"))


@dataclass(frozen=True)
class Cart:
    customer_code: str            # pseudonyme du client (jamais l'identifiant en clair, ADR-015)
    cart_at: int                  # dernier événement panier du client (époque, secondes)
    items: int                    # nombre de lignes du panier à cet instant (0 = vidé)
    order_at: int | None = None   # dernière commande du client (époque, secondes), s'il en a une


def is_abandoned(cart: Cart, now: int, idle_minutes: int = IDLE_MINUTES, horizon_hours: int = HORIZON_HOURS) -> bool:
    if cart.items <= 0:
        return False
    if cart.order_at is not None and cart.order_at >= cart.cart_at:
        return False
    age = now - cart.cart_at
    return idle_minutes * 60 <= age <= horizon_hours * 3600


def alert_key(cart: Cart) -> str:
    """Une clé par panier et par client : un client qui abandonne un second panier plus tard produit un nouvel incident."""
    return f"{ALERT_TYPE}:{cart.customer_code}:{cart.cart_at}"


def raised_at(cart: Cart, idle_minutes: int = IDLE_MINUTES) -> int:
    """Temps événementiel du fait déclencheur : l'instant où le panier est devenu « abandonné »."""
    return cart.cart_at + idle_minutes * 60


def message(cart: Cart, idle_minutes: int = IDLE_MINUTES) -> str:
    plural = "s" if cart.items > 1 else ""
    return f"Panier abandonné : {cart.items} ligne{plural} laissée{plural} dans le panier, sans commande depuis {idle_minutes} minutes."


def decide(carts: list[Cart], now: int, idle_minutes: int = IDLE_MINUTES, horizon_hours: int = HORIZON_HOURS) -> dict[str, Cart]:
    """Paniers abandonnés à cet instant, par clé d'alerte."""
    return {alert_key(c): c for c in carts if is_abandoned(c, now, idle_minutes, horizon_hours)}
