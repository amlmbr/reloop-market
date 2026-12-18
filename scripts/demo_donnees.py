#!/usr/bin/env python3
"""Données SIMULÉES pour la démonstration, créées par l'API (donc avec les vraies règles métier) : commandes à différents états, livraisons terminées, réparations de plusieurs secteurs
avec un réparateur partenaire à chaque étape, et une LIVRAISON EN COURS dont le livreur se déplace en temps réel sur la carte du client.

    .venv/Scripts/python scripts/demo_donnees.py donnees              # commandes, livraisons terminées, réparations avec réparateurs (rejouable : ajoute de nouvelles données à chaque passage)
    .venv/Scripts/python scripts/demo_donnees.py livraison --minutes 6 # une commande de customer.a, prise en charge, puis position simulée du livreur toutes les 5 s ; reste « en cours » (--confirm : livrée à la fin)

Aucune carte réelle, aucun paiement réel : paiement simulé de la plateforme. Les positions sont marquées « simulées » (la carte du client l'indique).
"""
from __future__ import annotations

import argparse
import sys
import time
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests" / "integration" / "auth"))
import kc  # noqa: E402

GATEWAY = "http://127.0.0.1:18081"
PW = kc.seed_password()


def token(client: str, user: str) -> dict:
    return {"Authorization": "Bearer " + kc.login(client, user, PW).access_token}


def call(method: str, path: str, headers: dict, **kw) -> httpx.Response:
    r = httpx.request(method, GATEWAY + path, headers=headers, timeout=60, **kw)
    return r


def in_stock_products(n: int) -> list[dict]:
    items = httpx.get(f"{GATEWAY}/v1/catalog/public/products", params={"page_size": 24}, timeout=30).json()["items"]
    ids = ",".join(str(i["productId"]) for i in items)
    stock = {a["product_id"]: a["quantity_available"] for a in httpx.get(f"{GATEWAY}/v1/availability", params={"product_ids": ids}, headers=token("reloop-customer-web", "customer.a"), timeout=30).json()}
    return [i for i in items if stock.get(i["productId"], 0) >= 3][:n]


def place_order(headers: dict, product_id: int, qty: int = 1) -> int:
    r = call("POST", "/v1/orders", headers={**headers, "Idempotency-Key": "demo-" + uuid.uuid4().hex}, json={"items": [{"product_id": product_id, "quantity": qty}]})
    r.raise_for_status()
    return r.json()["id"]


def delivery_of(logistics: dict, order_id: int) -> int:
    items = call("GET", "/v1/deliveries", logistics, params={"q": str(order_id)}).json()["items"]
    return next(d["id"] for d in items if d["order_id"] == order_id)


def courier_id(courier: dict) -> int:
    return call("GET", "/v1/couriers/me", courier).json()["id"]


def deliver_steps(order_id: int, steps: list[str]) -> int:
    logistics, courier = token("reloop-admin-web", "logistics.demo"), token("reloop-admin-web", "courier.a")
    call("POST", f"/v1/orders/{order_id}/transitions", logistics, json={"to": "PREPARING"}).raise_for_status()
    did = delivery_of(logistics, order_id)
    plan = {"ready": (logistics, {}), "assign": (logistics, {"courier_id": courier_id(courier), "reason": "démonstration"}), "pickup": (courier, {}), "start": (courier, {}), "confirm": (courier, {"received_by": "Accueil"})}
    for s in steps:
        who, body = plan[s]
        call("POST", f"/v1/deliveries/{did}/{s}", who, json=body).raise_for_status()
    return did


