"""Service Stock SIMULÉ avec la sémantique réelle qui compte pour les réceptions : idempotence par clé (même clé + même corps = même résultat, corps différent = 409), numéro de série UNIQUE (409 SERIAL_EXISTS),
exemplaires en PENDING_QC (jamais vendables à la réception), journal des mouvements avec référence, et INJECTION DE PANNES (délai dépassé avant ou après l'écriture, erreur 5xx après écriture, refus de droits)."""
from __future__ import annotations

import hashlib
import json
import uuid

from app.clients.gateway import SendResult
from app.exceptions import ToolDenied, ToolError, WriteInDoubt

PRODUCTS = [
    {"productId": 101, "sku": "RL-PUMP-001", "name": "Pompe 230V", "status": "ACTIVE", "lifecycle": "PUBLISHED"},
    {"productId": 102, "sku": "RL-FILTER-002", "name": "Filtre", "status": "ACTIVE", "lifecycle": "PUBLISHED"},
    {"productId": 103, "sku": "RL-OLD-003", "name": "Ancienne carte", "status": "ARCHIVED", "lifecycle": "ARCHIVED"},
]
WAREHOUSES = [{"id": 1, "code": "WH-PARIS", "name": "Entrepôt Paris"}, {"id": 2, "code": "WH-LYON", "name": "Entrepôt Lyon"}]


class StockFake:
    def __init__(self):
        self.on_hand: dict[tuple[int, int], int] = {}
        self.units: list[dict] = []
        self.movements: list[dict] = []
        self.idem: dict[str, tuple[str, dict]] = {}
        self.post_calls: list[dict] = []
        self.faults: list[str] = []                 # consommées dans l'ordre à chaque écriture : timeout_before | timeout_after | http500_after | denied | refuse_422
        self.catalog_down = False
        self.reads: list[str] = []

    # ---------------------------------------------------------------- lectures
    async def request(self, method, path, token, *, params=None, json_body=None):
        self.reads.append(f"{method} {path}")
        if path == "/v1/catalog/graphql":
            if self.catalog_down:
                raise ToolError("API en erreur (503)")
            v = json_body["variables"]
            if "i" in v:
                return {"data": {"product": next((p for p in PRODUCTS if p["productId"] == v["i"]), None)}}
            s = v["f"]["search"].lower()
            return {"data": {"products": {"total": 0, "items": [p for p in PRODUCTS if p["sku"].lower().startswith(s[:6]) or s in p["sku"].lower()]}}}
        if path == "/v1/warehouses":
            return WAREHOUSES
        if path == "/v1/inventory/units":
            items = [{"id": u["id"], "product_id": u["product_id"], "warehouse_id": u["warehouse_id"], "serial_number": u["serial_number"], "status": u["status"], "origin": u["origin"]}   # forme RÉELLE (snake_case)
                     for u in self.units if u["product_id"] == params["product_id"] and u["warehouse_id"] == params["warehouse_id"]]
            lo = (params["page"] - 1) * params["page_size"]
            return {"items": items[lo:lo + params["page_size"]], "total": len(items)}
        if path == "/v1/inventory/movements":
            items = [m for m in reversed(self.movements) if m["product_id"] == params["product_id"] and m["warehouse_id"] == params["warehouse_id"]]
            lo = (params["page"] - 1) * params["page_size"]
            return {"items": items[lo:lo + params["page_size"]], "total": len(items)}
        raise AssertionError(f"lecture inattendue {method} {path}")

    # ---------------------------------------------------------------- écritures
    async def send(self, method, path, token, *, params=None, json_body=None, headers=None, correlation_id="assistant"):
        fault = self.faults.pop(0) if self.faults else None
        self.post_calls.append({"path": path, "body": json_body, "key": (headers or {}).get("Idempotency-Key"), "fault": fault})
        if token == "T-DENIED" or fault == "denied":
            raise ToolDenied(403, "accès refusé par l'API pour cet utilisateur")
        if fault == "timeout_before":
            raise WriteInDoubt("issue inconnue (ReadTimeout)")
        if fault == "refuse_422":
            return SendResult(422, {"code": "VALIDATION_ERROR", "title": "capacité de l'entrepôt dépassée"})
        res = self._write(path, json_body, (headers or {}).get("Idempotency-Key"))
        if fault == "timeout_after":
            raise WriteInDoubt("issue inconnue (ReadTimeout)")
        if fault == "http500_after":
            raise WriteInDoubt("service en erreur (500)")
        return res

    def _write(self, path, body, key):
        if path == "/v1/inventory":
            h = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
            if key in self.idem:
                if self.idem[key][0] != h:
                    return SendResult(409, {"code": "IDEMPOTENCY_KEY_REUSED"})
                return SendResult(200, self.idem[key][1], replay=True)
            k = (body["product_id"], body["warehouse_id"])
            self.on_hand[k] = self.on_hand.get(k, 0) + body["quantity"]
            self.movements.append({"id": len(self.movements) + 1, "product_id": k[0], "warehouse_id": k[1], "movement_type": "RECEIPT", "quantity_delta": body["quantity"], "reference": body["reference"]})
            out = {"productId": k[0], "warehouseId": k[1], "quantityOnHand": self.on_hand[k]}
            self.idem[key] = (h, out)
            return SendResult(201, out)
        if path == "/v1/inventory/units":
            if any(u["serial_number"].lower() == body["serial_number"].lower() for u in self.units):
                return SendResult(409, {"code": "SERIAL_EXISTS", "title": "ce numéro de série existe déjà"})
            u = {"id": str(uuid.uuid4()), "product_id": body["product_id"], "warehouse_id": body["warehouse_id"], "serial_number": body["serial_number"], "status": "PENDING_QC", "origin": body.get("origin")}
            self.units.append(u)
            return SendResult(201, {"id": u["id"], "status": "PENDING_QC", "serial_number": u["serial_number"]})
        raise AssertionError(path)

    def sellable(self, product_id, warehouse_id) -> int:
        """Quantité vendable : seules les quantités reçues en stock comptent ; un exemplaire PENDING_QC n'y est PAS."""
        return self.on_hand.get((product_id, warehouse_id), 0)

    def writes(self, path) -> int:
        return sum(1 for c in self.post_calls if c["path"] == path and c["fault"] != "timeout_before" and c["fault"] != "denied" and c["fault"] != "refuse_422")
