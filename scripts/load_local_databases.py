#!/usr/bin/env python3
"""Charge le jeu de données de démonstration ReLoop Market dans VOS bases locales (MongoDB et/ou PostgreSQL installés sur le poste),
sous forme d'une NOUVELLE base nommée `reloop_market` : aucune base existante (ex. ProduitsDB, postgres) n'est modifiée.

Source : les conteneurs de démonstration (`docker compose -f Backend/data/database/demo/compose.demo.yaml up -d`, ports 55433 et 57018, mots de passe PUBLICS `reloop_demo`).
Cible  : le serveur local (MongoDB sans authentification par défaut ; PostgreSQL : le mot de passe est demandé, jamais écrit ni affiché).

  python scripts/load_local_databases.py mongo                         # MongoDB local 127.0.0.1:27017 -> base reloop_market
  python scripts/load_local_databases.py postgres --port 5432 --user postgres
  python scripts/load_local_databases.py both --port 5432 --user postgres
  options : --db <nom> (défaut reloop_market) ; --replace (supprime puis recrée la base cible, UNIQUEMENT si c'est une base créée par ce script)

Table `products` (PostgreSQL) : dans la plateforme, le CATALOGUE vit dans MongoDB (catalog-service) et PostgreSQL ne garde que des `product_id` (commandes, stock). Pour pouvoir
interroger les produits en SQL, ce script ajoute à la base locale une COPIE de consultation : `public.products` (30 références) et `public.product_compatibilities`, reliées aux
`orders.order_items.product_id` et `inventory.stock.product_id` (exemple : `select p.name, s.quantity_on_hand from inventory.stock s join products p using (product_id)`).
Les rôles métier du projet (orders_owner…) ne sont PAS créés sur votre serveur : la base PostgreSQL appartient à l'utilisateur qui se connecte
(dump restauré avec --no-owner --no-privileges). Elle sert à consulter et analyser les données, pas à lancer les services du projet (qui utilisent leurs propres rôles via Docker).
"""
from __future__ import annotations

import argparse
import getpass
import os
import subprocess
import sys
from pathlib import Path

DEMO_PG = "reloop-demo-postgres-demo-1"
DEMO_MONGO_URI = "mongodb://reloop_demo:reloop_demo@127.0.0.1:57018/?authSource=admin"
MARK_COLLECTION = "_reloop_demo_marker"  # marque une base créée par ce script (garde-fou de --replace)


def say(msg: str) -> None:
    print(f"[local] {msg}", flush=True)


# ---- MongoDB -----------------------------------------------------------------------------------------------------------------
def load_mongo(uri: str, target: str, replace: bool) -> None:
    import pymongo

    src = pymongo.MongoClient(DEMO_MONGO_URI, serverSelectionTimeoutMS=8000)["reloop_catalog"]
    dst_client = pymongo.MongoClient(uri, serverSelectionTimeoutMS=5000)
    dst_client.admin.command("ping")
    if target in dst_client.list_database_names():
        if not replace:
            raise SystemExit(f"La base MongoDB « {target} » existe déjà : rien n'est modifié (ajoutez --replace pour la recréer, seulement si elle vient de ce script).")
        if MARK_COLLECTION not in dst_client[target].list_collection_names():
            raise SystemExit(f"« {target} » n'a pas été créée par ce script : refus de la supprimer.")
        dst_client.drop_database(target)
        say(f"base MongoDB {target} supprimée (créée par ce script) puis recréée")
    dst = dst_client[target]
    for info in src.list_collections():
        name = info["name"]
        opts = info.get("options", {})
        dst.create_collection(name, **{k: opts[k] for k in ("validator", "validationLevel", "validationAction") if k in opts})
        docs = list(src[name].find())
        if docs:
            dst[name].insert_many(docs)
        for spec in src[name].list_indexes():
            if spec["name"] == "_id_":
                continue
            spec = dict(spec)
            key = spec.pop("key")
            spec.pop("v", None)
            spec.pop("ns", None)
            if "weights" in spec:  # index texte : listIndexes expose _fts/_ftsx, createIndexes attend les champs d'origine
                key = {f: "text" for f in spec["weights"]}
                spec.pop("textIndexVersion", None)
            dst.command("createIndexes", name, indexes=[{"key": key, **spec}])
        say(f"MongoDB {target}.{name} : {dst[name].estimated_document_count()} documents, {len(list(dst[name].list_indexes()))} index")
    dst[MARK_COLLECTION].insert_one({"source": "scripts/load_local_databases.py", "note": "base de démonstration ReLoop Market ; supprimable"})
    say(f"OK : base MongoDB « {target} » créée sur {uri} (les autres bases, dont ProduitsDB, n'ont pas été touchées)")


