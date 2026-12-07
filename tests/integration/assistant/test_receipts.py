"""Réceptions de stock sur la pile RÉELLE (service Stock, catalogue, Keycloak) : extraction et validation n'écrivent rien ; l'application ajoute EXACTEMENT les quantités documentées ;
un document rejoué ne double rien ; politique automatique explicite ; liste collée dans la conversation lue par le code ; panne du service Stock pendant l'écriture sans double effet."""
import base64
import io
import json
import subprocess
import time
import uuid

import httpx
import pytest

from assistant_support import ASSISTANT, GATEWAY, H, kc
from run_guard import new_sku  # noqa: E402  (SKU marqué par l'identité de l'exécution : voir tests/run_guard.py)

RC = f"{ASSISTANT}/v1/assistant/receipts"
CATALOG = "http://127.0.0.1:8004/v1/catalog/graphql"
HEAD = "receipt_ref;line_ref;sku;warehouse;quantity;unit;serial_number;qc_state;origin\n"


def ref() -> str:
    return "BR-IT-" + uuid.uuid4().hex[:10].upper()


def csv(r, *rows):
    return HEAD + "".join(f"{r};{x}\n" for x in rows)


def upload(tok, fmt, content, r=None, review_only=True, encoding="text"):
    return httpx.post(RC, json={"format": fmt, "content": content, "encoding": encoding, **({"receipt_ref": r} if r else {}), "review_only": review_only}, headers=H(tok), timeout=120)


def stock_of(tok, pid, wid):
    d = httpx.get(f"{GATEWAY}/v1/inventory", params={"product_id": pid, "warehouse_id": wid}, headers=H(tok), timeout=30).json()
    return d["items"][0]["quantity_on_hand"] if d["items"] else 0


def movements_with(tok, pid, wid, reference):
    d = httpx.get(f"{GATEWAY}/v1/inventory/movements", params={"product_id": pid, "warehouse_id": wid, "page_size": 100}, headers=H(tok), timeout=30).json()
    return [m for m in d["items"] if m["reference"] == reference]


@pytest.fixture(scope="module")
def world(tokens):
    wh = httpx.get(f"{GATEWAY}/v1/warehouses", headers=H(tokens["admin"]), timeout=30).json()
    w = next(x for x in wh if x["id"] == 3)
    sku = new_sku("RCPT")
    pump = {"voltage": 230, "flow_rate": 150, "pressure": 15, "dimensions": {"length_mm": 100}}
    r = httpx.post(CATALOG, json={"query": "mutation($i: CreateProductInput!){ createProduct(input:$i){ productId } }",
                                  "variables": {"i": {"sku": sku, "name": "Pompe d'essai réception", "category": "PUMP", "priceCents": 5100, "attributes": pump, "publish": True}}}, headers=H(tokens["catalog_manager"]), timeout=30)
    pid = r.json()["data"]["createProduct"]["productId"]
    yield {"sku": sku, "pid": pid, "wid": w["id"], "wcode": w["code"]}


@pytest.fixture(autouse=True)
def policy_reset(tokens):
    """La politique automatique est remise à son état par défaut (désactivée, aucun entrepôt) après chaque test."""
    yield
    httpx.put(f"{RC}/policy", json={"auto_apply_enabled": False, "allowed_roles": ["admin"], "allowed_warehouses": [], "allowed_formats": ["json", "csv"], "max_lines": 200,
                                    "max_quantity_per_line": 50, "max_total_quantity": 500}, headers=H(tokens["admin"]), timeout=30)


