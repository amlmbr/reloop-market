"""`compatibleProducts` : une seule lecture du dépôt pour tout un lot, jamais soi-même, jamais une compatibilité non validée."""
import asyncio

from app.services.catalog_service import CatalogService


def doc(product_id, *models):
    return {"product_id": product_id, "compatibility": [{"equipment_model": m, "validated": v} for m, v in models]}


class Repo:
    def __init__(self, docs):
        self.docs, self.calls = docs, []

    async def find_sharing_models(self, models):
        self.calls.append(models)
        return self.docs


def test_one_read_serves_the_whole_batch():
    repo = Repo([doc(1, ("M1", True)), doc(2, ("M1", True), ("M2", True)), doc(3, ("M2", True)), doc(4, ("M1", False))])
    got = asyncio.run(CatalogService(repo, None).compatible_with([(1, ("M1",)), (3, ("M2",)), (9, ())]))
    assert repo.calls == [["M1", "M2"]]
    assert [[d["product_id"] for d in row] for row in got] == [[2], [2], []]


def test_no_validated_model_means_no_read_at_all():
    repo = Repo([])
    assert asyncio.run(CatalogService(repo, None).compatible_with([(1, ()), (2, ())])) == [[], []] and repo.calls == []