# ---- PostgreSQL --------------------------------------------------------------------------------------------------------------
def psql(args_conn: list[str], password: str, sql_in: bytes | None = None, command: str | None = None, db: str = "postgres") -> subprocess.CompletedProcess:
    """psql exécuté DANS un conteneur postgres:16.6 (aucun client à installer) ; le mot de passe passe par l'environnement du conteneur, pas par la ligne de commande."""
    cmd = ["docker", "run", "--rm", "-i", "-e", "PGPASSWORD", "postgres:16.6", "psql", "-v", "ON_ERROR_STOP=1", "-X", "-q", *args_conn, "-d", db]
    if command:
        cmd += ["-At", "-c", command]
    return subprocess.run(cmd, input=sql_in, capture_output=True, env={**os.environ, "PGPASSWORD": password})


def read_local_file() -> str | None:
    """Mot de passe lu dans `.local-pg.env` (ligne `LOCAL_PG_PASSWORD=...`), fichier créé par l'utilisateur et ignoré par Git : il n'a pas à transiter par un chat."""
    f = Path(__file__).resolve().parent.parent / ".local-pg.env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.startswith("LOCAL_PG_PASSWORD="):
                return line.split("=", 1)[1].strip().strip('"') or None
    return None


def load_postgres(host: str, port: int, user: str, target: str, replace: bool) -> None:
    password = os.environ.get("LOCAL_PG_PASSWORD") or read_local_file() or getpass.getpass(f"Mot de passe PostgreSQL de « {user} » sur {host}:{port} (non affiché) : ")
    conn = ["-h", "host.docker.internal" if host in ("127.0.0.1", "localhost") else host, "-p", str(port), "-U", user]
    r = psql(conn, password, command="select version()")
    if r.returncode != 0:
        raise SystemExit("Connexion PostgreSQL impossible : " + r.stderr.decode(errors="replace").strip().splitlines()[-1][:200])
    say("connecté : " + r.stdout.decode().strip()[:60])
    exists = psql(conn, password, command=f"select 1 from pg_database where datname = '{target}'").stdout.decode().strip() == "1"
    if exists:
        if not replace:
            raise SystemExit(f"La base PostgreSQL « {target} » existe déjà : rien n'est modifié (--replace pour la recréer, seulement si elle vient de ce script).")
        marked = psql(conn, password, db=target, command="select 1 from information_schema.schemata where schema_name = 'reloop_demo_marker'").stdout.decode().strip() == "1"
        if not marked:
            raise SystemExit(f"« {target} » n'a pas été créée par ce script : refus de la supprimer.")
        r = psql(conn, password, command=f'drop database "{target}"')
        if r.returncode != 0:
            raise SystemExit(r.stderr.decode(errors="replace")[-300:])
        say(f"base PostgreSQL {target} supprimée (créée par ce script) puis recréée")
    say("export des données de démonstration (pg_dump 16, sans propriétaires ni droits)")
    d = subprocess.run(["docker", "exec", DEMO_PG, "pg_dump", "-U", "postgres", "-d", "reloop", "--no-owner", "--no-privileges", "--no-comments"], capture_output=True)
    if d.returncode != 0:
        raise SystemExit("pg_dump a échoué (conteneur de démonstration démarré ?) : " + d.stderr.decode(errors="replace")[-300:])
    # template0 + tri C : évite l'erreur « collation version mismatch » de template1 sans modifier le serveur
    r = psql(conn, password, command=f"create database \"{target}\" template template0 encoding 'UTF8' lc_collate 'C' lc_ctype 'C'")
    if r.returncode != 0:
        raise SystemExit(r.stderr.decode(errors="replace")[-300:])
    r = psql(conn, password, sql_in=d.stdout + products_sql() + b"\nCREATE SCHEMA reloop_demo_marker;\n", db=target)
    if r.returncode != 0:
        raise SystemExit("Restauration échouée : " + r.stderr.decode(errors="replace")[-600:])
    counts = psql(conn, password, db=target, command="select (select count(*) from orders.orders), (select count(*) from orders.customers), (select count(*) from inventory.stock), (select count(*) from payments.payments), (select count(*) from public.products), (select count(*) from public.product_compatibilities)").stdout.decode().strip()
    say(f"OK : base PostgreSQL « {target} » créée sur {host}:{port} — commandes|clients|lignes de stock|paiements|produits|compatibilités = {counts} (les autres bases n'ont pas été touchées)")