def free_courier() -> int:
    """Libère le livreur de démonstration : chaque démonstration laisse des missions en cours et la capacité d'un livreur est limitée (5 missions actives). On termine les anciennes missions de démonstration
    (livrées) avant d'en créer de nouvelles ; sans cela l'affectation d'une nouvelle livraison est refusée (COURIER_AT_CAPACITY)."""
    courier, logistics = token("reloop-admin-web", "courier.a"), token("reloop-admin-web", "logistics.demo")
    n = 0
    for state, steps in (("IN_DELIVERY", ["confirm"]), ("PICKED_UP", ["start", "confirm"])):
        items = call("GET", "/v1/deliveries", courier, params={"state": state, "page_size": 50}).json().get("items", [])
        for d in items:
            for step in steps:
                call("POST", f"/v1/deliveries/{d['id']}/{step}", courier, json={"received_by": "Accueil"} if step == "confirm" else {})
            n += 1
    for d in call("GET", "/v1/deliveries", courier, params={"state": "ASSIGNED", "page_size": 50}).json().get("items", []):
        call("POST", f"/v1/deliveries/{d['id']}/unassign", logistics, json={"reason": "fin de démonstration"})
        n += 1
    return n


def seed_data() -> None:
    print(f"{free_courier()} ancienne(s) mission(s) de démonstration terminée(s) ou libérée(s)")
    customers = [token("reloop-customer-web", "customer.a"), token("reloop-customer-web", "customer.b")]
    products = in_stock_products(8)
    if len(products) < 4:
        sys.exit("pas assez de références en stock pour simuler des commandes")
    print(f"commandes à différents états ({len(products)} références en stock)")
    for i, p in enumerate(products[:6]):
        oid = place_order(customers[i % 2], p["productId"], 1 + i % 2)
        if i < 2:                                                         # livrées de bout en bout
            deliver_steps(oid, ["ready", "assign", "pickup", "start", "confirm"])
            print(f"  commande {oid} : livrée")
        elif i == 2:                                                      # en cours de livraison
            deliver_steps(oid, ["ready", "assign", "pickup", "start"])
            print(f"  commande {oid} : en cours de livraison")
        elif i == 3:                                                      # prête, livreur affecté
            deliver_steps(oid, ["ready", "assign"])
            print(f"  commande {oid} : livreur affecté")
        else:
            print(f"  commande {oid} : payée")

    print("réparations par secteur, avec un réparateur partenaire à chaque étape")
    sales = token("reloop-admin-web", "sales.demo")
    models = call("GET", "/v1/repairs/equipment-models", sales).json()
    model = models[0]["model"] if models else "Machine Pro X200"
    cases = [("RAIL", "MOTOR", "Moteur de traction : surchauffe en charge", ["CONTACTED"]),
             ("AERONAUTICS", "PUMP", "Pompe hydraulique : fuite au joint", ["CONTACTED", "ACCEPTED"]),
             ("AUTOMOTIVE", "ELECTRONIC_BOARD", "Calculateur : défaut intermittent", ["CONTACTED", "ACCEPTED", "IN_PROGRESS"]),
             ("INDUSTRIAL", "MOTOR", "Moteur d'entraînement : bruit anormal", ["CONTACTED", "ACCEPTED", "IN_PROGRESS", "COMPLETED"]),
             ("MARITIME", "PUMP", "Pompe de cale : débit insuffisant", [])]
    for i, (sector, category, symptom, flow) in enumerate(cases):
        r = call("POST", "/v1/repairs", {**customers[i % 2], "Idempotency-Key": "demo-" + uuid.uuid4().hex}, json={"equipment_model": model, "symptom": symptom, "category": category, "sector": sector, "urgency": "HIGH" if i == 0 else "NORMAL"})
        r.raise_for_status()
        rid = r.json()["id"]
        for step in flow:
            if step == "CONTACTED":
                sug = call("GET", f"/v1/repairs/{rid}/repairer-suggestions", sales).json()["suggestions"]
                if not sug:
                    break
                call("PUT", f"/v1/repairs/{rid}/assignment", sales, json={"repairer_id": sug[0]["repairer"]["id"], "note": "Intervention demandée par le client"}).raise_for_status()
            else:
                call("PUT", f"/v1/repairs/{rid}/assignment/status", sales, json={"status": step}).raise_for_status()
        print(f"  {sector} / {category} : {flow[-1] if flow else 'sans réparateur (à contacter)'}")
    print("terminé : voir Commandes, Livraisons, Réparations et Réparateurs dans le back-office, Mes commandes et Mes réparations dans la boutique.")


