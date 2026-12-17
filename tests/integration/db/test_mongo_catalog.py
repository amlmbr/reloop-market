"""MongoDB catalogue : validateur, index, compteur atomique, droits (vrai MongoDB avec authentification)."""
import copy
import threading
from datetime import datetime, timezone

import pytest
from bson import Int64
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError, OperationFailure, WriteError

from common import HOST, mongo_port
from run_guard import run_id  # noqa: E402  (marque d'exécution : voir tests/run_guard.py)


def now():
    return datetime.now(timezone.utc)


def valid_doc(pid: int, sku: str, **over) -> dict:
    d = {"product_id": pid, "sku": sku, "name": "Pompe de test", "category": "pump", "description": "Test", "tags": ["test"],
         "price_cents": 1000, "currency": "EUR", "status": "active", "lifecycle": "draft",
         "attributes": {"voltage": 230, "flow_rate": 150, "pressure": 15, "dimensions": {"length_mm": 100}},
         "images": [], "documents": [], "created_at": now(), "updated_at": now(), "version": 1, "is_synthetic": True}
    d.update(over)
    return d


@pytest.fixture()
def cleanup(mongo_owner):
    created = []
    yield created
    for pid in created:
        mongo_owner.catalog.delete_many({"product_id": pid})


TEST_PID = 990301


def test_authentication_is_required():
    c = MongoClient(host=HOST, port=mongo_port(), serverSelectionTimeoutMS=3000)
    with pytest.raises(OperationFailure):
        list(c["reloop_catalog"].catalog.find().limit(1))


def test_seed_loaded_and_counter_not_behind(mongo_owner):
    n = mongo_owner.catalog.count_documents({})
    assert n >= 30
    top = mongo_owner.catalog.find_one(sort=[("product_id", -1)])["product_id"]
    assert mongo_owner.counters.find_one({"_id": "product_id"})["seq"] >= top


def test_seed_documents_cover_lifecycle_cases(mongo_owner):
    assert mongo_owner.catalog.count_documents({"lifecycle": "draft", "published_at": None}) == 2
    assert mongo_owner.catalog.count_documents({"status": "inactive", "lifecycle": "published"}) == 1
    cats = set(mongo_owner.catalog.distinct("category"))
    assert cats == {"pump", "electronic_board", "motor", "sensor", "accessory"}


def test_expected_indexes_exist(mongo_owner):
    idx = {i["name"]: i for i in mongo_owner.catalog.list_indexes()}
    assert idx["product_id_unique"]["unique"] and idx["sku_unique"]["unique"]
    assert "text_name_description" in idx and "category_status_lifecycle_name" in idx


def test_valid_document_is_accepted_then_removed(mongo_svc, cleanup):
    cleanup.append(TEST_PID)
    mongo_svc.catalog.insert_one(valid_doc(TEST_PID, f"RL-TST-{run_id()}-DB0001"))
    assert mongo_svc.catalog.count_documents({"product_id": TEST_PID}) == 1


@pytest.mark.parametrize("label,mutate", [
    ("prix négatif", lambda d: d.update(price_cents=-1)),
    ("prix décimal", lambda d: d.update(price_cents=10.5)),
    ("code de catégorie mal formé", lambda d: d.update(category="Grille-Pain !")),
    ("statut inconnu", lambda d: d.update(status="archived")),
    ("cycle de vie inconnu", lambda d: d.update(lifecycle="deleted")),
    ("sku invalide", lambda d: d.update(sku="mauvais sku!")),
    ("product_id nul", lambda d: d.update(product_id=0)),
    ("champ obligatoire manquant", lambda d: d.pop("name")),
    ("champ inconnu", lambda d: d.update(stock=12)),                 # aucun stock faisant autorité dans MongoDB
    ("devise inconnue", lambda d: d.update(currency="XXX")),
    ("pompe sans voltage", lambda d: d["attributes"].pop("voltage")),
    ("carte sans connecteurs", lambda d: d.update(category="electronic_board", attributes={"manufacturer_reference": "x", "revision": "A"})),
    ("capteur sans plage", lambda d: d.update(category="sensor", attributes={"measurement_type": "t", "power_supply": "5 V"})),
    ("tags dupliqués", lambda d: d.update(tags=["a", "a"])),
    ("version 0", lambda d: d.update(version=0)),
    ("date en chaîne", lambda d: d.update(created_at="2026-01-01")),
])
def test_validator_rejects_invalid_documents(mongo_svc, cleanup, label, mutate):
    cleanup.append(TEST_PID + 1)
    d = copy.deepcopy(valid_doc(TEST_PID + 1, f"RL-TST-{run_id()}-DB0002"))
    mutate(d)
    with pytest.raises(WriteError) as e:
        mongo_svc.catalog.insert_one(d)
    assert e.value.code == 121, label  # DocumentValidationFailure


