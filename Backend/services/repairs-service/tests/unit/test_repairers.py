"""Réparateurs partenaires : rapprochement d'un dossier avec un réparateur du bon domaine (fonction pure), vues client/personnel, transitions permises et validation des entrées.
Le comportement contre PostgreSQL et Keycloak réels est testé dans tests/integration/services/test_repairers.py."""
import uuid

import pytest
from pydantic import ValidationError

from app.schemas.repair import ASSIGNMENT_TRANSITIONS, RepairCreate, RepairerInput
from app.services.repairer_service import assignment_of, public_view, rank, staff_view
from app.security.viewer import Viewer

NOW = "2026-12-18T10:00:00+00:00"


def repairer(name="Atelier Aéro Toulouse", sectors=("AERONAUTICS",), categories=("MOTOR", "PUMP"), availability="AVAILABLE", open_jobs=0, max_open_jobs=5, active=True, **extra):
    base = {"id": uuid.uuid4(), "name": name, "contact_name": "A. Martin", "email": "contact@example.test", "phone": "+33 5 00 00 00 00", "city": "Toulouse", "country": "FR",
            "sectors": list(sectors), "categories": list(categories), "specialties": "Moteurs", "certifications": "EASA Part-145", "availability": availability, "max_open_jobs": max_open_jobs,
            "open_jobs": open_jobs, "active": active, "synthetic": True, "version": 0, "updated_at": None}
    return {**base, **extra}


REQUEST = {"sector": "AERONAUTICS", "category": "MOTOR"}


def test_a_repairer_of_the_right_sector_and_category_is_eligible_and_explained():
    ok, score, reasons, why_not = rank(REQUEST, repairer())
    assert ok and why_not == [] and score >= 90
    assert any("AERONAUTICS" in r for r in reasons) and any("MOTOR" in r for r in reasons) and "disponible" in reasons


@pytest.mark.parametrize("change, expected", [
    ({"sectors": ["AUTOMOTIVE"]}, "secteur AERONAUTICS"),
    ({"categories": ["SENSOR"]}, "catégorie MOTOR"),
    ({"availability": "UNAVAILABLE"}, "indisponible"),
    ({"active": False}, "désactivée"),
    ({"open_jobs": 5, "max_open_jobs": 5}, "charge maximale"),
])
def test_an_unsuitable_repairer_is_excluded_with_its_reason(change, expected):
    ok, _, _, why_not = rank(REQUEST, repairer(**change))
    assert not ok and any(expected in w for w in why_not)


def test_the_ranking_prefers_the_exact_domain_then_availability_then_free_capacity():
    exact = rank(REQUEST, repairer("A"))[1]
    limited = rank(REQUEST, repairer("B", availability="LIMITED"))[1]
    busy = rank(REQUEST, repairer("C", open_jobs=4))[1]
    other_category = rank({"sector": "AERONAUTICS", "category": "PUMP"}, repairer("D", categories=()))[1]
    assert exact > limited and exact > busy and exact > other_category


def test_a_request_without_sector_does_not_exclude_anyone_for_it():
    ok, _, _, why_not = rank({"sector": None, "category": None}, repairer(sectors=("RAIL",)))
    assert ok and why_not == []


def test_a_customer_never_sees_contact_details_in_the_directory():
    view = public_view(repairer())
    assert not {"email", "phone", "contact_name", "open_jobs", "max_open_jobs"} & set(view)
    assert {"email", "phone", "contact_name", "open_jobs"} <= set(staff_view(repairer()))


class FakeRepo:
    def __init__(self, status):
        self.row = {"id": uuid.uuid4(), "repairer_id": uuid.uuid4(), "status": status, "note": "n", "created_by": "sales.demo", "repairer_notified": True, "created_at": None, "updated_at": None,
                    "repairer_name": "Atelier", "repairer_city": "Lyon", "repairer_country": "FR", "repairer_sectors": ["RAIL"], "contact_name": "C", "phone": "+33", "email": "a@b.test"}

    def latest_assignment(self, c, request_id):
        return self.row