def live_delivery(minutes: float, confirm: bool, phase_pause: float = 20) -> None:
    free_courier()
    customer = token("reloop-customer-web", "customer.a")
    courier = token("reloop-admin-web", "courier.a")
    product = in_stock_products(1)[0]
    oid = place_order(customer, product["productId"])
    # Phases visibles côté client : 1) préparation : seule la destination (maison) ; 2) prêt, puis livreur affecté : carte du livreur affecté, sans position ; 3) prise en charge : le vélo apparaît et se déplace.
    logistics, courier_h = token("reloop-admin-web", "logistics.demo"), token("reloop-admin-web", "courier.a")
    call("POST", f"/v1/orders/{oid}/transitions", logistics, json={"to": "PREPARING"}).raise_for_status()
    did = delivery_of(logistics, oid)
    print(f"commande {oid}, livraison {did} : en préparation (destination seule sur la carte du client).", flush=True)
    time.sleep(phase_pause)
    call("POST", f"/v1/deliveries/{did}/ready", logistics, json={}).raise_for_status()
    time.sleep(phase_pause / 2)
    call("POST", f"/v1/deliveries/{did}/assign", logistics, json={"courier_id": courier_id(courier_h), "reason": "démonstration"}).raise_for_status()
    print("  livreur affecté (le client voit son nom, sans position).", flush=True)
    time.sleep(phase_pause)
    call("POST", f"/v1/deliveries/{did}/pickup", courier_h, json={}).raise_for_status()
    call("POST", f"/v1/deliveries/{did}/start", courier_h, json={}).raise_for_status()
    print("  colis pris en charge : le vélo apparaît et se déplace.")
    print(f"commande {oid}, livraison {did} : en cours.")
    print(f"  Client (customer.a) : http://localhost:8081/order/{oid}  → carte « Suivi en direct » ; ou Mes commandes → commande n° {oid}")
    print(f"  Livreur (courier.a) : http://localhost:8082/courier ;  Logistique : http://localhost:8082/deliveries")
    # Trajet vers la destination du client (lue dans le suivi : la ville de livraison de la commande) : le livreur part à une dizaine de kilomètres et s'en rapproche.
    dest = call("GET", f"/v1/orders/{oid}/tracking", customer).json().get("destination") or {"latitude": 48.8566, "longitude": 2.3522}
    target = (dest["latitude"], dest["longitude"])
    start = (target[0] - 0.07, target[1] - 0.05)
    end = (target[0] - 0.003, target[1] - 0.002)         # le livreur s'arrête à environ 400 m du client : les deux repères restent distincts sur la carte
    steps = max(int(minutes * 60 / 5), 2)
    for i in range(steps + 1):
        f = i / steps
        lat, lon = start[0] + (end[0] - start[0]) * f, start[1] + (end[1] - start[1]) * f + 0.004 * __import__("math").sin(f * 6.28)
        r = call("PUT", f"/v1/deliveries/{did}/position", courier, json={"latitude": round(lat, 6), "longitude": round(lon, 6), "accuracy_m": 12, "simulated": True})
        if r.status_code >= 300:
            print("position refusée :", r.status_code, r.text[:120])
            break
        print(f"\r  position {i}/{steps}", end="", flush=True)
        time.sleep(5)
    print()
    if confirm:
        call("POST", f"/v1/deliveries/{did}/confirm", courier, json={"received_by": "Accueil"}).raise_for_status()
        print("livraison confirmée.")
    else:
        print("le livreur est arrivé ; la livraison reste « en cours » (relancer pour un nouveau trajet, ou --confirm).")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("donnees")
    lv = sub.add_parser("livraison")
    lv.add_argument("--minutes", type=float, default=6)
    lv.add_argument("--confirm", action="store_true")
    lv.add_argument("--pause", type=float, default=20, help="secondes de chaque phase avant le départ (préparation, prêt, livreur affecté)")
    a = ap.parse_args()
    seed_data() if a.cmd == "donnees" else live_delivery(a.minutes, a.confirm, a.pause)
    return 0


if __name__ == "__main__":
    sys.exit(main())
