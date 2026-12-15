#!/usr/bin/env python3
"""Base PostgreSQL JETABLE pour les tests d'intégration JUnit des services Java (JPA / Hibernate sur un vrai PostgreSQL).

Elle ne touche JAMAIS à la pile Compose du projet : réseau Docker et conteneur à part (préfixe `reloop-jpa-sandbox`), aucun port publié sur l'hôte,
mots de passe jetables (« sandbox »). Les rôles, schémas et privilèges viennent des MÊMES scripts que la vraie pile (Backend/data/database/postgres/bootstrap),
les tables des MÊMES migrations Flyway (celles des services), appliquées par le MÊME outil (flyway/flyway) avec le rôle propriétaire de chaque schéma :
c'est donc aussi le test « base neuve » de la migration.

    python scripts/java_sandbox.py up        # crée (ou réutilise) la base jetable, migrations appliquées
    python scripts/java_sandbox.py reset     # la détruit puis la recrée (base neuve)
    python scripts/java_sandbox.py down      # la détruit
    python scripts/java_sandbox.py status
    python scripts/java_sandbox.py copy-of-stack   # « base EXISTANTE » : copie des 3 schémas Java de la pile réelle (pg_dump en LECTURE SEULE) dans la base jetable

Les tests JUnit d'intégration (classes `*IntegrationTest`) lisent RELOOP_IT_DB_URL ; scripts/maven_test.py le fournit et rattache le conteneur Maven au réseau.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVICES = ROOT / "Backend" / "services"
BOOTSTRAP = ROOT / "Backend" / "data" / "database" / "postgres" / "bootstrap"
NETWORK = "reloop-jpa-sandbox"
DB_HOST = "reloop-jpa-sandbox-pg"
DB_URL = f"jdbc:postgresql://{DB_HOST}:5432/reloop"
PASSWORD = "sandbox"
PG_IMAGE = "postgres:16.6"
FLYWAY_IMAGE = "flyway/flyway:11.3.4"
ENV = {**os.environ, "MSYS_NO_PATHCONV": "1"}

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Copie des seules lignes de 02-post-migrate-grants.sql qui concernent les trois schémas Java (le fichier complet exige aussi repairs et assistant).
POST_GRANTS = """
GRANT DELETE ON orders.idempotency_keys,    orders.outbox_events    TO orders_svc;
GRANT DELETE ON inventory.idempotency_keys, inventory.outbox_events TO inventory_svc;
GRANT DELETE ON payments.idempotency_keys,  payments.outbox_events  TO payments_svc;
REVOKE UPDATE, DELETE ON inventory.quality_checks, inventory.unit_events FROM inventory_svc;
"""


def docker(*args: str, check: bool = True, capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], env=ENV, check=check, text=True, capture_output=capture)


def exists() -> bool:
    out = docker("ps", "-a", "--filter", f"name=^{DB_HOST}$", "--format", "{{.Names}}", capture=True).stdout
    return DB_HOST in out.split()


def running() -> bool:
    out = docker("ps", "--filter", f"name=^{DB_HOST}$", "--format", "{{.Names}}", capture=True).stdout
    return DB_HOST in out.split()


def down() -> None:
    docker("rm", "-f", DB_HOST, check=False, capture=True)
    docker("network", "rm", NETWORK, check=False, capture=True)
    print("[sandbox] supprimée")


def _wait_ready() -> None:
    for _ in range(60):
        r = docker("exec", DB_HOST, "pg_isready", "-U", "postgres", "-d", "postgres", check=False, capture=True)
        if r.returncode == 0:
            time.sleep(1)  # le serveur redémarre une fois pendant l'initialisation de l'image
            r = docker("exec", DB_HOST, "pg_isready", "-U", "postgres", "-d", "postgres", check=False, capture=True)
            if r.returncode == 0:
                return
        time.sleep(1)
    raise SystemExit("[sandbox] PostgreSQL ne répond pas")


def _psql(extra_env: dict[str, str], *cmd: str, volumes: list[str] | None = None) -> None:
    args = ["run", "--rm", "--network", NETWORK, "-e", f"PGHOST={DB_HOST}", "-e", "PGUSER=postgres", "-e", f"PGPASSWORD={PASSWORD}", "-e", "PGDATABASE=postgres"]
    for k, v in extra_env.items():
        args += ["-e", f"{k}={v}"]
    for v in volumes or []:
        args += ["-v", v]
    docker(*args, PG_IMAGE, *cmd)


def up() -> None:
    if running():
        print("[sandbox] déjà démarrée")
        return
    if exists():
        docker("rm", "-f", DB_HOST, capture=True)
    docker("network", "create", NETWORK, check=False, capture=True)
    docker("run", "-d", "--name", DB_HOST, "--network", NETWORK, "-e", f"POSTGRES_PASSWORD={PASSWORD}", PG_IMAGE, capture=True)
    _wait_ready()
    names = ["ORDERS_OWNER", "ORDERS_SVC", "INVENTORY_OWNER", "INVENTORY_SVC", "PAYMENTS_OWNER", "PAYMENTS_SVC", "KEYCLOAK", "ANALYTICS_OWNER",
             "ANALYTICS_WRITER", "INSIGHTS_SVC", "REPAIRS_OWNER", "REPAIRS_SVC", "ASSISTANT_OWNER", "ASSISTANT_SVC"]
    _psql({f"PG_{n}_PASSWORD": PASSWORD for n in names}, "psql", "-v", "ON_ERROR_STOP=1", "-f", "/bootstrap/01-roles-and-schemas.sql",
          volumes=[f"{BOOTSTRAP}:/bootstrap:ro"])
    for schema, owner, module in (("orders", "orders_owner", "orders-service"), ("inventory", "inventory_owner", "stock-service"),
                                  ("payments", "payments_owner", "payment-service")):
        docker("run", "--rm", "--network", NETWORK, "-v", f"{SERVICES / module / 'src' / 'main' / 'resources' / 'db' / 'migration'}:/flyway/sql:ro",
               "-e", f"FLYWAY_URL=jdbc:postgresql://{DB_HOST}:5432/reloop", "-e", f"FLYWAY_USER={owner}", "-e", f"FLYWAY_PASSWORD={PASSWORD}",
               "-e", f"FLYWAY_SCHEMAS={schema}", "-e", f"FLYWAY_DEFAULT_SCHEMA={schema}", "-e", "FLYWAY_LOCATIONS=filesystem:/flyway/sql",
               "-e", "FLYWAY_CREATE_SCHEMAS=false", FLYWAY_IMAGE, "migrate", capture=True)
        print(f"[sandbox] migrations {schema} appliquées")
    _psql({}, "psql", "-v", "ON_ERROR_STOP=1", "-d", "reloop", "-c", POST_GRANTS)
    print(f"[sandbox] prête : {DB_URL} (réseau {NETWORK}, rôles *_svc, mot de passe jetable)")


def up_from_stack(source: str | None = None) -> None:
    """Base jetable dont les schémas orders / inventory / payments sont la COPIE de ceux de la pile réelle (données et historique Flyway compris).

    Lecture seule côté pile : `pg_dump` ne prend que des verrous de lecture. Rôles et schémas viennent du bootstrap habituel ; la restauration remplace les tables vides.
    Sert à vérifier qu'Hibernate (validate) et les requêtes fonctionnent sur une base déjà utilisée, pas seulement sur une base neuve.
    """
    source = source or os.environ.get("RELOOP_POSTGRES_CONTAINER", "reloop-market-postgres-1")
    if running():
        down()
    docker("network", "create", NETWORK, check=False, capture=True)
    docker("run", "-d", "--name", DB_HOST, "--network", NETWORK, "-e", f"POSTGRES_PASSWORD={PASSWORD}", PG_IMAGE, capture=True)
    _wait_ready()
    names = ["ORDERS_OWNER", "ORDERS_SVC", "INVENTORY_OWNER", "INVENTORY_SVC", "PAYMENTS_OWNER", "PAYMENTS_SVC", "KEYCLOAK", "ANALYTICS_OWNER",
             "ANALYTICS_WRITER", "INSIGHTS_SVC", "REPAIRS_OWNER", "REPAIRS_SVC", "ASSISTANT_OWNER", "ASSISTANT_SVC"]
    _psql({f"PG_{n}_PASSWORD": PASSWORD for n in names}, "psql", "-v", "ON_ERROR_STOP=1", "-f", "/bootstrap/01-roles-and-schemas.sql", volumes=[f"{BOOTSTRAP}:/bootstrap:ro"])
    dump = subprocess.run(["docker", "exec", source, "pg_dump", "-U", "postgres", "-Fc", "-n", "orders", "-n", "inventory", "-n", "payments", "reloop"],
                          env=ENV, check=True, capture_output=True).stdout
    subprocess.run(["docker", "exec", "-i", DB_HOST, "sh", "-c", "cat > /tmp/stack.dump"], input=dump, env=ENV, check=True)
    r = subprocess.run(["docker", "exec", DB_HOST, "pg_restore", "-U", "postgres", "-d", "reloop", "--clean", "--if-exists", "/tmp/stack.dump"], env=ENV, text=True, capture_output=True)
    if r.returncode != 0:
        print(r.stderr[-2000:])
        raise SystemExit("[sandbox] restauration de la copie incomplète")
    print(f"[sandbox] copie de la pile ({len(dump) // 1024} Ko) restaurée : {DB_URL}")


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "up":
        up()
    elif cmd == "reset":
        down()
        up()
    elif cmd == "copy-of-stack":
        up_from_stack()
    elif cmd == "down":
        down()
    elif cmd == "status":
        print("[sandbox] " + ("démarrée" if running() else "absente"))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