def test_extraction_and_validation_write_nothing_then_the_application_adds_exactly_the_documented_quantity(tokens, world):
    t, w = tokens["admin"], world
    before = stock_of(t, w["pid"], w["wid"])
    r = ref()
    doc = csv(r, f"A1;{w['sku']};{w['wcode']};6;unité;;PASSED;Fournisseur d'essai", f"A2;{w['sku']};{w['wcode']};1;unité;SN-{r};;Fournisseur d'essai", f"A3;{w['sku']};{w['wcode']};4;kg;;PASSED;Fournisseur d'essai")
    up = upload(t, "csv", doc, review_only=True)
    assert up.status_code == 201, up.text
    v = up.json()
    assert up.headers["Location"] == f"/v1/assistant/receipts/{v['id']}"
    L = {l["line_ref"]: l for l in v["lines"]}
    assert (L["A1"]["status"], L["A2"]["status"], L["A3"]["status"]) == ("valid", "valid", "pending") and "non convertible" in L["A3"]["reason"] and v["state"] == "validated"
    assert stock_of(t, w["pid"], w["wid"]) == before                                           # extraction + validation : le stock n'a pas bougé
    ap = httpx.post(f"{RC}/{v['id']}/apply", headers=H(t), timeout=120)
    assert ap.status_code == 200, ap.text
    v2 = ap.json()
    L2 = {l["line_ref"]: l for l in v2["lines"]}
    assert (L2["A1"]["status"], L2["A2"]["status"], L2["A3"]["status"]) == ("applied", "applied", "pending") and v2["state"] == "partial"
    assert stock_of(t, w["pid"], w["wid"]) == before + 6                                       # +6 (quantité contrôlée), l'exemplaire en attente de contrôle n'ajoute RIEN de vendable
    unit = httpx.get(f"{GATEWAY}/v1/inventory/units", params={"product_id": w["pid"], "warehouse_id": w["wid"]}, headers=H(t), timeout=30).json()["items"]
    mine = [u for u in unit if u["serial_number"] == f"SN-{r}"]
    assert len(mine) == 1 and mine[0]["status"] == "PENDING_QC" and mine[0]["origin"].startswith(f"RCPT:{r}:A2")
    assert len(movements_with(t, w["pid"], w["wid"], f"RCPT:{r}:A1")) == 1
    b = v2["balance"]
    assert b["applied"] == 2 and b["pending"] == 1 and b["quantities"]["applied"] == 7 and b["quantities"]["pending"] == 0
    assert L2["A1"]["applied_by"] and L2["A1"]["applied_at"]                                    # auteur et date conservés


def test_a_replayed_document_or_apply_never_doubles_the_stock(tokens, world):
    t, w = tokens["admin"], world
    r = ref()
    doc = csv(r, f"A1;{w['sku']};{w['wcode']};5;unité;;PASSED;Fournisseur d'essai")
    first = upload(t, "csv", doc, review_only=True)
    assert first.status_code == 201
    bid = first.json()["id"]
    before = stock_of(t, w["pid"], w["wid"])
    for _ in range(3):
        assert httpx.post(f"{RC}/{bid}/apply", headers=H(t), timeout=120).status_code == 200
    again = upload(t, "csv", doc, review_only=True)
    assert again.status_code == 200 and again.json()["id"] == bid and again.json()["replayed"] is True
    httpx.post(f"{RC}/{bid}/apply", headers=H(t), timeout=120)
    assert stock_of(t, w["pid"], w["wid"]) == before + 5
    assert len(movements_with(t, w["pid"], w["wid"], f"RCPT:{r}:A1")) == 1
    different = upload(t, "csv", csv(r, f"A1;{w['sku']};{w['wcode']};50;unité;;PASSED;Fournisseur d'essai"), review_only=True)
    assert different.status_code == 409 and different.json()["code"] == "RECEIPT_REF_REUSED"


