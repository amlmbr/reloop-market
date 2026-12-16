"""Connexion anticipée du client gRPC de stock : le canal est joint SANS aucun appel métier, et se reconnecte seul après un redémarrage du serveur. Serveur gRPC local factice, sans réseau."""
import asyncio
import time

import grpc
from inventory.v1 import inventory_pb2, inventory_pb2_grpc

from app.clients.stock_grpc import StockGrpc


class Counting(inventory_pb2_grpc.InventoryAvailabilityServicer):
    def __init__(self):
        self.calls = 0

    async def BatchGetAvailability(self, request, context):
        self.calls += 1
        return inventory_pb2.BatchGetAvailabilityResponse(items=[inventory_pb2.Availability(product_id=p, quantity_available=3, status=inventory_pb2.IN_STOCK) for p in request.product_ids])


async def ready(stock: StockGrpc, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if stock.channel.get_state() == grpc.ChannelConnectivity.READY:
            return True
        await asyncio.sleep(0.05)
    return False


async def serve(servicer, port=0):
    server = grpc.aio.server()
    inventory_pb2_grpc.add_InventoryAvailabilityServicer_to_server(servicer, server)
    bound = server.add_insecure_port(f"127.0.0.1:{port}")
    await server.start()
    return server, bound


def test_the_warmup_joins_the_channel_without_any_business_call_and_reconnects_after_a_restart():
    async def scenario():
        servicer = Counting()
        server, port = await serve(servicer)
        stock = StockGrpc(f"127.0.0.1:{port}", deadline_seconds=1.0)
        assert stock.channel.get_state() != grpc.ChannelConnectivity.READY       # canal neuf : rien n'est connecté tant qu'on ne demande rien
        stock.start_warmup()
        assert await ready(stock, 4.0) and servicer.calls == 0                   # joint, et aucun appel métier
        await server.stop(None)
        again, _ = await serve(servicer, port)
        try:
            assert await ready(stock, 8.0)                                       # reconnecté tout seul
            started = time.monotonic()
            got = await stock.availability([1], "jeton", "corr-1")
            assert got == {1: (3, "IN_STOCK")} and time.monotonic() - started < 0.5
        finally:
            await stock.close()
            await again.stop(None)
    asyncio.run(scenario())
