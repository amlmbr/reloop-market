"""Client gRPC de l'inventaire contre un serveur gRPC local factice : lots de 100, jeton, échéance, erreurs. Le vrai stock-service
est exercé par tests/integration/repairs/test_grpc_inventory.py."""
import os
import tempfile
import time
from concurrent import futures
from datetime import datetime, timezone
from pathlib import Path

import grpc
import pytest
from google.protobuf.timestamp_pb2 import Timestamp
from inventory.v1 import inventory_pb2, inventory_pb2_grpc

from app.clients import inventory_grpc
from app.clients.inventory_grpc import InventoryGrpc
from app.exceptions import Upstream


class FakeInventory(inventory_pb2_grpc.InventoryAvailabilityServicer):
    def __init__(self):
        self.batches, self.tokens = [], []
        self.fail: grpc.StatusCode | None = None
        self.delay = 0.0
        self.drop_last = False
        self.slow_first, self.first_done = 0.0, False      # 1re lecture groupée plus lente que l'échéance (cas du premier appel après un redémarrage)
        self.requests, self.moves, self.break_after = [], 0, None

    def StreamStockMovements(self, request, context):
        self.requests.append(request)
        self.tokens.append(dict(context.invocation_metadata()).get("authorization"))
        time.sleep(self.delay)
        for start in range(1, self.moves + 1, 2 if self.break_after else 200):
            if self.break_after is not None and start > self.break_after:
                context.abort(grpc.StatusCode.UNAVAILABLE, "coupure de test")
            end = min(start + (2 if self.break_after else 200), self.moves + 1)
            yield inventory_pb2.StockMovementBatch(items=[
                inventory_pb2.StockMovement(id=i, product_id=1, warehouse_id=2, movement_type="CONSUME", quantity_delta=-1,
                                            occurred_at=Timestamp(seconds=1_800_000_000 + i)) for i in range(start, end)])

    def BatchListCertifiedUnits(self, request, context):
        self.batches.append(list(request.product_ids))
        self.tokens.append(dict(context.invocation_metadata()).get("authorization"))
        pause = self.delay if self.first_done else max(self.delay, self.slow_first)
        self.first_done = True
        time.sleep(pause)
        if self.fail:
            context.abort(self.fail, "refus de test")
        ids = list(request.product_ids)[:-1] if self.drop_last else list(request.product_ids)
        items = []
        for pid in ids:
            units = []
            if pid == 1:
                units = [inventory_pb2.CertifiedUnit(id="u-1", product_id=1, warehouse_id=2, serial_number="SN-1", grade="A",
                                                     certified_at=Timestamp(seconds=1_800_000_000))]
            items.append(inventory_pb2.ProductCertifiedUnits(product_id=pid, units=units))
        return inventory_pb2.BatchListCertifiedUnitsResponse(items=items)


