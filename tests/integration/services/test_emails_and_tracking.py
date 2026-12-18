"""E-mails au client (commande confirmée, colis pris en charge) et suivi du livreur sur carte, sur la pile réelle. Les e-mails sont lus dans Mailpit (capture locale)."""
import time
from datetime import datetime, timedelta, timezone

import httpx

from conftest import ORDERS, auth, q
from test_deliveries import act, assigned_delivery, call, couriers_available  # noqa: F401  (fixture réutilisée)
from test_orders_service import make_product  # noqa: F401  (fixture)

MAILPIT = "http://127.0.0.1:18025/api/v1"


def mail_for(subject_part: str, since: datetime, timeout: float = 40):
    """Messages dont le sujet contient `subject_part`, reçus depuis `since` (les numéros de commande peuvent avoir servi à une recette précédente)."""
    end = time.monotonic() + timeout
    while True:
        items = httpx.get(f"{MAILPIT}/messages", params={"limit": 200}, timeout=10).json()["messages"]
        found = [m for m in items if subject_part in m["Subject"] and datetime.fromisoformat(m["Created"].replace("Z", "+00:00")) >= since]
        if found or time.monotonic() > end:
            return [httpx.get(f"{MAILPIT}/message/{m['ID']}", timeout=10).json() for m in found]
        time.sleep(1)


def tracking(token, oid):
    return httpx.get(f"{ORDERS}/v1/orders/{oid}/tracking", headers=auth(token), timeout=30)


def test_one_email_when_the_order_is_confirmed_and_one_when_the_courier_picks_up(tokens, make_product, su):
    since = datetime.now(timezone.utc) - timedelta(seconds=5)
    pid, oid, did = assigned_delivery(tokens, make_product)
    confirmation = mail_for(f"commande {oid} est confirmée", since)
    assert len(confirmation) == 1, confirmation
    to = [a["Address"] for a in confirmation[0]["To"]]
    assert to == [q(su, "SELECT email FROM orders.customers WHERE id = 1")[0][0]], "l'e-mail part vers la fiche du client qui a commandé"
    assert f"/order/{oid}" in confirmation[0]["Text"] and "Total :" in confirmation[0]["Text"]

    assert act(tokens, "courier", did, "pickup").status_code == 200
    assert act(tokens, "courier", did, "pickup").status_code == 200, "rejeu"
    pickup = mail_for(f"colis est en route · commande {oid}", since)
    assert len(pickup) == 1, "un seul e-mail malgré le rejeu"
    assert "vient vers vous" in pickup[0]["Text"]
    assert q(su, "SELECT kind, status FROM orders.customer_emails WHERE order_id = %s ORDER BY kind", (oid,)) == [("ORDER_CONFIRMED", "SENT"), ("PARCEL_PICKED_UP", "SENT")]


def test_the_position_is_visible_to_the_owner_only_while_the_parcel_is_on_the_way(tokens, make_product, su):
    pid, oid, did = assigned_delivery(tokens, make_product)
    here = {"latitude": 45.75, "longitude": 4.85, "accuracy_m": 12}
    assert call("PUT", f"/v1/deliveries/{did}/position", tokens["courier"], json=here).status_code == 409, "pas de position avant la prise en charge"
    before = tracking(tokens["customer"], oid).json()
    assert before["position"] is None and before["courier_name"] is None and before["destination"]["approximate"] is True

    assert act(tokens, "courier", did, "pickup").status_code == 200
    assert call("PUT", f"/v1/deliveries/{did}/position", tokens["courier_b"], json=here).status_code == 404, "la mission d'un autre livreur est introuvable"
    assert call("PUT", f"/v1/deliveries/{did}/position", tokens["logistics"], json=here).status_code == 403
    assert call("PUT", f"/v1/deliveries/{did}/position", tokens["courier"], json={"latitude": 120, "longitude": 4}).status_code == 422
    assert call("PUT", f"/v1/deliveries/{did}/position", tokens["courier"], json=here).status_code == 200
    assert act(tokens, "courier", did, "start").status_code == 200
    assert call("PUT", f"/v1/deliveries/{did}/position", tokens["courier"], json={**here, "latitude": 45.76, "simulated": True}).status_code == 200

    seen = tracking(tokens["customer"], oid).json()
    assert seen["position"]["latitude"] == 45.76 and seen["position"]["simulated"] is True and seen["courier_name"]
    assert q(su, "SELECT count(*) FROM orders.courier_positions WHERE shipment_id = %s", (did,)) == [(1,)], "dernière position seulement"
    assert tracking(tokens["customer_b"], oid).status_code == 404, "un autre client ne voit rien"
    assert tracking(tokens["courier"], oid).status_code == 403
    assert httpx.get(f"{ORDERS}/v1/orders/{oid}/tracking", timeout=30).status_code == 401

    assert act(tokens, "courier", did, "confirm", {"received_by": "Essai"}).status_code == 200
    after = tracking(tokens["customer"], oid).json()
    assert after["delivery_state"] == "DELIVERED" and after["position"] is None and after["courier_name"] is None
    assert q(su, "SELECT count(*) FROM orders.courier_positions WHERE shipment_id = %s", (did,)) == [(0,)], "effacée à la remise"
