#!/usr/bin/env python3
"""Génère docs/architecture/data-dictionary.md DEPUIS les bases réelles (information_schema, pg_constraint, pg_indexes,
commentaires SQL, validateur MongoDB). Le dictionnaire ne peut donc pas diverger des migrations.

    .venv/Scripts/python scripts/gen_data_dictionary.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
from common import mongo_client, pg_superuser  # noqa: E402

SCHEMAS = [("orders", "orders-service", "orders_owner / orders_svc"),
           ("inventory", "stock-service", "inventory_owner / inventory_svc"),
           ("payments", "payment-service", "payments_owner / payments_svc"),
           ("analytics", "insights-service (écrit par le pipeline Spark)", "analytics_owner / analytics_writer (pipeline) / insights_svc (lecture seule)"),
           ("repairs", "repairs-service", "repairs_owner / repairs_svc"),
           ("assistant", "assistant-service", "assistant_owner / assistant_svc")]


def rows(cur, sql, params=None):
    cur.execute(sql, params)
    return cur.fetchall()


def md(s) -> str:
    return str(s if s is not None else "").replace("|", "\\|").replace("\n", " ")


def pg_section(cur, schema: str, service: str, roles: str) -> list[str]:
    out = [f"## Schéma PostgreSQL `{schema}` — {service}", "", f"Rôles : `{roles}` (propriétaire pour les migrations / exécution limitée).", ""]
    tables = rows(cur, """SELECT c.relname, c.relkind, obj_description(c.oid, 'pg_class')
                          FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                          WHERE n.nspname=%s AND c.relkind IN ('r','p','v') AND NOT c.relispartition
                            AND c.relname NOT IN ('flyway_schema_history', 'alembic_version') ORDER BY c.relkind DESC, c.relname""", (schema,))
    for name, kind, comment in tables:
        label = {"r": "table", "p": "table partitionnée", "v": "vue"}[kind]
        out += [f"### `{schema}.{name}` ({label})", ""]
        if comment:
            out += [comment, ""]
        cols = rows(cur, """SELECT a.attname, format_type(a.atttypid, a.atttypmod), NOT a.attnotnull,
                                   pg_get_expr(d.adbin, d.adrelid), a.attidentity, a.attgenerated, col_description(a.attrelid, a.attnum)
                            FROM pg_attribute a LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
                            WHERE a.attrelid=%s::regclass AND a.attnum>0 AND NOT a.attisdropped ORDER BY a.attnum""", (f"{schema}.{name}",))
        out += ["| Colonne | Type | Null | Défaut / génération | Note |", "|---|---|---|---|---|"]
        for col, typ, nullable, default, ident, gen, note in cols:
            extra = default or ""
            if ident:
                extra = "identity" + (" (always)" if ident == "a" else "")
            if gen == "s":
                extra = f"généré : {default}"
            out.append(f"| `{col}` | {md(typ)} | {'oui' if nullable else 'non'} | {md(extra)} | {md(note)} |")
        out.append("")
        if kind != "v":
            cons = rows(cur, """SELECT conname, contype, pg_get_constraintdef(oid) FROM pg_constraint
                                WHERE conrelid=%s::regclass ORDER BY contype, conname""", (f"{schema}.{name}",))
            if cons:
                names = {"p": "PRIMARY KEY", "u": "UNIQUE", "f": "FOREIGN KEY (interne)", "c": "CHECK"}
                out += ["| Contrainte | Type | Définition |", "|---|---|---|"]
                out += [f"| `{n}` | {names.get(t, t)} | `{md(d)}` |" for n, t, d in cons]
                out.append("")
            idx = rows(cur, "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname=%s AND tablename=%s ORDER BY indexname", (schema, name))
            if idx:
                out += ["| Index | Définition |", "|---|---|"]
                out += [f"| `{n}` | `{md(d)}` |" for n, d in idx]
                out.append("")
    parts = rows(cur, """SELECT c.relname, pg_get_expr(c.relpartbound, c.oid) FROM pg_inherits i JOIN pg_class c ON c.oid=i.inhrelid
                         JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=%s ORDER BY 1""", (schema,))
    if parts:
        out += ["### Partitions", "", "| Partition | Bornes |", "|---|---|"] + [f"| `{n}` | `{md(b)}` |" for n, b in parts] + [""]
    trg = rows(cur, """SELECT c.relname, t.tgname, pg_get_triggerdef(t.oid) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
                       JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=%s AND NOT t.tgisinternal AND NOT c.relispartition ORDER BY 1,2""", (schema,))
    if trg:
        out += ["### Triggers", "", "| Table | Trigger | Définition |", "|---|---|---|"] + [f"| `{t}` | `{n}` | `{md(d)}` |" for t, n, d in trg] + [""]
    return out


def mongo_section() -> list[str]:
    c = mongo_client("catalog_owner")
    try:
        db = c["reloop_catalog"]
        out = ["## MongoDB `reloop_catalog` — catalog-service (propriétaire exclusif)", "",
               "Utilisateurs : `catalog_owner` (dbOwner : init, seeds, migrations) / `catalog_svc` (rôle personnalisé `reloop_catalog_app` : "
               "find/insert/update/remove sur `catalog`, find/insert/update sur `counters` ; ni index, ni collMod, ni drop).", ""]
        for coll in ("catalog", "counters"):
            info = db.command("listCollections", filter={"name": coll})["cursor"]["firstBatch"][0]["options"]
            schema = info["validator"]["$jsonSchema"]
            out += [f"### Collection `{coll}`", "", f"Validation : `{info.get('validationLevel')}` / action `{info.get('validationAction')}`.", ""]
            out += ["| Champ | Type BSON | Obligatoire | Contraintes |", "|---|---|---|---|"]
            req = set(schema.get("required", []))
            for f, spec in schema["properties"].items():
                bt = spec.get("bsonType") or ("enum" if "enum" in spec else "")
                bt = "/".join(bt) if isinstance(bt, list) else bt
                cons = {k: v for k, v in spec.items() if k not in ("bsonType", "items", "properties")}
                out.append(f"| `{f}` | {md(bt)} | {'oui' if f in req else 'non'} | {md(json.dumps(cons, ensure_ascii=False)) if cons else ''} |")
            out.append("")
            if "anyOf" in schema:
                out += ["Attributs obligatoires par catégorie (`anyOf`) :", ""]
                for b in schema["anyOf"]:
                    enum = b["properties"]["category"].get("enum")
                    if enum:
                        out.append(f"- `{enum[0]}` : {', '.join('`' + r + '`' for r in b['properties']['attributes']['required'])}")
                    else:  # branche « toute autre catégorie » (référentiels administrables, ADR-040)
                        out.append("- autre catégorie (référentiel) : aucun attribut imposé par la base")
                out.append("")
            out += ["| Index | Clé | Options |", "|---|---|---|"]
            for ix in db[coll].list_indexes():
                opts = {k: v for k, v in ix.items() if k in ("unique", "weights", "default_language")}
                out.append(f"| `{ix['name']}` | `{md(dict(ix['key']))}` | {md(json.dumps(opts, ensure_ascii=False)) if opts else ''} |")
            out.append("")
        return out
    finally:
        c.close()


EXTERNAL = """## Références externes (liens applicatifs, sans contrainte SQL ni FK Mongo)