def test_xlsx_in_base64_json_and_a_serial_duplicate_are_handled(tokens, world):
    t, w = tokens["admin"], world
    from openpyxl import Workbook
    r = ref()
    wb = Workbook()
    ws = wb.active
    ws.append(["receipt_ref", "line_ref", "sku", "warehouse", "quantity", "unit", "qc_state", "origin"])
    ws.append([r, "X1", w["sku"], w["wcode"], 3.0, "unité", "PASSED", "Fournisseur d'essai"])
    buf = io.BytesIO()
    wb.save(buf)
    up = upload(t, "xlsx", base64.b64encode(buf.getvalue()).decode(), review_only=True, encoding="base64")
    assert up.status_code == 201 and up.json()["lines"][0]["normalized"]["quantity"] == 3
    r2 = ref()
    serial = f"SN-DUP-{uuid.uuid4().hex[:8]}"
    js = json.dumps({"receipt_ref": r2, "lines": [{"line_ref": "J1", "sku": w["sku"], "warehouse": w["wcode"], "quantity": 1, "unit": "unité", "serial_number": serial, "origin": "Fournisseur d'essai"},
                                                {"line_ref": "J2", "sku": w["sku"], "warehouse": w["wcode"], "quantity": 1, "unit": "unité", "serial_number": serial, "origin": "Fournisseur d'essai"}]})
    v = upload(t, "json", js, review_only=True).json()
    L = {l["line_ref"]: l for l in v["lines"]}
    assert L["J1"]["status"] == "valid" and L["J2"]["status"] == "duplicate"
    assert upload(t, "xlsx", "not base64!!", review_only=True, encoding="base64").status_code == 422
    assert upload(t, "csv", "x", review_only=True, encoding="text").status_code == 422                         # document sans référence de réception


def test_rights_logistics_may_write_analyst_may_read_customer_and_sales_are_refused(tokens, world):
    w = world
    r = ref()
    doc = csv(r, f"A1;{w['sku']};{w['wcode']};2;unité;;PASSED;Fournisseur d'essai")
    assert upload(tokens["customer"], "csv", doc).status_code == 403
    assert upload(tokens["sales"], "csv", doc).status_code == 403
    assert upload(tokens["analyst"], "csv", doc).status_code == 403
    up = upload(tokens["logistics"], "csv", doc)
    assert up.status_code == 201
    bid = up.json()["id"]
    assert httpx.get(f"{RC}/{bid}", headers=H(tokens["analyst"]), timeout=30).status_code == 200
    assert httpx.get(f"{RC}/{bid}", headers=H(tokens["sales"]), timeout=30).status_code == 403
    assert httpx.post(f"{RC}/{bid}/apply", headers=H(tokens["analyst"]), timeout=30).status_code == 403
    assert httpx.get(RC, headers=H(tokens["customer"]), timeout=30).status_code == 403