# ---- table de consultation « products » ------------------------------------------------------------------------------------------
def sql_lit(v) -> str:
    """Littéral SQL sûr : NULL, nombres, booléens, texte avec apostrophes doublées (aucune valeur n'est interpolée sans échappement)."""
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return str(v)
    return "'" + str(v).replace("'", "''") + "'"


def products_sql() -> bytes:
    """Copie de consultation du catalogue MongoDB (conteneur de démonstration) : tables `products` et `product_compatibilities` (public)."""
    import json
    import pymongo

    docs = list(pymongo.MongoClient(DEMO_MONGO_URI, serverSelectionTimeoutMS=8000)["reloop_catalog"]["catalog"].find().sort("product_id", 1))
    out = ["""
CREATE TABLE public.products (
    product_id     BIGINT PRIMARY KEY,
    sku            TEXT NOT NULL UNIQUE,
    name           TEXT NOT NULL,
    category       TEXT NOT NULL,
    price_cents    BIGINT NOT NULL CHECK (price_cents >= 0),
    currency       TEXT NOT NULL DEFAULT 'EUR',
    condition      TEXT,
    status         TEXT NOT NULL,
    lifecycle      TEXT NOT NULL,
    description    TEXT,
    attributes     JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_synthetic   BOOLEAN NOT NULL DEFAULT TRUE,
    created_at     TIMESTAMPTZ
);
COMMENT ON TABLE public.products IS 'COPIE DE CONSULTATION du catalogue MongoDB (source de vérité : catalog-service). Ne pas modifier ici.';
CREATE TABLE public.product_compatibilities (
    product_id       BIGINT NOT NULL REFERENCES public.products(product_id) ON DELETE CASCADE,
    equipment_model  TEXT NOT NULL,
    validated        BOOLEAN NOT NULL,
    source           TEXT,
    PRIMARY KEY (product_id, equipment_model)
);
"""]
    for d in docs:
        out.append("INSERT INTO public.products (product_id, sku, name, category, price_cents, currency, condition, status, lifecycle, description, attributes, is_synthetic, created_at) VALUES ("
                   + ", ".join([sql_lit(d["product_id"]), sql_lit(d["sku"]), sql_lit(d["name"]), sql_lit(str(d["category"]).upper()), sql_lit(d["price_cents"]), sql_lit(d.get("currency", "EUR")),
                                sql_lit(d.get("condition")), sql_lit(d.get("status")), sql_lit(d.get("lifecycle")), sql_lit(d.get("description")),
                                sql_lit(json.dumps(d.get("attributes", {}), ensure_ascii=False)) + "::jsonb", sql_lit(bool(d.get("is_synthetic", True))), sql_lit(d.get("created_at"))]) + ");")
        for c in d.get("compatibility", []):
            out.append("INSERT INTO public.product_compatibilities (product_id, equipment_model, validated, source) VALUES ("
                       + ", ".join([sql_lit(d["product_id"]), sql_lit(c["equipment_model"]), sql_lit(bool(c.get("validated"))), sql_lit(c.get("source"))]) + ") ON CONFLICT DO NOTHING;")
    return ("\n".join(out) + "\n").encode("utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["mongo", "postgres", "both"])
    ap.add_argument("--db", default="reloop_market")
    ap.add_argument("--replace", action="store_true")
    ap.add_argument("--mongo-uri", default="mongodb://127.0.0.1:27017")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5432)
    ap.add_argument("--user", default="postgres")
    a = ap.parse_args()
    if a.what in ("mongo", "both"):
        load_mongo(a.mongo_uri, a.db, a.replace)
    if a.what in ("postgres", "both"):
        load_postgres(a.host, a.port, a.user, a.db, a.replace)


if __name__ == "__main__":
    sys.exit(main())