@pytest.fixture
def fake():
    servicer = FakeInventory()
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
    inventory_pb2_grpc.add_InventoryAvailabilityServicer_to_server(servicer, server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    forgotten = []
    client = InventoryGrpc(f"127.0.0.1:{port}", lambda: "jeton", lambda: forgotten.append(True), deadline_seconds=0.5)
    yield servicer, client, forgotten
    client.channel.close()
    server.stop(None)


def test_one_call_per_hundred_products_and_one_entry_per_product(fake):
    servicer, client, _ = fake
    out = client.certified_units(list(range(250, 0, -1)) + [1, 1])
    assert [len(b) for b in servicer.batches] == [100, 100, 50] and sorted(out) == list(range(1, 251))
    assert set(servicer.tokens) == {"Bearer jeton"}
    assert out[2] == []
    assert out[1] == [{"id": "u-1", "product_id": 1, "warehouse_id": 2, "serial_number": "SN-1", "status": "IN_STOCK", "grade": "A",
                       "certified_at": "2027-01-15T08:00:00.000000+00:00"}]


def test_no_product_means_no_call(fake):
    servicer, client, _ = fake
    assert client.certified_units([]) == {} and servicer.batches == []


def test_a_deadline_is_an_unknown_result_never_an_empty_stock(fake):
    servicer, client, _ = fake
    servicer.delay = 1.5
    with pytest.raises(Upstream, match="trop lent"):
        client.certified_units([1])


def test_a_refused_token_is_forgotten(fake):
    servicer, client, forgotten = fake
    servicer.fail = grpc.StatusCode.UNAUTHENTICATED
    with pytest.raises(Upstream, match="jeton"):
        client.certified_units([1])
    assert forgotten == [True]


@pytest.mark.parametrize("code", [grpc.StatusCode.PERMISSION_DENIED, grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.INTERNAL])
def test_any_other_error_is_upstream(fake, code):
    servicer, client, forgotten = fake
    servicer.fail = code
    with pytest.raises(Upstream, match=code.name):
        client.certified_units([1])
    assert forgotten == []


def test_an_incomplete_answer_is_refused(fake):
    servicer, client, _ = fake
    servicer.drop_last = True
    with pytest.raises(Upstream, match="incomplète"):
        client.certified_units([1, 2])


def test_renewed_certificate_files_open_a_new_channel_and_unchanged_ones_do_not(monkeypatch):
    """Logique de relecture, sans réseau (la négociation TLS réelle est testée dans le conteneur : un antivirus peut l'intercepter sur le poste)."""
    opened = []
    monkeypatch.setattr(inventory_grpc, "_channel", lambda *a: opened.append(grpc.insecure_channel("127.0.0.1:1")) or opened[-1])
    with tempfile.TemporaryDirectory() as folder:
        files = [Path(folder) / n for n in ("ca.crt", "client.crt", "client.key")]
        for f in files:
            f.write_text("v1")
        client = InventoryGrpc("stock-service:9090", lambda: "jeton", lambda: None, 1.0, *map(str, files))
        client._current_stub()
        assert len(opened) == 1
        later = files[1].stat().st_mtime_ns + 1_000_000_000
        os.utime(files[1], ns=(later, later))
        client._current_stub()
        client._current_stub()
        assert len(opened) == 2 and client.channel is opened[1]


def test_a_stream_returns_every_movement_without_any_cap(fake):
    servicer, client, _ = fake
    servicer.moves = 5_000  # au-delà de l'ancien plafond de 3 000 lignes du REST paginé
    since = datetime(2026, 9, 1, tzinfo=timezone.utc)
    out = client.movements(since, "CONSUME")
    assert [m["id"] for m in out] == list(range(1, 5_001))
    assert out[0] == {"id": 1, "product_id": 1, "warehouse_id": 2, "movement_type": "CONSUME", "quantity_delta": -1, "reserved_delta": 0,
                      "occurred_at": "2027-01-15T08:00:01.000000+00:00"}
    assert servicer.requests[0].movement_type == "CONSUME" and servicer.requests[0].since.ToDatetime(tzinfo=timezone.utc) == since
    assert servicer.tokens == ["Bearer jeton"]


def test_a_broken_stream_is_an_error_never_a_partial_history(fake):
    servicer, client, _ = fake
    servicer.moves, servicer.break_after = 10, 4
    with pytest.raises(Upstream, match="UNAVAILABLE"):
        client.movements()


def test_the_correlation_id_of_the_current_request_is_sent_to_the_inventory_and_a_new_one_otherwise(fake):
    servicer, client, _ = fake
    from app.core.correlation import current_correlation_id
    assert len(client._correlation_id()) == 36 and client._correlation_id() != client._correlation_id(), "sans requête en cours : un identifiant neuf à chaque appel"
    token = current_correlation_id.set("req-abc-123")
    try:
        assert dict(client._metadata())["x-correlation-id"] == "req-abc-123"
        client.certified_units([1])                                                  # l'appel réel passe avec ces métadonnées
    finally:
        current_correlation_id.reset(token)


def test_a_failed_call_is_logged_with_its_correlation_id_duration_and_channel_state(fake, caplog):
    servicer, client, _ = fake
    servicer.delay = 1.5
    from app.core.correlation import current_correlation_id
    token = current_correlation_id.set("req-timeout-1")
    try:
        with caplog.at_level("WARNING", logger="reloop.access"), pytest.raises(Upstream):
            client.certified_units([1])
    finally:
        current_correlation_id.reset(token)
    record = next(r for r in caplog.records if getattr(r, "event", "") == "inventory_grpc_failed")
    assert record.correlation_id == "req-timeout-1" and "DEADLINE_EXCEEDED" in record.reason and "canal" in record.reason and record.duration_ms >= 450


def test_a_slow_but_successful_call_is_logged_before_it_becomes_a_failure(fake, caplog, monkeypatch):
    servicer, client, _ = fake
    monkeypatch.setattr(inventory_grpc, "SLOW_SECONDS", 0.2)
    client.deadline = 2.0
    servicer.delay = 0.4
    with caplog.at_level("WARNING", logger="reloop.access"):
        client.certified_units([1])
    assert any(getattr(r, "event", "") == "inventory_grpc_slow" for r in caplog.records)


# ---- connexion anticipée : le premier appel d'après un redémarrage de stock ne paie plus la reconnexion -------------------------------------
def _wait_state(client, wanted: str, seconds: float = 6.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if wanted in client._channel_state():
            return True
        time.sleep(0.05)
    return False


def test_the_warmup_connects_the_channel_without_any_business_call(fake):
    servicer, client, _ = fake
    assert "READY" not in client._channel_state()                       # canal neuf : aucune connexion tant qu'on n'a rien demandé
    client.start_warmup()
    try:
        assert _wait_state(client, "READY")
        assert servicer.batches == [] and servicer.tokens == []          # aucun appel métier, aucun jeton envoyé au serveur
    finally:
        client.stop_warmup()


def test_the_warmup_reconnects_by_itself_after_the_server_restarts_and_the_next_call_succeeds():
    servicer = FakeInventory()
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
    inventory_pb2_grpc.add_InventoryAvailabilityServicer_to_server(servicer, server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    client = InventoryGrpc(f"127.0.0.1:{port}", lambda: "jeton", lambda: None, deadline_seconds=1.0)
    client.start_warmup()
    try:
        assert _wait_state(client, "READY")
        server.stop(None).wait()
        again = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
        inventory_pb2_grpc.add_InventoryAvailabilityServicer_to_server(servicer, again)
        for _ in range(50):                                              # le port peut mettre un instant à se libérer
            if again.add_insecure_port(f"127.0.0.1:{port}"):
                break
            time.sleep(0.1)
        again.start()
        try:
            assert _wait_state(client, "READY", 8.0), client._channel_state()      # reconnecté SANS appel métier
            started = time.monotonic()
            assert client.certified_units([1])[1][0]["id"] == "u-1"
            assert time.monotonic() - started < 0.5
        finally:
            again.stop(None)
    finally:
        client.stop_warmup()
        client.channel.close()


def test_a_read_is_replayed_once_after_a_slow_first_call_then_succeeds(fake):
    """Le premier appel après un redémarrage de stock-service pouvait dépasser l'échéance (503 du 12/12) : la lecture est rejouée UNE fois avec une nouvelle échéance."""
    servicer, client, _ = fake
    servicer.slow_first = 0.8                                           # 1re tentative plus lente que l'échéance (0,5 s) ; la 2e est immédiate
    out = client.certified_units([1])
    assert out[1][0]["serial_number"] == "SN-1" and len(servicer.batches) == 2


def test_a_read_is_replayed_only_once_even_if_the_service_stays_down(fake):
    servicer, client, _ = fake
    servicer.fail = grpc.StatusCode.UNAVAILABLE
    with pytest.raises(Upstream, match="UNAVAILABLE"):
        client.certified_units([1])
    assert len(servicer.batches) == 2                                   # une tentative + un rejeu, pas davantage


def test_a_business_refusal_is_never_replayed(fake):
    servicer, client, _ = fake
    servicer.fail = grpc.StatusCode.PERMISSION_DENIED
    with pytest.raises(Upstream):
        client.certified_units([1])
    assert len(servicer.batches) == 1
