"""Assistant CLIENT : questions sur un produit et son stock, commandes livrées ou en cours, ticket et suivi de livraison, annulation (la page s'ouvre, rien n'est annulé),
recommandations. Tout est traité par règles, sans modèle, avec le jeton du client ; l'identité ne vient jamais du texte du message."""
import json

import pytest

from app.services import customer_agent as CA
from test_customer_assistant import FakeGateway, MemoryRepo, NoModel, ask, customer_agent, run

STOCK = {"product_id": 2, "availability": {}}


def part(pid, name, sku, price_cents, status, qty):
    return {"productId": pid, "sku": sku, "name": name, "category": "MOTOR", "priceCents": price_cents, "currency": "EUR", "condition": "REFURBISHED", "sector": "AERONAUTICS",
            "brand": None, "manufacturerRef": None, "compatibility": []}, {"product_id": pid, "status": status, "quantity_available": qty}


def catalogue(*rows):
    items = [p for p, _ in rows]
    return {"data": {"products": {"total": len(items), "items": items}}}, [a for _, a in rows]


def order(oid, status, ticket=None, total=10000):
    return {"id": oid, "customer_id": 7, "status": status, "total_cents": total, "currency": "EUR", "created_at": "2026-12-01T10:00:00Z", "updated_at": "2026-12-01T10:00:00Z", "ticket_number": ticket}


ORDERS = {"total": 4, "items": [order(4, "PREPARING", "LIV-20261208-AAAAAA"), order(3, "DELIVERED", "LIV-20261201-BBBBBB"), order(2, "PAYMENT_FAILED"), order(1, "DELIVERED", "LIV-20261120-CCCCCC")]}


@pytest.mark.parametrize("message,category,sector", [
    ("Avez-vous un moteur en stock ?", "MOTOR", None),
    ("Y a-t-il des moteurs pour l'aéronautique disponibles ?", "MOTOR", "AERONAUTICS"),
    ("Combien coûte une pompe ?", "PUMP", None),
    ("Le capteur de pression est-il disponible ?", "SENSOR", None),
])
def test_a_product_question_is_recognised_by_rules(message, category, sector):
    intent = CA.parse_customer_intent(message)
    assert intent["kind"] == "stock" and intent["args"]["category"] == category and intent["args"]["sector"] == sector


@pytest.mark.parametrize("message,kind", [
    ("Quelles sont mes commandes livrées ?", "orders"), ("Lesquelles de mes commandes sont encore en cours ?", "orders"),
    ("Où est mon colis ?", "tracking"), ("Quel est mon numéro de ticket de livraison ?", "tracking"),
    ("Je veux annuler ma commande", "cancel"), ("Annuler la commande n° 4", "cancel"),
    ("Que me recommandez-vous ?", "recommend"), ("Quoi acheter avec ma dernière commande ?", "recommend"),
])
def test_orders_tracking_cancellation_and_recommendations_are_recognised(message, kind):
    assert CA.parse_customer_intent(message)["kind"] == kind


def test_questions_about_how_things_work_still_go_to_the_documents_or_the_model():
    assert CA.parse_customer_intent("Comment est calculée la disponibilité ?") is None
    assert CA.parse_customer_intent("Comment passer une commande ?")["kind"] == "help"


def test_the_stock_answer_lists_availability_and_prices_without_the_model():
    NoModel.calls = 0
    graphql, availability = catalogue(part(5, "Moteur d'actionneur de volet", "AERMOT02", 59920, "IN_STOCK", 8), part(6, "Servomoteur de gouverne", "AERMOT01", 83890, "OUT_OF_STOCK", 0))
    gw = FakeGateway({"/v1/catalog/graphql": graphql, "/v1/availability": availability})
    repo = MemoryRepo()
    res, _ = run(ask(customer_agent(gw, repo), repo, "Avez-vous un moteur en stock ?"))
    assert res["mode"] == "deterministic" and NoModel.calls == 0
    assert "Moteur d'actionneur de volet (réf. AERMOT02) — 599.20 € — en stock (8 disponibles)" in res["text"]
    assert "Servomoteur de gouverne" in res["text"] and "indisponible pour le moment" in res["text"] and "peuvent changer" in res["text"]
    assert all(c["token"] == "JETON-CLIENT-A" for c in gw.calls)


