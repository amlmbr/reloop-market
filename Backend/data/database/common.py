"""Connexions locales aux bases ReLoop (hôte = 127.0.0.1, ports et secrets lus dans .env).

Chaque connexion utilise le rôle voulu : *_owner pour migrer/seeder, *_svc pour simuler un service,
jamais le superutilisateur sauf `pg_superuser()` (réservé aux vérifications d'isolation et à la sauvegarde).
"""
from __future__ import annotations

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from pymongo import MongoClient

ROOT = Path(__file__).resolve().parents[3]      # racine du dépôt (Backend/data/database/common.py)
load_dotenv(ROOT / ".env")

HOST = "127.0.0.1"


def env(name: str) -> str:
    v = os.environ.get(name)
    if not v:
        raise RuntimeError(f"variable {name} absente : lancez `python scripts/setup.py`")
    return v


def pg_port() -> int:
    return int(os.environ.get("POSTGRES_PORT", "55432"))


def mongo_port() -> int:
    return int(os.environ.get("MONGO_PORT", "57017"))


_PG_PASSWORDS = {
    "orders_owner": "PG_ORDERS_OWNER_PASSWORD", "orders_svc": "PG_ORDERS_SVC_PASSWORD",
    "inventory_owner": "PG_INVENTORY_OWNER_PASSWORD", "inventory_svc": "PG_INVENTORY_SVC_PASSWORD",
    "payments_owner": "PG_PAYMENTS_OWNER_PASSWORD", "payments_svc": "PG_PAYMENTS_SVC_PASSWORD",
    "keycloak": "PG_KEYCLOAK_PASSWORD",
    "analytics_owner": "PG_ANALYTICS_OWNER_PASSWORD", "analytics_writer": "PG_ANALYTICS_WRITER_PASSWORD",
    "insights_svc": "PG_INSIGHTS_SVC_PASSWORD",
    "repairs_owner": "PG_REPAIRS_OWNER_PASSWORD", "repairs_svc": "PG_REPAIRS_SVC_PASSWORD",
}


def pg_connect(role: str, dbname: str | None = None, **kw) -> psycopg.Connection:
    """Connexion avec un rôle applicatif (search_path posé côté serveur par ALTER ROLE ... IN DATABASE)."""
    db = dbname or ("keycloak" if role == "keycloak" else "reloop")
    return psycopg.connect(host=HOST, port=pg_port(), user=role, password=env(_PG_PASSWORDS[role]), dbname=db, **kw)


def pg_superuser(dbname: str = "reloop", **kw) -> psycopg.Connection:
    return psycopg.connect(host=HOST, port=pg_port(), user=os.environ.get("POSTGRES_SUPERUSER", "postgres"),
                           password=env("POSTGRES_PASSWORD"), dbname=dbname, **kw)


def mongo_client(user: str) -> MongoClient:
    """user : catalog_owner | catalog_svc | root."""
    if user == "root":
        u, p = os.environ.get("MONGO_ROOT_USER", "mongo_root"), env("MONGO_ROOT_PASSWORD")
        auth_db = "admin"
    else:
        u = user
        p = env({"catalog_owner": "MONGO_CATALOG_OWNER_PASSWORD", "catalog_svc": "MONGO_CATALOG_SVC_PASSWORD"}[user])
        auth_db = "reloop_catalog"
    return MongoClient(host=HOST, port=mongo_port(), username=u, password=p, authSource=auth_db,
                       serverSelectionTimeoutMS=5000, tz_aware=True)
