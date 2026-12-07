"""Client gRPC de stock-service (contracts/proto/inventory/v1) : lecture GROUPÉE des exemplaires certifiés.

Remplace un appel REST par produit par un appel pour au plus 100 produits. Échéance courte : au-delà, le résultat est INCONNU (`Upstream`),
jamais « aucun exemplaire ». Pas de reprise automatique ici : la correspondance se relance (à la demande ou par la surveillance).
"""
from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable
from datetime import timezone
from pathlib import Path

import grpc
from inventory.v1 import inventory_pb2, inventory_pb2_grpc  # généré depuis le contrat à la construction de l'image (voir Dockerfile)

from ..exceptions import Upstream

BATCH_SIZE = 100  # borne du contrat

# Après un redémarrage de stock-service, le canal réinterroge le DNS et retente au plus tard après 1 s (par défaut : 30 s et 120 s). Avec
# `wait_for_ready`, un appel attend cette reconnexion dans son échéance au lieu d'échouer aussitôt sur un canal encore marqué en panne.
CHANNEL_OPTIONS = [
    ("grpc.enable_http_proxy", 0),
    ("grpc.initial_reconnect_backoff_ms", 500),
    ("grpc.max_reconnect_backoff_ms", 1000),
    ("grpc.dns_min_time_between_resolutions_ms", 1000),
]


def _channel(target: str, ca_file: str | None) -> grpc.Channel:
    """TLS quand l'autorité est fournie (Compose, Kubernetes) ; fichier configuré mais illisible = erreur, jamais de repli en clair."""
    if not ca_file:
        return grpc.insecure_channel(target, options=CHANNEL_OPTIONS)
    return grpc.secure_channel(target, grpc.ssl_channel_credentials(Path(ca_file).read_bytes()), options=CHANNEL_OPTIONS)


class InventoryGrpc:
    def __init__(self, target: str, bearer: Callable[[], str], forget_token: Callable[[], None], deadline_seconds: float = 2.0, ca_file: str | None = None):
        self.channel = _channel(target, ca_file)
        self.stub = inventory_pb2_grpc.InventoryAvailabilityStub(self.channel)
        self.bearer = bearer
        self.forget_token = forget_token
        self.deadline = deadline_seconds

    def certified_units(self, product_ids: Iterable[int]) -> dict[int, list[dict]]:
        """Exemplaires IN_STOCK par produit : une clé par identifiant demandé (liste vide s'il n'y en a pas)."""
        ids = sorted(set(product_ids))
        out: dict[int, list[dict]] = {}
        for start in range(0, len(ids), BATCH_SIZE):
            batch = ids[start:start + BATCH_SIZE]
            response = self._call(self.stub.BatchListCertifiedUnits, inventory_pb2.BatchListCertifiedUnitsRequest(product_ids=batch))
            if [entry.product_id for entry in response.items] != batch:
                raise Upstream("inventaire gRPC : réponse incomplète")
            out.update({entry.product_id: [_unit(u) for u in entry.units] for entry in response.items})
        return out

    def _call(self, method, request):
        metadata = (("authorization", f"Bearer {self.bearer()}"), ("x-correlation-id", str(uuid.uuid4())))
        try:
            return method(request, timeout=self.deadline, metadata=metadata, wait_for_ready=True)
        except grpc.RpcError as e:
            code = e.code()
            if code == grpc.StatusCode.UNAUTHENTICATED:
                self.forget_token()  # jeton refusé : on en redemande un au prochain appel
                raise Upstream("jeton technique refusé par l'inventaire") from e
            if code == grpc.StatusCode.DEADLINE_EXCEEDED:
                raise Upstream(f"inventaire injoignable ou trop lent (plus de {self.deadline:g} s)") from e
            raise Upstream(f"inventaire injoignable ou en erreur ({code.name})") from e


def _unit(u) -> dict:
    """Même forme que les éléments du REST (snake_case) : les fonctions de correspondance ne changent pas."""
    certified_at = u.certified_at.ToDatetime(tzinfo=timezone.utc).isoformat(timespec="microseconds") if u.HasField("certified_at") else None
    return {"id": u.id, "product_id": u.product_id, "warehouse_id": u.warehouse_id, "serial_number": u.serial_number,
            "status": "IN_STOCK", "grade": u.grade, "certified_at": certified_at}
