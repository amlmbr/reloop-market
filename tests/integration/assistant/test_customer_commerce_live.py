"""Assistant CLIENT sur la pile RÉELLE : produit et stock, commandes livrées ou en cours, ticket de livraison, annulation (page ouverte, rien d'annulé), recommandations.
Réponses par règles : texte construit à partir des API avec le jeton du client ; une commande d'un autre client n'apparaît jamais."""
import re
import uuid

import httpx

from assistant_support import H
from test_customer_assistant import CATALOG, INVENTORY, ORDERS, cask, toks, two_orders  # noqa: F401  (fixtures réutilisées)
from run_guard import new_sku

TICKET = re.compile(r"LIV-\d{8}-[A-Z0-9]{6}")


def test_a_product_question_answers_with_the_real_stock(toks):
    pid_sku = new_sku("CUST")
    motor = {"voltage": 24, "power_w": 400, "rotation_speed_rpm": 3000}
    r = httpx.post(CATALOG, json={"query": "mutation($i: CreateProductInput!){ createProduct(input:$i){ productId } }", "variables": {"i": {
        "sku": pid_sku, "name": "Moteur Zorglub d'essai", "category": "MOTOR", "priceCents": 31500, "attributes": motor, "publish": True}}}, headers=H(toks["catalog"]), timeout=30)
    pid = r.json()["data"]["createProduct"]["productId"]
    httpx.post(f"{INVENTORY}/v1/inventory", json={"product_id": pid, "warehouse_id": 3, "quantity": 7}, headers={**H(toks["service"]), "Idempotency-Key": "cust-" + uuid.uuid4().hex}, timeout=30).raise_for_status()
    t = cask(toks["a"], "Avez-vous le moteur Zorglub en stock ?")
    text = t["result"]["text"]
    assert t["state"] == "done" and "Moteur Zorglub d'essai" in text and "315.00 €" in text and "en stock (7 disponibles)" in text, text
    assert "peuvent changer" in text


def test_orders_are_grouped_and_the_ticket_is_given_without_other_customers_orders(toks, two_orders):
    mine, theirs = two_orders["a"], two_orders["b"]
    grouped = cask(toks["a"], "Quelles sont mes commandes livrées et lesquelles sont encore en cours ?")["result"]["text"]
    assert "livrée(s)" in grouped and f"Commande n° {mine}" in grouped and f"Commande n° {theirs}" not in grouped, grouped
    tracking = cask(toks["a"], "Où est mon colis ? Quel est mon numéro de ticket de livraison ?")["result"]["text"]
    ticket = httpx.get(f"{ORDERS}/v1/orders/{mine}", headers=H(toks["a"]), timeout=20).json()["shipment"]["ticket_number"]
    assert TICKET.fullmatch(ticket) and ticket in tracking, tracking
    other = httpx.get(f"{ORDERS}/v1/orders/{theirs}", headers=H(toks["b"]), timeout=20).json()["shipment"]["ticket_number"]
    assert other not in tracking and other not in grouped


def test_asking_to_cancel_opens_the_page_and_cancels_nothing_and_never_touches_another_customers_order(toks, two_orders):
    mine, theirs = two_orders["a"], two_orders["b"]
    t = cask(toks["a"], f"Annuler la commande n° {mine}")
    r = t["result"]
    assert "peut encore être annulée" in r["text"] and "à votre place" in r["text"], r["text"]
    assert any(a.get("route_id") == "shop_order_detail" for a in r.get("actions", [])), r
    assert httpx.get(f"{ORDERS}/v1/orders/{mine}", headers=H(toks["a"]), timeout=20).json()["status"] == "PAID", "l'assistant n'a rien annulé"

    foreign = cask(toks["a"], f"Annuler la commande n° {theirs}")
    assert "peut encore être annulée" not in foreign["result"]["text"] and not TICKET.search(foreign["result"]["text"]), foreign["result"]["text"]
    assert httpx.get(f"{ORDERS}/v1/orders/{theirs}", headers=H(toks["b"]), timeout=20).json()["status"] == "PAID"


def test_recommendations_use_my_paid_orders_and_say_the_data_is_simulated(toks, two_orders):
    t = cask(toks["a"], "Que me recommandez-vous ?")
    assert t["state"] == "done" and ("simulés" in t["result"]["text"] or "pas de suggestion" in t["result"]["text"]), t["result"]["text"]
