"""Préparation B2B (migration orders V5) : contraintes d'appartenance à une entreprise et droits du rôle d'exécution. Chaque essai est annulé (aucune donnée laissée)."""
import uuid

import pytest
from psycopg import errors


def make_company(cur, subject=None):
    email = f"tst-b2b-{uuid.uuid4().hex[:10]}@example.invalid"
    cur.execute("INSERT INTO orders.customers (company_name, email, auth_issuer, auth_subject) VALUES (%s, %s, %s, %s) RETURNING id, customer_type",
                ("Entreprise d'essai TST", email, "http://issuer.invalid" if subject else None, subject))
    return cur.fetchone()


def member(cur, company, subject, role="BUYER"):
    cur.execute("INSERT INTO orders.company_members (customer_id, auth_issuer, auth_subject, role) VALUES (%s, %s, %s, %s)", (company, "http://issuer.invalid", subject, role))


@pytest.fixture()
def cursor(su):
    with su.transaction(force_rollback=True):
        with su.cursor() as cur:
            yield cur


def test_existing_and_new_customers_are_professionals_by_default(cursor):
    assert make_company(cursor)[1] == "PROFESSIONAL"


def test_a_company_has_several_users_and_a_user_belongs_to_one_company_only(cursor):
    first, second = make_company(cursor)[0], make_company(cursor)[0]
    member(cursor, first, "tst-user-1", "OWNER")
    member(cursor, first, "tst-user-2", "VIEWER")
    with pytest.raises(errors.UniqueViolation):
        member(cursor, second, "tst-user-1")


def test_the_holder_of_a_company_account_cannot_join_another_company(cursor):
    make_company(cursor, subject="tst-holder")
    other = make_company(cursor)[0]
    with pytest.raises(errors.CheckViolation):
        member(cursor, other, "tst-holder")


def test_an_unknown_role_is_refused(cursor):
    company = make_company(cursor)[0]
    with pytest.raises(errors.CheckViolation):
        member(cursor, company, "tst-user-3", "ADMIN")


def test_the_runtime_role_can_only_read_memberships(orders_svc):
    with orders_svc.cursor() as cur:
        cur.execute("SELECT count(*) FROM orders.company_members")
    with pytest.raises(errors.InsufficientPrivilege):
        with orders_svc.cursor() as cur:
            cur.execute("INSERT INTO orders.company_members (customer_id, auth_issuer, auth_subject, role) VALUES (1, 'x', 'y', 'BUYER')")