CUSTOMER = Viewer("sub-c", "customer.a", frozenset({"customer"}))
STAFF = Viewer("sub-s", "sales.demo", frozenset({"sales"}))


def test_the_customer_sees_the_progress_and_the_contact_only_once_the_job_is_accepted():
    before = assignment_of(FakeRepo("CONTACTED"), None, uuid.uuid4(), CUSTOMER)
    after = assignment_of(FakeRepo("ACCEPTED"), None, uuid.uuid4(), CUSTOMER)
    assert before["status"] == "CONTACTED" and "phone" not in before["repairer"] and "note" not in before
    assert after["repairer"]["phone"] == "+33" and "email" not in after["repairer"] and "created_by" not in after


def test_the_staff_sees_everything_including_the_internal_note():
    out = assignment_of(FakeRepo("CONTACTED"), None, uuid.uuid4(), STAFF)
    assert out["note"] == "n" and out["repairer"]["email"] == "a@b.test" and out["repairer_notified"] is True


def test_the_allowed_transitions_never_skip_a_step_or_reopen_a_closed_job():
    assert ASSIGNMENT_TRANSITIONS["CONTACTED"] == ("ACCEPTED", "DECLINED", "CANCELLED")
    assert "COMPLETED" not in ASSIGNMENT_TRANSITIONS["CONTACTED"] and "COMPLETED" not in ASSIGNMENT_TRANSITIONS["ACCEPTED"]
    assert "COMPLETED" not in ASSIGNMENT_TRANSITIONS and "DECLINED" not in ASSIGNMENT_TRANSITIONS


def test_the_directory_input_is_validated():
    ok = RepairerInput(name="Rail Atelier", sectors=["RAIL"], categories=["MOTOR"])
    assert ok.availability == "AVAILABLE" and ok.max_open_jobs == 5
    for bad in ({"name": "x", "sectors": ["RAIL"]}, {"name": "Atelier", "sectors": []}, {"name": "Atelier", "sectors": ["rail"]}, {"name": "Atelier", "sectors": ["RAIL", "RAIL"]},
                {"name": "Atelier", "sectors": ["RAIL"], "email": "pas-un-email"}, {"name": "Atelier", "sectors": ["RAIL"], "categories": ["MOTOR", "MOTOR"]},
                {"name": "Atelier", "sectors": ["RAIL"], "availability": "OFFLINE"}, {"name": "Atelier", "sectors": ["RAIL"], "max_open_jobs": 0}):
        with pytest.raises(ValidationError):
            RepairerInput(**bad)


def test_a_repair_request_can_carry_its_sector():
    assert RepairCreate(equipment_model="Locomotive X", symptom="bruit", sector="RAIL").sector == "RAIL"
    with pytest.raises(ValidationError):
        RepairCreate(equipment_model="Locomotive X", symptom="bruit", sector="rail")


def test_equipment_models_carry_the_sectors_of_their_compatible_products():
    """La boutique filtre les équipements par secteur (automobile, aéronautique, industrie…) : chaque modèle porte les secteurs des références compatibles."""
    from app.services.repair_service import RepairService

    class Neighbours:
        def products(self):
            return [{"sector": "AUTOMOTIVE", "compatibility": [{"equipmentModel": "Berline H-Drive 4", "validated": True}]},
                    {"sector": "AERONAUTICS", "compatibility": [{"equipmentModel": "Monomoteur  Trainer T1", "validated": False}, {"equipmentModel": "Berline H-Drive 4", "validated": True}]},
                    {"sector": None, "compatibility": [{"equipmentModel": "Machine inconnue", "validated": False}]}]
    models = {m["model"]: m for m in RepairService(None, Neighbours(), None).equipment_models()}
    assert models["Berline H-Drive 4"]["sectors"] == ["AUTOMOTIVE", "AERONAUTICS"] and models["Berline H-Drive 4"]["products"] == 2
    assert models["Monomoteur Trainer T1"]["sectors"] == ["AERONAUTICS"] and models["Machine inconnue"]["sectors"] == []
