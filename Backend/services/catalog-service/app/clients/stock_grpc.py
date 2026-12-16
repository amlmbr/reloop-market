"""Client gRPC (asynchrone) de stock-service : disponibilité GROUPÉE (Backend/contracts/proto/inventory/v1).

Le jeton transmis est celui de l'appelant : stock-service le revalide et applique SES droits ; le catalogue n'élève aucun privilège et ne
stocke aucune quantité. Au-delà de l'échéance la disponibilité est INCONNUE (`StockUnavailable`), jamais zéro.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import grpc
from inventory.v1 import inventory_pb2, inventory_pb2_grpc  # généré depuis le contrat à la construction de l'image (voir Dockerfile)

from ..exceptions import StockForbidden, StockUnavailable

BATCH_SIZE = 100  # borne du contrat
log = logging.getLogger(__name__)

# Après un redémarrage de stock-service, le canal réinterroge le DNS et retente au plus tard après 1 s ; avec `wait_for_ready`, un appel
# attend cette reconnexion dans son échéance au lieu d'échouer aussitôt.
CHANNEL_OPTIONS = [
    ("grpc.enable_http_proxy", 0),
    ("grpc.initial_reconnect_backoff_ms", 500),
    ("grpc.max_reconnect_backoff_ms", 1000),
    ("grpc.dns_min_time_between_resolutions_ms", 1000),
]


class StockGrpc:
    def __init__(self, target: str, deadline_seconds: float = 2.0, ca_file: str | None = None, cert_file: str | None = None, key_file: str | None = None):
        self.target = target
        self.files = (ca_file, cert_file, key_file)
        self.deadline = deadline_seconds
        self._stamp = self._file_stamp()
        self._connect()

    def _file_stamp(self) -> tuple[int, ...]:
        return tuple(Path(f).stat().st_mtime_ns for f in self.files if f)

    def _connect(self) -> None:
        """TLS quand l'autorité est fournie, TLS mutuel avec le certificat du service ; un fichier configuré mais illisible arrête le service,
        jamais de repli en clair."""
        ca_file, cert_file, key_file = self.files
        if ca_file:
            read = lambda name: Path(name).read_bytes() if name else None
            credentials = grpc.ssl_channel_credentials(read(ca_file), private_key=read(key_file), certificate_chain=read(cert_file))
            self.channel = grpc.aio.secure_channel(self.target, credentials, options=CHANNEL_OPTIONS)
        else:
            self.channel = grpc.aio.insecure_channel(self.target, options=CHANNEL_OPTIONS)
        self.stub = inventory_pb2_grpc.InventoryAvailabilityStub(self.channel)

    async def _renew(self) -> None:
        """Certificats renouvelés sur disque : nouveau canal ; l'ancien laisse ses appels en cours se terminer."""
        stamp = self._file_stamp()
        if stamp != self._stamp:
            previous, self._stamp = self.channel, stamp
            self._connect()
            await previous.close(grace=self.deadline)

    async def availability(self, product_ids: list[int], token: str, correlation_id: str) -> dict[int, tuple[int, str]]:
        """product_id -> (quantité disponible, statut). Un seul appel pour au plus 100 identifiants (borne imposée par l'appelant)."""
        await self._renew()
        metadata = (("authorization", f"Bearer {token}"), ("x-correlation-id", correlation_id))
        try:
            response = await self.stub.BatchGetAvailability(inventory_pb2.BatchGetAvailabilityRequest(product_ids=product_ids),
                                                           timeout=self.deadline, metadata=metadata, wait_for_ready=True)
        except grpc.RpcError as e:
            if e.code() == grpc.StatusCode.PERMISSION_DENIED:
                raise StockForbidden() from e
            log.warning("stock gRPC indisponible : %s — %s", e.code().name, (e.details() or "")[:300])
            raise StockUnavailable(e.code().name) from e
        return {a.product_id: (a.quantity_available, inventory_pb2.AvailabilityStatus.Name(a.status)) for a in response.items}

    def start_warmup(self) -> None:
        """Garde le canal CONNECTÉ en arrière-plan : après un redémarrage de stock-service, la reconnexion (retard borné par les options du canal) et la poignée de main TLS ne sont plus payées
        par la première lecture de disponibilité d'un client. N'effectue aucun appel métier, ne lève jamais, ne change ni l'échéance ni `wait_for_ready` des appels réels."""
        if getattr(self, "_warm", None) is None:
            self._warm = asyncio.get_running_loop().create_task(self._keep_connected())

    async def _keep_connected(self) -> None:
        while True:
            try:
                channel = self.channel                                       # renouvellement des certificats : on suit le canal courant
                await asyncio.wait_for(channel.channel_ready(), timeout=5)    # déclenche la connexion
                await asyncio.wait_for(channel.wait_for_state_change(channel.get_state()), timeout=20)
            except asyncio.TimeoutError:
                continue                                                      # stock injoignable (ou état inchangé) : on réessaie, sans bruit
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 : canal fermé ou erreur imprévue : pause puis reprise
                log.debug("connexion anticipée du stock : %s", type(e).__name__)
                await asyncio.sleep(2)

    async def close(self) -> None:
        warm = getattr(self, "_warm", None)
        if warm is not None:
            warm.cancel()
        await self.channel.close()
