"""Client gRPC (asynchrone) de stock-service : disponibilité GROUPÉE (contracts/proto/inventory/v1).

Le jeton transmis est celui de l'appelant : stock-service le revalide et applique SES droits ; le catalogue n'élève aucun privilège et ne
stocke aucune quantité. Au-delà de l'échéance la disponibilité est INCONNUE (`StockUnavailable`), jamais zéro.
"""
from __future__ import annotations

from pathlib import Path

import grpc
from inventory.v1 import inventory_pb2, inventory_pb2_grpc  # généré depuis le contrat à la construction de l'image (voir Dockerfile)

from ..exceptions import StockForbidden, StockUnavailable

BATCH_SIZE = 100  # borne du contrat

# Après un redémarrage de stock-service, le canal réinterroge le DNS et retente au plus tard après 1 s ; avec `wait_for_ready`, un appel
# attend cette reconnexion dans son échéance au lieu d'échouer aussitôt.
CHANNEL_OPTIONS = [
    ("grpc.enable_http_proxy", 0),
    ("grpc.initial_reconnect_backoff_ms", 500),
    ("grpc.max_reconnect_backoff_ms", 1000),
    ("grpc.dns_min_time_between_resolutions_ms", 1000),
]


class StockGrpc:
    def __init__(self, target: str, deadline_seconds: float = 2.0, ca_file: str | None = None):
        # TLS quand l'autorité est fournie ; un fichier configuré mais illisible arrête le service, jamais de repli en clair.
        if ca_file:
            credentials = grpc.ssl_channel_credentials(Path(ca_file).read_bytes())
            self.channel = grpc.aio.secure_channel(target, credentials, options=CHANNEL_OPTIONS)
        else:
            self.channel = grpc.aio.insecure_channel(target, options=CHANNEL_OPTIONS)
        self.stub = inventory_pb2_grpc.InventoryAvailabilityStub(self.channel)
        self.deadline = deadline_seconds

    async def availability(self, product_ids: list[int], token: str, correlation_id: str) -> dict[int, tuple[int, str]]:
        """product_id -> (quantité disponible, statut). Un seul appel pour au plus 100 identifiants (borne imposée par l'appelant)."""
        metadata = (("authorization", f"Bearer {token}"), ("x-correlation-id", correlation_id))
        try:
            response = await self.stub.BatchGetAvailability(inventory_pb2.BatchGetAvailabilityRequest(product_ids=product_ids),
                                                           timeout=self.deadline, metadata=metadata, wait_for_ready=True)
        except grpc.RpcError as e:
            if e.code() == grpc.StatusCode.PERMISSION_DENIED:
                raise StockForbidden() from e
            raise StockUnavailable(e.code().name) from e
        return {a.product_id: (a.quantity_available, inventory_pb2.AvailabilityStatus.Name(a.status)) for a in response.items}

    async def close(self) -> None:
        await self.channel.close()
