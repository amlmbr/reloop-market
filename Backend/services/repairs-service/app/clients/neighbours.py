"""Clients des services voisins (catalogue GraphQL ; inventory en REST et, pour les lectures volumineuses, en gRPC). Appels bornés (timeouts), jeton de compte de service mis en cache.

Une erreur réseau devient `Upstream` (jamais confondue avec un refus métier) ; un refus métier d'inventory (409) devient `Refused` avec son code.
"""
from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Iterable
from datetime import datetime
from typing import Any

import httpx

from ..core.config import Settings
from ..exceptions import Refused, Upstream
from .inventory_grpc import InventoryGrpc


PRODUCT_QUERY = """query($p: Int!){ products(filter:{lifecycle: PUBLISHED, status: ACTIVE}, sort: NAME_ASC, page:$p, pageSize:100){
  total items{ productId sku name category sector priceCents status lifecycle compatibility{ equipmentModel validated source verifiedAt } } } }"""


class Neighbours:
    def __init__(self, settings: Settings, http: httpx.Client | None = None):
        self.s = settings
        self.http = http or httpx.Client(timeout=httpx.Timeout(settings.read_timeout, connect=settings.connect_timeout))
        self._token: tuple[str, float] | None = None
        self._lock = threading.Lock()
        self.inventory_grpc = InventoryGrpc(settings.inventory_grpc_target, self._bearer, self._forget_token, settings.inventory_grpc_deadline_seconds,
                                            settings.inventory_grpc_ca, settings.inventory_grpc_cert, settings.inventory_grpc_key)

    # ---- jeton technique -------------------------------------------------------------------------------------
    def _bearer(self) -> str:
        with self._lock:
            if self._token and self._token[1] - 30 > time.time():
                return self._token[0]
            try:
                r = self.http.post(self.s.token_url, data={"grant_type": "client_credentials", "client_id": self.s.client_id, "client_secret": self.s.client_secret})
            except httpx.HTTPError as e:
                raise Upstream("fournisseur d'identité injoignable") from e
            if r.status_code != 200:
                raise Upstream(f"jeton technique refusé ({r.status_code})")
            body = r.json()
            self._token = (body["access_token"], time.time() + int(body.get("expires_in", 60)))
            return self._token[0]

    def _forget_token(self) -> None:
        with self._lock:
            self._token = None

    def _call(self, method: str, url: str, **kw) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._bearer()}", "X-Correlation-Id": kw.pop("correlation_id", None) or str(uuid.uuid4())}
        headers.update(kw.pop("headers", {}))
        try:
            r = self.http.request(method, url, headers=headers, **kw)
        except httpx.HTTPError as e:
            raise Upstream(f"{url.split('/v1')[0].rsplit('/', 1)[-1]} injoignable ou trop lent") from e
        if r.status_code == 401:
            self._forget_token()  # jeton refusé : on en redemande un une fois au prochain appel
            raise Upstream("jeton technique refusé par le service voisin")
        if r.status_code >= 500:
            raise Upstream(f"service voisin en erreur ({r.status_code})")
        return r

    # ---- catalogue ---------------------------------------------------------------------------------------------
    def products(self) -> list[dict]:
        out: list[dict] = []
        page = 1
        while True:
            r = self._call("POST", self.s.catalog_url, json={"query": PRODUCT_QUERY, "variables": {"p": page}})
            body = r.json()
            if r.status_code != 200 or body.get("errors"):
                raise Upstream("catalogue : réponse en erreur")
            data = body["data"]["products"]
            out += data["items"]
            if len(out) >= data["total"] or not data["items"] or page >= 20:
                return out
            page += 1

    # ---- offres de vente croisée (propriété d'orders-service) -----------------------------------------------------
    def offers(self, product_ids: Iterable[int]) -> list[dict]:
        """Remises publiées dont le produit déclencheur est dans la liste."""
        r = self._call("GET", f"{self.s.orders_url}/v1/offers", params=[("product_ids", i) for i in product_ids])
        if r.status_code != 200:
            raise Upstream(f"commandes : réponse {r.status_code}")
        return r.json()["items"]

    def availability(self, product_ids: Iterable[int]) -> dict[int, int]:
        return self.inventory_grpc.availability(product_ids)

    # ---- inventaire ---------------------------------------------------------------------------------------------
    def certified_units(self, product_ids: Iterable[int]) -> dict[int, list[dict]]:
        """Exemplaires certifiés disponibles de plusieurs produits (gRPC, voir inventory_grpc.py)."""
        return self.inventory_grpc.certified_units(product_ids)

    def consumed_since(self, since: datetime) -> list[dict]:
        """Sorties de stock confirmées (mouvements CONSUME) depuis `since`, reçues en streaming gRPC : sert à la prévision."""
        return self.inventory_grpc.movements(since, "CONSUME")

    def unit(self, unit_id: str) -> dict | None:
        r = self._call("GET", f"{self.s.inventory_url}/v1/inventory/units/{unit_id}")
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            raise Upstream(f"inventaire : réponse {r.status_code}")
        return r.json()

    def _unit_action(self, unit_id: str, action: str, body: dict, key: str | None = None) -> dict:
        headers = {"Idempotency-Key": key} if key else {}
        r = self._call("POST", f"{self.s.inventory_url}/v1/inventory/units/{unit_id}/{action}", json=body, headers=headers)
        if r.status_code in (200, 201):
            return r.json()
        try:
            p = r.json()
        except ValueError:
            p = {}
        raise Refused(r.status_code, p.get("code", f"HTTP_{r.status_code}"), p.get("detail") or p.get("title") or "refusé par l'inventaire")

    def reserve_unit(self, unit_id: str, repair_id: str, key: str) -> dict:
        return self._unit_action(unit_id, "reserve", {"repair_id": repair_id, "ttl_minutes": self.s.reservation_ttl_minutes}, key)

    def release_unit(self, unit_id: str, reason: str) -> dict:
        return self._unit_action(unit_id, "release", {"reason": reason})

    def install_unit(self, unit_id: str, repair_id: str, installed_on: str) -> dict:
        return self._unit_action(unit_id, "install", {"repair_id": repair_id, "installed_on": installed_on})