def test_automatic_application_needs_an_explicit_admin_policy_and_respects_its_limits(tokens, world):
    t, w = tokens["admin"], world
    r0 = ref()
    off = upload(t, "csv", csv(r0, f"A1;{w['sku']};{w['wcode']};2;unité;;PASSED;Fournisseur d'essai"), review_only=False).json()
    assert off["auto"]["applied_automatically"] is False and off["balance"]["applied"] == 0           # politique par défaut : rien d'automatique
    assert httpx.put(f"{RC}/policy", json={"auto_apply_enabled": True, "allowed_roles": ["admin"], "allowed_warehouses": [], "allowed_formats": ["csv"], "max_lines": 10, "max_quantity_per_line": 10,
                                           "max_total_quantity": 20}, headers=H(t), timeout=30).status_code == 422                       # activer sans entrepôt autorisé : refusé
    assert httpx.put(f"{RC}/policy", json={"auto_apply_enabled": True, "allowed_roles": ["admin"], "allowed_warehouses": [w["wid"]], "allowed_formats": ["csv"], "max_lines": 10,
                                           "max_quantity_per_line": 10, "max_total_quantity": 20}, headers=H(tokens["logistics"]), timeout=30).status_code == 403   # seul un administrateur décide
    ok = httpx.put(f"{RC}/policy", json={"auto_apply_enabled": True, "allowed_roles": ["admin"], "allowed_warehouses": [w["wid"]], "allowed_formats": ["csv"], "max_lines": 10,
                                         "max_quantity_per_line": 10, "max_total_quantity": 20}, headers=H(t), timeout=30)
    assert ok.status_code == 200 and ok.json()["updated_by"]
    before = stock_of(t, w["pid"], w["wid"])
    r1 = ref()
    auto = upload(t, "csv", csv(r1, f"A1;{w['sku']};{w['wcode']};4;unité;;PASSED;Fournisseur d'essai", f"A2;{w['sku']};{w['wcode']};15;unité;;PASSED;Fournisseur d'essai"), review_only=False).json()
    L = {l["line_ref"]: l for l in auto["lines"]}
    assert auto["mode"] == "auto" and L["A1"]["status"] == "applied" and L["A2"]["status"] == "pending" and "limite par ligne" in L["A2"]["reason"]
    assert stock_of(t, w["pid"], w["wid"]) == before + 4 and auto["policy_snapshot"]["decision"] == "auto"
    r2 = ref()
    over = upload(t, "csv", csv(r2, *[f"A{i};{w['sku']};{w['wcode']};2;unité;;PASSED;Fournisseur d'essai" for i in range(11)]), review_only=False).json()    # 11 lignes > 10
    assert over["auto"]["applied_automatically"] is False and over["balance"]["applied"] == 0
    forced = upload(t, "csv", csv(ref(), f"A1;{w['sku']};{w['wcode']};1;unité;;PASSED;Fournisseur d'essai"), review_only=True).json()
    assert "auto" not in forced and forced["balance"]["applied"] == 0


def test_a_list_pasted_in_the_conversation_is_read_by_the_code_and_writes_nothing(tokens, world):
    t, w = tokens["admin"], world
    r = ref()
    before = stock_of(t, w["pid"], w["wid"])
    msg = f"Voici la réception du jour :\n```csv\n{csv(r, f'A1;{w['sku']};{w['wcode']};3;unité;;PASSED;Fournisseur d essai', f'A2;{w['sku']};{w['wcode']};2;kg;;PASSED;Fournisseur d essai')}```"
    acc = httpx.post(f"{ASSISTANT}/v1/assistant/chat", json={"message": msg}, headers=H(t, **{"Idempotency-Key": uuid.uuid4().hex}), timeout=30).json()
    task = None
    for _ in range(60):
        task = httpx.get(f"{ASSISTANT}/v1/assistant/tasks/{acc['task_id']}", headers=H(t), timeout=30).json()
        if task["state"] in ("done", "awaiting_approval", "failed"):
            break
        time.sleep(1)
    res = task["result"]
    assert task["state"] == "awaiting_approval" and res["mode"] == "deterministic" and res["provider"] is None, res
    assert r in res["text"] and "non convertible" in res["text"] and any(a["route_id"] == "receipts" for a in task["actions"])
    assert stock_of(t, w["pid"], w["wid"]) == before                                            # aucune écriture depuis la conversation
    batch = next(b for b in httpx.get(RC, headers=H(t), timeout=30).json()["items"] if b["receipt_ref"] == r)
    assert batch["applied"] == 0 and batch["lines"] == 2


def _docker(*args):
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=120)