def test_a_well_formed_new_category_is_left_to_the_referential(mongo_svc, cleanup):
    """ADR-040 : les catégories sont des données ; la base contrôle le FORMAT du code, le service vérifie son existence dans le référentiel (test d'API dans services/)."""
    cleanup.append(TEST_PID + 5)
    mongo_svc.catalog.insert_one(valid_doc(TEST_PID + 5, f"RL-TST-{run_id()}-DB0005", category="hydraulic_cylinder", attributes={"stroke_mm": 250}))
    assert mongo_svc.catalog.count_documents({"product_id": TEST_PID + 5}) == 1


def test_validator_also_blocks_invalid_updates(mongo_svc, cleanup):
    cleanup.append(TEST_PID + 2)
    mongo_svc.catalog.insert_one(valid_doc(TEST_PID + 2, f"RL-TST-{run_id()}-DB0003"))
    with pytest.raises(WriteError):
        mongo_svc.catalog.update_one({"product_id": TEST_PID + 2}, {"$set": {"price_cents": -5}})


def test_duplicate_product_id_and_sku_are_refused(mongo_svc, cleanup):
    cleanup += [TEST_PID + 3, TEST_PID + 4]
    mongo_svc.catalog.insert_one(valid_doc(TEST_PID + 3, f"RL-TST-{run_id()}-DB0004"))
    with pytest.raises(DuplicateKeyError):
        mongo_svc.catalog.insert_one(valid_doc(TEST_PID + 3, f"RL-TST-{run_id()}-DB0005"))      # product_id dupliqué
    with pytest.raises(DuplicateKeyError):
        mongo_svc.catalog.insert_one(valid_doc(TEST_PID + 4, f"RL-TST-{run_id()}-DB0004"))      # sku dupliqué


def test_text_search_uses_text_index(mongo_owner):
    hits = list(mongo_owner.catalog.find({"$text": {"$search": "pompe"}}, {"name": 1}))
    assert hits and all("ompe" in h["name"] for h in hits)


def test_counter_is_atomic_under_concurrency(mongo_svc, mongo_owner):
    """20 threads incrémentent le même compteur : aucun identifiant en double (compteur de test dédié)."""
    cid = "test_counter_concurrency"
    mongo_owner.counters.delete_one({"_id": cid})
    mongo_owner.counters.insert_one({"_id": cid, "seq": Int64(0)})
    got, lock = [], threading.Lock()

    def worker():
        for _ in range(10):
            doc = mongo_svc.counters.find_one_and_update({"_id": cid}, {"$inc": {"seq": Int64(1)}}, return_document=True)
            with lock:
                got.append(doc["seq"])

    ts = [threading.Thread(target=worker) for _ in range(20)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    mongo_owner.counters.delete_one({"_id": cid})
    assert len(got) == 200 and len(set(got)) == 200 and min(got) == 1 and max(got) == 200


def test_counter_never_goes_below_max_product_id_when_reseeded(mongo_owner):
    """$max (utilisé par le seed) est monotone : rejouer le seed ne fait jamais reculer le compteur."""
    before = mongo_owner.counters.find_one({"_id": "product_id"})["seq"]
    mongo_owner.counters.update_one({"_id": "product_id"}, {"$max": {"seq": Int64(1)}})
    assert mongo_owner.counters.find_one({"_id": "product_id"})["seq"] == before


# ---------------------------------------------------------------------------------------------
# Droits de l'utilisateur applicatif
# ---------------------------------------------------------------------------------------------
def test_app_user_cannot_create_indexes_drop_or_create_collections(mongo_svc):
    with pytest.raises(OperationFailure):
        mongo_svc.catalog.create_index("tags_x")
    with pytest.raises(OperationFailure):
        mongo_svc.drop_collection("counters")
    with pytest.raises(OperationFailure):
        mongo_svc.create_collection("evil")
    with pytest.raises(OperationFailure):
        mongo_svc.command({"collMod": "catalog", "validator": {}})


def test_app_user_cannot_touch_other_databases(mongo_svc):
    other = mongo_svc.client["admin"]
    with pytest.raises(OperationFailure):
        list(other["system.users"].find().limit(1))
    with pytest.raises(OperationFailure):
        mongo_svc.client["other_db"]["x"].insert_one({"a": 1})
