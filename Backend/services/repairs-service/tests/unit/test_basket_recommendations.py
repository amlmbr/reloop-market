"""Tests UNITAIRES « souvent acheté avec » : le modèle entraîné versionné, puis l'éligibilité, le stock et la remise (voisins simulés)."""
import json

from app.exceptions import Upstream
from app.services.basket_model import MODEL_PATH, BasketModel, load_model
from app.services.recommendation_service import RecommendationService


def product(pid, price, models=("M1",)):
    return {"productId": pid, "sku": f"SKU-{pid}", "name": f"P{pid}", "category": "PUMP", "priceCents": price, "status": "ACTIVE", "lifecycle": "PUBLISHED",
            "compatibility": [{"equipmentModel": m} for m in models]}


def tiny_model():
    """Trois vecteurs écrits à la main : le produit 2 est proche du 1, le 3 s'en éloigne."""
    return BasketModel({"version": "test", "data_source": "test", "product_ids": [1, 2, 3, 4], "settings": {"popularity_weight": 0.0},
                        "inside": [[1, 0], [0, 1], [-1, 0], [0, 0]], "outside": [[0, 1], [2, 0], [-1, 0], [1, 0]], "log_popularity": [0, 0, 0, 0]})


class Neighbours:
    def __init__(self, stock=None, offers=(), offers_down=False):
        self.catalogue = [product(1, 10000), product(2, 1000), product(3, 2000), product(4, 20000), product(5, 500, models=("AUTRE",))]
        self.stock, self.published, self.down = stock or {}, list(offers), offers_down

    def products(self):
        return self.catalogue

    def availability(self, ids):
        return {i: self.stock.get(i, 5) for i in ids}

    def offers(self, ids):
        if self.down:
            raise Upstream("commandes injoignables")
        return [o for o in self.published if o["trigger_product_id"] in ids]


def offer(trigger, offered, percent=10):
    return {"trigger_product_id": trigger, "offered_product_id": offered, "discount_percent": percent}


def basket(neighbours, ids=(1,), limit=4):
    return RecommendationService(repo=None, neighbours=neighbours, model=tiny_model()).basket(list(ids), limit)


def test_only_compatible_in_stock_products_ranked_by_the_model():
    out = basket(Neighbours(stock={3: 0}))
    assert [i["product_id"] for i in out["items"]] == [2, 4]       # 3 en rupture, 5 d'une autre machine, 1 déjà au panier
    assert out["items"][0]["score"] > out["items"][1]["score"]
    assert out["items"][0]["shared_equipment_models"] == ["M1"]
    assert out["model_version"] == "test" and "probabilité" in out["score_note"]


def test_discount_is_announced_only_when_orders_service_would_apply_it():
    out = basket(Neighbours(offers=[offer(1, 2), offer(1, 4, 30)]))
    by_id = {i["product_id"]: i for i in out["items"]}
    assert by_id[2]["discount_percent"] == 10 and by_id[2]["with_product_id"] == 1 and by_id[2]["discounted_price_cents"] == 900
    assert by_id[4]["discount_percent"] is None                   # plus cher que le produit acheté : jamais remisé


def test_offers_unavailable_means_no_discount_not_an_invented_one():
    out = basket(Neighbours(offers=[offer(1, 2)], offers_down=True))
    assert out["offers_available"] is False and out["items"] and all(i["discount_percent"] is None for i in out["items"])


def test_unknown_basket_gives_nothing_rather_than_a_guess():
    assert basket(Neighbours(), ids=[999])["items"] == []


def test_a_product_added_after_training_is_estimated_from_similar_parts():
    neighbours = Neighbours()
    neighbours.catalogue.append(product(9, 1500))                       # nouveau produit, même équipement que les autres
    as_basket = basket(neighbours, ids=[9])
    assert as_basket["items"], "acheter un produit nouveau doit donner des propositions"
    suggested = {i["product_id"]: i for i in basket(neighbours, ids=[1], limit=10)["items"]}
    assert suggested[9]["estimated"] is True and suggested[2]["estimated"] is False


def test_a_new_product_for_an_unknown_equipment_gets_nothing():
    neighbours = Neighbours()
    neighbours.catalogue.append(product(9, 1500, models=("MACHINE INÉDITE",)))
    assert basket(neighbours, ids=[9])["items"] == []
    assert 9 not in [i["product_id"] for i in basket(neighbours, ids=[1], limit=10)["items"]]


def test_versioned_model_states_its_data_and_beats_chance_on_unseen_baskets():
    artifact = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    assert "SIMULÉS" in artifact["data_source"]
    test = artifact["test"]
    assert test["modele"]["hit_rate_at_5"] > test["popularite"]["hit_rate_at_5"] > test["hasard"]["hit_rate_at_5"]
    assert artifact["loss_per_epoch"][-1] < artifact["loss_per_epoch"][0]
    model = load_model()
    first = artifact["product_ids"][0]
    scores = model.scores([first], artifact["product_ids"])
    assert first not in scores and len(scores) == len(artifact["product_ids"]) - 1