def test_a_stock_service_outage_during_the_write_causes_no_double_effect(tokens, world):
    """Panne RÉELLE : le service Stock est arrêté pendant l'application, puis relancé ; le rejeu ne produit qu'UN mouvement."""
    if _docker("ps", "--filter", "name=reloop-market-stock-service-1", "--format", "{{.Names}}").stdout.strip() == "":
        pytest.skip("conteneur du service Stock introuvable")
    t, w = tokens["admin"], world
    r = ref()
    before = stock_of(t, w["pid"], w["wid"])
    bid = upload(t, "csv", csv(r, f"A1;{w['sku']};{w['wcode']};7;unité;;PASSED;Fournisseur d'essai"), review_only=True).json()["id"]
    try:
        assert _docker("stop", "reloop-market-stock-service-1").returncode == 0
        down = httpx.post(f"{RC}/{bid}/apply", headers=H(t), timeout=120)
        assert down.status_code == 200
        l = down.json()["lines"][0]
        assert l["status"] == "failed" and down.json()["execution"]["stopped"] is not None                 # arrêt net, rien d'inventé
    finally:
        _docker("start", "reloop-market-stock-service-1")
    for _ in range(60):
        if httpx.get(f"{GATEWAY}/v1/health/inventory", headers=H(t), timeout=10).status_code == 200:
            break
        time.sleep(2)
    assert stock_of(t, w["pid"], w["wid"]) == before                                            # rien n'a été écrit pendant la panne
    up = httpx.post(f"{RC}/{bid}/apply", json={"line_refs": ["A1"]}, headers=H(t), timeout=120).json()
    assert up["lines"][0]["status"] == "applied"
    httpx.post(f"{RC}/{bid}/apply", json={"line_refs": ["A1"]}, headers=H(t), timeout=120)               # rejeu supplémentaire
    assert stock_of(t, w["pid"], w["wid"]) == before + 7
    assert len(movements_with(t, w["pid"], w["wid"], f"RCPT:{r}:A1")) == 1


def test_verification_helpers_recognise_a_real_write_in_the_real_stock_journal(tokens, world):
    """La vérification « après issue inconnue » lit le VRAI journal de mouvements et la VRAIE liste d'exemplaires (formes de réponse réelles), pas une simulation."""
    import asyncio
    import sys
    from pathlib import Path
    # Plusieurs services ont un paquet « app » : après les tests d'un autre service dans le même processus, il faut mettre le sien de côté.
    ours = lambda: [k for k in sys.modules if k == "app" or k.startswith("app.")]
    others = {k: sys.modules.pop(k) for k in ours()}
    root = str(Path(__file__).resolve().parents[3] / "Backend" / "innovations" / "assistant-service")
    sys.path.insert(0, root)
    try:
        from app.clients.gateway import Gateway
        from app.services import receipts as R
    finally:
        sys.path.remove(root)
        for k in ours():
            del sys.modules[k]
        sys.modules.update(others)

    t, w = tokens["admin"], world
    r = ref()
    mk = R.marker(r, "V1")
    httpx.post(f"{GATEWAY}/v1/inventory", json={"product_id": w["pid"], "warehouse_id": w["wid"], "quantity": 1, "reference": mk}, headers=H(t, **{"Idempotency-Key": R.idempotency_key(r, "V1")}), timeout=30).raise_for_status()
    serial = f"SN-VER-{uuid.uuid4().hex[:8]}"
    httpx.post(f"{GATEWAY}/v1/inventory/units", json={"product_id": w["pid"], "warehouse_id": w["wid"], "serial_number": serial, "origin": f"{R.marker(r, 'V2')} | essai"}, headers=H(t), timeout=30).raise_for_status()
    gw = Gateway(GATEWAY, 30.0)
    norm = {"product_id": w["pid"], "warehouse_id": w["wid"], "serial_number": serial}

    async def go():
        return (await R.verify_movement(gw, t, norm, mk), await R.verify_movement(gw, t, norm, R.marker(r, "ABSENT")),
                await R.verify_unit(gw, t, norm, R.marker(r, "V2")), await R.verify_unit(gw, t, norm, R.marker(r, "AUTRE")))
    mv_found, mv_absent, un_found, un_other = asyncio.run(go())
    assert mv_found[0] == R.Verification.FOUND and mv_found[1]["reference"] == mk
    assert mv_absent[0] == R.Verification.ABSENT
    assert un_found[0] == R.Verification.FOUND and un_other[0] == "other"                        # même série, autre origine : jamais prise pour NOTRE écriture
