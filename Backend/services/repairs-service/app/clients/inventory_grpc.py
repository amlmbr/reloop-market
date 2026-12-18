"""Client gRPC de stock-service (Backend/contracts/proto/inventory/v1) : lecture GROUPÉE des exemplaires certifiés et FLUX des mouvements de stock.

Remplace un appel REST par produit par un appel pour au plus 100 produits. Échéance courte : au-delà, le résultat est INCONNU (`Upstream`),
jamais « aucun exemplaire ». Les LECTURES groupées sont rejouées UNE fois (nouvelle échéance) après un délai dépassé ou une indisponibilité : le premier appel qui suit un redémarrage
de stock-service pouvait dépasser 2 s pendant la reconnexion du canal (503 constaté le 12/12, deux fois). Le flux de mouvements n'est pas rejoué ; une demande reste relançable.
"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from pathlib import Path

import grpc
from inventory.v1 import inventory_pb2, inventory_pb2_grpc  # généré depuis le contrat à la construction de l'image (voir Dockerfile)

from ..core import metrics as M
from ..core.correlation import current_correlation_id
from ..exceptions import Upstream

log = logging.getLogger("reloop.access")
SLOW_SECONDS = 1.0       # un appel plus long que cela réussit mais est journalisé : la marge avant l'échéance est entamée

BATCH_SIZE = 100  # borne du contrat

# Après un redémarrage de stock-service, le canal réinterroge le DNS et retente au plus tard après 1 s (par défaut : 30 s et 120 s). Avec
# `wait_for_ready`, un appel attend cette reconnexion dans son échéance au lieu d'échouer aussitôt sur un canal encore marqué en panne.
CHANNEL_OPTIONS = [
    ("grpc.enable_http_proxy", 0),
    ("grpc.initial_reconnect_backoff_ms", 500),
    ("grpc.max_reconnect_backoff_ms", 1000),
    ("grpc.dns_min_time_between_resolutions_ms", 1000),
]


def _channel(target: str, ca_file: str | None, cert_file: str | None, key_file: str | None) -> grpc.Channel:
    """TLS quand l'autorité est fournie, TLS mutuel avec le certificat du client (Compose, Kubernetes) ; fichier configuré mais illisible =
    erreur, jamais de repli en clair."""
    if not ca_file:
        return grpc.insecure_channel(target, options=CHANNEL_OPTIONS)
    read = lambda name: Path(name).read_bytes() if name else None
    credentials = grpc.ssl_channel_credentials(read(ca_file), private_key=read(key_file), certificate_chain=read(cert_file))
    return grpc.secure_channel(target, credentials, options=CHANNEL_OPTIONS)


class InventoryGrpc:
    def __init__(self, target: str, bearer: Callable[[], str], forget_token: Callable[[], None], deadline_seconds: float = 2.0,
                 ca_file: str | None = None, cert_file: str | None = None, key_file: str | None = None, stream_deadline_seconds: float = 30.0):
        self.target = target
        self.stream_deadline = stream_deadline_seconds
        self.files = (ca_file, cert_file, key_file)
        self.bearer = bearer
        self.forget_token = forget_token
        self.deadline = deadline_seconds
        self._lock = threading.Lock()
        self._previous: grpc.Channel | None = None
        self._warm: threading.Thread | None = None
        self._stop_warm = threading.Event()
        self._stamp = self._file_stamp()
        self.channel = _channel(target, *self.files)
        self.stub = inventory_pb2_grpc.InventoryAvailabilityStub(self.channel)

    def _file_stamp(self) -> tuple[int, ...]:
        return tuple(Path(f).stat().st_mtime_ns for f in self.files if f)

    def _current_stub(self):
        """Certificats renouvelés sur disque : nouveau canal. L'ancien est fermé au renouvellement suivant (des appels peuvent l'utiliser)."""
        stamp = self._file_stamp()
        if stamp != self._stamp:
            with self._lock:
                if stamp != self._stamp:
                    channel = _channel(self.target, *self.files)
                    if self._previous:
                        self._previous.close()
                    self._previous, self.channel = self.channel, channel
                    self.stub = inventory_pb2_grpc.InventoryAvailabilityStub(channel)
                    self._stamp = stamp
        return self.stub

    # ---- connexion anticipée -------------------------------------------------------------------------------------------------------------------
    def start_warmup(self) -> None:
        """Garde le canal CONNECTÉ et le jeton technique prêt, en arrière-plan. Mesuré le 2026-12-16 : le premier appel après un redémarrage de stock-service coûtait 0,8 à 1,3 s contre 0,3 s
        (reconnexion, poignée de main TLS mutuelle, jeton, puis démarrage à froid du serveur) ; le canal reste maintenant joint par ce fil et se reconnecte dès que stock écoute, avec le même
        retard borné que les appels (options du canal). N'effectue AUCUN appel métier, ne lève jamais, ne remplace pas l'échéance : un appel réel garde son échéance et `wait_for_ready`."""
        if self._warm is None:
            self._warm = threading.Thread(target=self._keep_connected, name="grpc-inventory-warm", daemon=True)
            self._warm.start()

    def stop_warmup(self) -> None:
        self._stop_warm.set()

    def _keep_connected(self) -> None:
        while not self._stop_warm.is_set():
            try:
                self._current_stub()                                   # certificats renouvelés : nouveau canal, c'est lui qu'on garde joint
                channel = self.channel
                ready = grpc.channel_ready_future(channel)
                try:
                    ready.result(timeout=5)
                except grpc.FutureTimeoutError:
                    ready.cancel()                                     # stock injoignable : on réessaie (la reconnexion du canal est bornée par ses options)
                    continue
                try:
                    self.bearer()                                      # jeton technique rafraîchi avant son expiration
                except Exception:  # noqa: BLE001 : Keycloak injoignable ne doit pas arrêter la surveillance du canal
                    pass
                changed = threading.Event()
                on_state = lambda state: changed.set() if state != grpc.ChannelConnectivity.READY else None
                channel.subscribe(on_state)
                try:
                    while not self._stop_warm.is_set() and not changed.wait(timeout=20):
                        try:
                            self.bearer()
                        except Exception:  # noqa: BLE001
                            pass
                finally:
                    channel.unsubscribe(on_state)
            except Exception as e:  # noqa: BLE001 : canal fermé ou erreur imprévue : on attend un peu puis on reprend
                log.debug("connexion anticipée de l'inventaire : %s", type(e).__name__)
                self._stop_warm.wait(2)

    def certified_units(self, product_ids: Iterable[int]) -> dict[int, list[dict]]:
        """Exemplaires IN_STOCK par produit : une clé par identifiant demandé (liste vide s'il n'y en a pas)."""
        ids = sorted(set(product_ids))
        out: dict[int, list[dict]] = {}
        for start in range(0, len(ids), BATCH_SIZE):
            batch = ids[start:start + BATCH_SIZE]
            response = self._call(self._current_stub().BatchListCertifiedUnits, inventory_pb2.BatchListCertifiedUnitsRequest(product_ids=batch))
            if [entry.product_id for entry in response.items] != batch:
                raise Upstream("inventaire gRPC : réponse incomplète")
            out.update({entry.product_id: [_unit(u) for u in entry.units] for entry in response.items})
        return out

    def availability(self, product_ids: Iterable[int]) -> dict[int, int]:
        """Quantité disponible à la vente par produit (une entrée par identifiant demandé)."""
        ids = sorted(set(product_ids))
        out: dict[int, int] = {}
        for start in range(0, len(ids), BATCH_SIZE):
            batch = ids[start:start + BATCH_SIZE]
            response = self._call(self._current_stub().BatchGetAvailability, inventory_pb2.BatchGetAvailabilityRequest(product_ids=batch))
            if [entry.product_id for entry in response.items] != batch:
                raise Upstream("inventaire gRPC : réponse incomplète")
            out.update({entry.product_id: entry.quantity_available for entry in response.items})
        return out

    def movements(self, since: datetime | None = None, movement_type: str = "") -> list[dict]:
        """Mouvements reçus en STREAMING (sans pagination ni plafond), du plus ancien au plus récent. Un flux interrompu est une erreur :
        la liste partielle est abandonnée, pour ne jamais calculer une prévision sur un historique incomplet."""
        request = inventory_pb2.StreamStockMovementsRequest(movement_type=movement_type)
        if since is not None:
            request.since.FromDatetime(since)
        try:
            stream = self._current_stub().StreamStockMovements(request, timeout=self.stream_deadline, metadata=self._metadata(), wait_for_ready=True)
            return [_movement(m) for batch in stream for m in batch.items]
        except grpc.RpcError as e:
            raise self._failure(e, self.stream_deadline) from e

    def _metadata(self) -> tuple[tuple[str, str], ...]:
        return (("authorization", f"Bearer {self.bearer()}"), ("x-correlation-id", self._correlation_id()))

    @staticmethod
    def _correlation_id() -> str:
        """Celui de la requête en cours (stock-service le journalise : une panne se suit de bout en bout), sinon un identifiant neuf."""
        return current_correlation_id.get() or str(uuid.uuid4())

    RETRYABLE = (grpc.StatusCode.DEADLINE_EXCEEDED, grpc.StatusCode.UNAVAILABLE)

    def _call(self, method, request):
        """Lecture groupée : une seconde tentative (nouvelle échéance) si la première échoue par délai ou indisponibilité ; chaque issue est comptée."""
        metadata = self._metadata()
        retried = False
        while True:
            started = time.monotonic()
            try:
                response = method(request, timeout=self.deadline, metadata=metadata, wait_for_ready=True)
            except grpc.RpcError as e:
                elapsed = time.monotonic() - started
                log.warning("appel gRPC à l'inventaire en échec", extra={"event": "inventory_grpc_failed", "reason": f"{e.code().name} après {elapsed:.2f} s ({self._channel_state()})" + (" (2e tentative)" if retried else ""),
                                                                          "correlation_id": dict(metadata)["x-correlation-id"], "duration_ms": int(elapsed * 1000)})
                M.DOWNSTREAM_SECONDS.labels("stock-grpc").observe(elapsed)
                if e.code() in self.RETRYABLE and not retried:
                    retried = True
                    M.DOWNSTREAM_CALLS.labels("stock-grpc", "deadline" if e.code() == grpc.StatusCode.DEADLINE_EXCEEDED else "unavailable").inc()
                    time.sleep(0.15)                                   # laisse le canal se reconnecter
                    continue
                M.DOWNSTREAM_CALLS.labels("stock-grpc", {grpc.StatusCode.DEADLINE_EXCEEDED: "deadline", grpc.StatusCode.UNAVAILABLE: "unavailable",
                                                         grpc.StatusCode.PERMISSION_DENIED: "denied", grpc.StatusCode.UNAUTHENTICATED: "denied"}.get(e.code(), "error")).inc()
                raise self._failure(e, self.deadline) from e
            elapsed = time.monotonic() - started
            M.DOWNSTREAM_SECONDS.labels("stock-grpc").observe(elapsed)
            M.DOWNSTREAM_CALLS.labels("stock-grpc", "retry_ok" if retried else "ok").inc()
            if elapsed > SLOW_SECONDS:
                log.warning("appel gRPC à l'inventaire lent", extra={"event": "inventory_grpc_slow", "reason": f"{elapsed:.2f} s pour une échéance de {self.deadline:g} s",
                                                                      "correlation_id": dict(metadata)["x-correlation-id"], "duration_ms": int(elapsed * 1000)})
            return response

    def _channel_state(self) -> str:
        """État de connexion du canal au moment de l'échec (aide au diagnostic : canal en reconnexion, en échec, inactif...). Jamais bloquant."""
        try:
            state = self.channel._channel.check_connectivity_state(False)  # noqa: SLF001 : pas d'API publique pour LIRE l'état sans s'abonner
            return "canal " + {0: "IDLE", 1: "CONNECTING", 2: "READY", 3: "TRANSIENT_FAILURE", 4: "SHUTDOWN"}.get(int(state), str(state))
        except Exception:  # noqa: BLE001
            return "état du canal inconnu"

    def _failure(self, error: grpc.RpcError, deadline: float) -> Upstream:
        code = error.code()
        if code == grpc.StatusCode.UNAUTHENTICATED:
            self.forget_token()  # jeton refusé : on en redemande un au prochain appel
            return Upstream("jeton technique refusé par l'inventaire")
        if code == grpc.StatusCode.DEADLINE_EXCEEDED:
            return Upstream(f"inventaire injoignable ou trop lent (plus de {deadline:g} s)")
        return Upstream(f"inventaire injoignable ou en erreur ({code.name})")


def _movement(m) -> dict:
    """Mêmes noms de champs que le REST : le calcul de la prévision ne change pas."""
    return {"id": m.id, "product_id": m.product_id, "warehouse_id": m.warehouse_id, "movement_type": m.movement_type,
            "quantity_delta": m.quantity_delta, "reserved_delta": m.reserved_delta,
            "occurred_at": m.occurred_at.ToDatetime(tzinfo=timezone.utc).isoformat(timespec="microseconds")}


def _unit(u) -> dict:
    """Même forme que les éléments du REST (snake_case) : les fonctions de correspondance ne changent pas."""
    certified_at = u.certified_at.ToDatetime(tzinfo=timezone.utc).isoformat(timespec="microseconds") if u.HasField("certified_at") else None
    return {"id": u.id, "product_id": u.product_id, "warehouse_id": u.warehouse_id, "serial_number": u.serial_number,
            "status": "IN_STOCK", "grade": u.grade, "certified_at": certified_at}
