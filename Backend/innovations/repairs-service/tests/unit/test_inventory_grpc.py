"""Client gRPC de l'inventaire contre un serveur gRPC local factice : lots de 100, jeton, échéance, erreurs. Le vrai stock-service
est exercé par tests/integration/repairs/test_grpc_inventory.py."""
import os
import tempfile
import time
from concurrent import futures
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

    def BatchListCertifiedUnits(self, request, context):
        self.batches.append(list(request.product_ids))
        self.tokens.append(dict(context.invocation_metadata()).get("authorization"))
        time.sleep(self.delay)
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