| Depuis | Colonne / champ | Vers | Vérifié par |
|---|---|---|---|
| `orders.order_items` | `product_id` | `reloop_catalog.catalog.product_id` | orders-service, via l'API catalogue (GraphQL) avant création de commande |
| `inventory.stock`, `inventory.reservation_items`, `inventory.stock_movements` | `product_id` | `reloop_catalog.catalog.product_id` | stock-service, à la réception de stock (la création de produit appelle `POST /v1/inventory`) |
| `inventory.reservations` | `order_id` | `orders.orders.id` | stock-service, lien porté par la requête de réservation |
| `payments.payments` | `order_id` | `orders.orders.id` | payment-service, lien porté par la requête de paiement |
| `orders.saga_instances` | `reservation_id`, `payment_id` | `inventory.reservations.id`, `payments.payments.id` | orders-service (identifiants rendus par les API) |
| `orders.customers` | `auth_issuer`, `auth_subject` | utilisateur Keycloak (claim `iss`, `sub`) | orders-service, depuis le jeton validé ; jamais depuis un corps de requête |

Aucune jointure SQL ni FK ne traverse un schéma (testé : `test_no_foreign_key_crosses_a_schema`).
"""


def main() -> int:
    out = ["# Dictionnaire de données ReLoop Market", "",
           "> Généré par `scripts/gen_data_dictionary.py` depuis les bases réelles. Ne pas éditer à la main : modifier les migrations puis régénérer.",
           "> Toutes les données de démonstration sont synthétiques (`is_synthetic` / `synthetic: true`).", "",
           "Conventions : dates `TIMESTAMPTZ` stockées en UTC (affichage Europe/Paris par la couche présentation) ; montants `BIGINT` en centimes avec "
           "devise explicite ; clés étrangères uniquement internes à un schéma.", ""]
    with pg_superuser() as conn, conn.cursor() as cur:
        for schema, service, roles in SCHEMAS:
            out += pg_section(cur, schema, service, roles)
    out += mongo_section()
    out += [EXTERNAL]
    target = ROOT / "docs" / "architecture" / "data-dictionary.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"{target.relative_to(ROOT)} : {len(out)} lignes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