def test_orders_are_grouped_into_in_progress_delivered_and_closed_with_their_tickets():
    gw = FakeGateway({"/v1/orders": ORDERS})
    repo = MemoryRepo()
    res, _ = run(ask(customer_agent(gw, repo), repo, "Quelles sont mes commandes livrées et lesquelles sont encore en cours ?"))
    text = res["text"]
    assert "2 livrée(s), 1 en cours, 1 annulée(s) ou refusée(s)" in text
    assert text.index("En cours :") < text.index("Livrées :") < text.index("Annulées ou refusées :")
    assert "Commande n° 4" in text and "LIV-20261208-AAAAAA" in text and "Commande n° 2" in text and "paiement a été refusé" in text


def test_tracking_gives_the_ticket_and_says_the_order_can_still_be_cancelled_before_the_courier():
    gw = FakeGateway({"/v1/orders": ORDERS})
    repo = MemoryRepo()
    res, _ = run(ask(customer_agent(gw, repo), repo, "Où est mon colis ?"))
    assert "ticket LIV-20261208-AAAAAA — en préparation" in res["text"] and "tant que le livreur n'a pas pris le colis" in res["text"]
    assert "LIV-20261201-BBBBBB" in res["text"]


def detail(status, can_cancel):
    return {**order(4, status, "LIV-20261208-AAAAAA"), "items": [{"product_id": 5, "name": "Moteur d'actionneur", "quantity": 1, "unit_price_cents": 59920, "discount_percent": 0}], "history": [],
            "shipment": {"ticket_number": "LIV-20261208-AAAAAA", "carrier": "Transporteur simulé", "status": "TICKET_ISSUED" if can_cancel else "PICKED_UP", "can_cancel": can_cancel,
                         "cancel_reason_code": None, "events": []}}


def test_asking_to_cancel_opens_the_page_but_cancels_nothing():
    gw = FakeGateway({"/v1/orders": {"total": 1, "items": [order(4, "PREPARING", "LIV-20261208-AAAAAA")]}, "/v1/orders/4": detail("PREPARING", True)})
    repo = MemoryRepo()
    res, _ = run(ask(customer_agent(gw, repo), repo, "Je veux annuler ma commande"))
    assert "peut encore être annulée" in res["text"] and "Je ne peux pas l'annuler à votre place" in res["text"]
    assert any(a["route_id"] == "shop_order_detail" for a in res["actions"])
    assert all(c["method"] == "GET" for c in gw.calls), "aucune écriture : l'assistant ne confirme jamais une annulation"


def test_a_picked_up_order_cannot_be_cancelled_and_the_assistant_says_why():
    gw = FakeGateway({"/v1/orders/4": detail("SHIPPED", False)})
    repo = MemoryRepo()
    res, _ = run(ask(customer_agent(gw, repo), repo, "Annuler la commande n° 4"))
    assert "ne peut pas être annulée" in res["text"] and "livreur a déjà pris le colis" in res["text"] and res["actions"] == []


def test_recommendations_come_from_my_paid_orders_with_the_discount_and_the_simulated_data_warning():
    rec = {"model_version": "item2vec-test", "training_data": "paniers SIMULÉS", "items": [
        {"product_id": 9, "sku": "AERACC02", "name": "Joint hydraulique", "price_cents": 4880, "discount_percent": 10, "with_product_id": 5, "discounted_price_cents": 4392, "estimated": False, "shared_equipment_models": ["X"]},
        {"product_id": 10, "sku": "AERNEW01", "name": "Nouveau capteur", "price_cents": 9000, "discount_percent": None, "with_product_id": None, "discounted_price_cents": None, "estimated": True, "shared_equipment_models": []}]}
    gw = FakeGateway({"/v1/orders": ORDERS, "/v1/orders/4": detail("PREPARING", True), "/v1/orders/3": detail("DELIVERED", False), "/v1/orders/1": detail("DELIVERED", False),
                      "/v1/recommendations/basket": rec})
    repo = MemoryRepo()
    res, _ = run(ask(customer_agent(gw, repo), repo, "Que me recommandez-vous ?"))
    text = res["text"]
    assert "Joint hydraulique (réf. AERACC02) — 48.80 € — remise −10 % si vous la prenez avec Moteur d'actionneur : 43.92 €" in text
    assert "suggestion estimée" in text and "paniers simulés" in text
    basket_call = next(c for c in gw.calls if c["path"] == "/v1/recommendations/basket")
    assert basket_call["params"]["product_ids"] == [5] and "customer_id" not in json.dumps(basket_call["params"])


def test_without_a_paid_order_nothing_is_recommended():
    gw = FakeGateway({"/v1/orders": {"total": 1, "items": [order(2, "PAYMENT_FAILED")]}})
    repo = MemoryRepo()
    res, _ = run(ask(customer_agent(gw, repo), repo, "Que me conseillez-vous ?"))
    assert "pas encore de commande payée" in res["text"]
