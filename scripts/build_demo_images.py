#!/usr/bin/env python3
"""Construit les images de DÉMONSTRATION PostgreSQL et MongoDB (données synthétiques déjà chargées) et les exporte dans un fichier.

Principe : base FRAÎCHE jetable (jamais vos bases ni votre .env) -> amorçage des rôles -> migrations Flyway -> grants -> jeu de données
synthétique -> export SQL / archive -> `docker build` -> vérification des comptes -> `docker save`. Les mots de passe de l'image sont
PUBLICS (reloop_demo) : ce ne sont pas ceux de .env et ne doivent jamais servir ailleurs. Rien n'est publié : les images restent locales.

    .venv/Scripts/python scripts/build_demo_images.py            # construit + vérifie + exporte Backend/data/database/demo/dist/reloop-demo-images.tar.gz
Prérequis : Docker démarré, images postgres:16.6, mongo:7.0.16, flyway/flyway:11.3.4 présentes ou téléchargeables.
"""
from __future__ import annotations

import gzip
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "Backend" / "data" / "database" / "demo"
DIST = DEMO / "dist"
NET, PG, MG = "reloop-demo-build", "rl-demo-pg", "rl-demo-mongo"
PW = "reloop_demo"
PG_PORT, MG_PORT = 55998, 57998
IMAGES = ("reloop/postgres-demo:1.0", "reloop/mongo-demo:1.0")
PG_VARS = ["PG_ORDERS_OWNER_PASSWORD", "PG_ORDERS_SVC_PASSWORD", "PG_INVENTORY_OWNER_PASSWORD", "PG_INVENTORY_SVC_PASSWORD", "PG_PAYMENTS_OWNER_PASSWORD",
           "PG_PAYMENTS_SVC_PASSWORD", "PG_KEYCLOAK_PASSWORD", "PG_ANALYTICS_OWNER_PASSWORD", "PG_ANALYTICS_WRITER_PASSWORD", "PG_INSIGHTS_SVC_PASSWORD",
           "PG_REPAIRS_OWNER_PASSWORD", "PG_REPAIRS_SVC_PASSWORD", "PG_ASSISTANT_OWNER_PASSWORD", "PG_ASSISTANT_SVC_PASSWORD"]
MIGRATIONS = {  # schéma -> (rôle propriétaire, dossier de migrations)
    "orders": ("orders_owner", "Backend/services/orders-service/src/main/resources/db/migration"),
    "inventory": ("inventory_owner", "Backend/services/stock-service/src/main/resources/db/migration"),
    "payments": ("payments_owner", "Backend/services/payment-service/src/main/resources/db/migration"),
}
ALEMBIC = {  # schéma -> image du service Python qui porte les migrations (construire d'abord : docker compose --profile core build)
    "analytics": "reloop-insights-migrate:dev",
    "repairs": "reloop-repairs-service:dev",
    "assistant": "reloop-assistant-service:dev",
}


def run(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    """Exécute une commande (sans shell) ; en cas d'échec, affiche la fin de la sortie. `stdout` reste disponible en octets."""
    r = subprocess.run(list(args), capture_output=True)
    if check and r.returncode != 0:
        detail = (r.stdout + r.stderr).decode(errors="replace")[-1500:]
        raise SystemExit("échec : " + " ".join(args[:8]) + " …\n" + detail)
    return r


def say(msg: str) -> None:
    print(f"[demo] {msg}", flush=True)


def cleanup() -> None:
    for c in (PG, MG, "rl-demo-verify-pg", "rl-demo-verify-mongo"):
        subprocess.run(["docker", "rm", "-f", c], capture_output=True)
    subprocess.run(["docker", "network", "rm", NET], capture_output=True)


def wait(cmd: list[str], what: str, tries: int = 60) -> None:
    for _ in range(tries):
        if subprocess.run(cmd, capture_output=True).returncode == 0:
            return
        time.sleep(2)
    raise SystemExit(f"délai dépassé : {what}")


def main() -> int:
    cleanup()
    DIST.mkdir(parents=True, exist_ok=True)
    ctx = DEMO / "_build"
    shutil.rmtree(ctx, ignore_errors=True)
    (ctx / "pg").mkdir(parents=True)
    (ctx / "mongo").mkdir(parents=True)
    try:
        say("réseau et bases jetables")
        run("docker", "network", "create", NET)
        run("docker", "run", "-d", "--name", PG, "--network", NET, "-e", f"POSTGRES_PASSWORD={PW}", "-p", f"127.0.0.1:{PG_PORT}:5432", "postgres:16.6")
        run("docker", "run", "-d", "--name", MG, "--network", NET, "-e", "MONGO_INITDB_ROOT_USERNAME=mongo_root", "-e", f"MONGO_INITDB_ROOT_PASSWORD={PW}",
            "-p", f"127.0.0.1:{MG_PORT}:27017", "mongo:7.0.16")
        wait(["docker", "exec", PG, "pg_isready", "-U", "postgres"], "PostgreSQL")
        wait(["docker", "exec", MG, "mongosh", "--quiet", "-u", "mongo_root", "-p", PW, "--authenticationDatabase", "admin", "--eval", "db.adminCommand('ping').ok"], "MongoDB")
        time.sleep(3)

        say("rôles, schémas, privilèges (mêmes scripts que le projet)")
        boot = (ROOT / "Backend" / "data" / "database" / "postgres" / "bootstrap").as_posix()
        envs = [x for v in PG_VARS for x in ("-e", f"{v}={PW}")]
        run("docker", "run", "--rm", "--network", NET, "-v", f"{boot}:/bootstrap:ro", "-e", f"PGHOST={PG}", "-e", "PGUSER=postgres", "-e", f"PGPASSWORD={PW}", "-e", "PGDATABASE=postgres",
            *envs, "postgres:16.6", "psql", "-v", "ON_ERROR_STOP=1", "-q", "-f", "/bootstrap/01-roles-and-schemas.sql")
        for schema, (owner, path) in MIGRATIONS.items():
            say(f"migrations {schema}")
            run("docker", "run", "--rm", "--network", NET, "-v", f"{(ROOT / path).as_posix()}:/flyway/sql:ro", "-e", f"FLYWAY_URL=jdbc:postgresql://{PG}:5432/reloop", "-e", f"FLYWAY_USER={owner}",
                "-e", f"FLYWAY_PASSWORD={PW}", "-e", f"FLYWAY_SCHEMAS={schema}", "-e", f"FLYWAY_DEFAULT_SCHEMA={schema}", "-e", "FLYWAY_LOCATIONS=filesystem:/flyway/sql",
                "-e", "FLYWAY_CREATE_SCHEMAS=false", "flyway/flyway:11.3.4", "migrate")
        for schema, image in ALEMBIC.items():
            say(f"migrations {schema} (Alembic)")
            run("docker", "run", "--rm", "--network", NET, "-e", f"MIGRATION_HOST={PG}", "-e", "MIGRATION_PORT=5432", "-e", f"MIGRATION_PASSWORD={PW}", image, "alembic", "upgrade", "head")
        run("docker", "run", "--rm", "--network", NET, "-v", f"{boot}:/bootstrap:ro", "-e", f"PGHOST={PG}", "-e", "PGUSER=postgres", "-e", f"PGPASSWORD={PW}", "-e", "PGDATABASE=postgres",
            "postgres:16.6", "psql", "-v", "ON_ERROR_STOP=1", "-q", "-f", "/bootstrap/02-post-migrate-grants.sql")

        say("catalogue MongoDB (validateur, index)")
        run("docker", "run", "--rm", "--network", NET, "-v", f"{(ROOT / 'Backend' / 'data' / 'database' / 'mongodb').as_posix()}:/init:ro", "-e", f"MONGO_CATALOG_OWNER_PASSWORD={PW}", "-e", f"MONGO_CATALOG_SVC_PASSWORD={PW}",
            "-e", "MONGO_ROOT_USER=mongo_root", "-e", f"MONGO_ROOT_PASSWORD={PW}", "mongo:7.0.16", "mongosh", "--quiet", "--host", MG, "-u", "mongo_root", "-p", PW,
            "--authenticationDatabase", "admin", "/init/init-catalog.js")

        say("jeu de données SYNTHÉTIQUE (graine déterministe)")
        env = {**os.environ, "POSTGRES_PORT": str(PG_PORT), "MONGO_PORT": str(MG_PORT), "POSTGRES_PASSWORD": PW, "MONGO_ROOT_USER": "mongo_root", "MONGO_ROOT_PASSWORD": PW,
               "MONGO_CATALOG_OWNER_PASSWORD": PW, "MONGO_CATALOG_SVC_PASSWORD": PW, **{v: PW for v in PG_VARS}}
        py = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        r = subprocess.run([str(py), str(ROOT / "Backend" / "data" / "database" / "seeds" / "seed.py")], env=env, cwd=ROOT, capture_output=True, text=True)
        if r.returncode:
            raise SystemExit("seed.py a échoué :\n" + (r.stdout + r.stderr)[-1500:])
        say(r.stdout.strip().splitlines()[0])

        say("export PostgreSQL (rôles + base) et MongoDB (archive)")
        g = run("docker", "exec", PG, "pg_dumpall", "-U", "postgres", "--globals-only")
        lines = [ln for ln in g.stdout.decode("utf-8").splitlines() if not ln.startswith("CREATE ROLE postgres;")]
        (ctx / "pg" / "globals.sql").write_text("\n".join(lines) + "\n", encoding="utf-8")
        d = run("docker", "exec", PG, "pg_dump", "-U", "postgres", "-C", "-d", "reloop")
        (ctx / "pg" / "reloop.sql").write_bytes(d.stdout)
        m = run("docker", "exec", MG, "mongodump", "-u", "mongo_root", "-p", PW, "--authenticationDatabase", "admin", "--db", "reloop_catalog", "--archive", "--gzip")
        (ctx / "mongo" / "catalog.archive.gz").write_bytes(m.stdout)
        shutil.copy(DEMO / "Dockerfile.postgres", ctx / "pg" / "Dockerfile")
        shutil.copy(DEMO / "Dockerfile.mongo", ctx / "mongo" / "Dockerfile")

        say("construction des images")
        run("docker", "build", "-t", IMAGES[0], str(ctx / "pg"))
        run("docker", "build", "-t", IMAGES[1], str(ctx / "mongo"))
    finally:
        cleanup()

    say("vérification : démarrage des images construites")
    try:
        run("docker", "run", "-d", "--name", "rl-demo-verify-pg", "-p", "127.0.0.1:55997:5432", IMAGES[0])
        run("docker", "run", "-d", "--name", "rl-demo-verify-mongo", "-p", "127.0.0.1:57997:27017", IMAGES[1])
        wait(["docker", "exec", "rl-demo-verify-pg", "pg_isready", "-U", "postgres", "-d", "reloop"], "image PostgreSQL")
        wait(["docker", "exec", "rl-demo-verify-mongo", "mongosh", "--quiet", "-u", "reloop_demo", "-p", PW, "--authenticationDatabase", "admin", "--eval", "db.adminCommand('ping').ok"], "image MongoDB")
        sql = ("SELECT (SELECT count(*) FROM orders.orders), (SELECT count(*) FROM orders.customers), (SELECT count(*) FROM inventory.stock), "
               "(SELECT count(*) FROM inventory.warehouses), (SELECT count(*) FROM payments.payments), (SELECT count(*) FROM inventory.stock_movements)")
        counts = run("docker", "exec", "-e", f"PGPASSWORD={PW}", "rl-demo-verify-pg", "psql", "-h", "127.0.0.1", "-U", "postgres", "-d", "reloop", "-At", "-c", sql).stdout.decode().strip().splitlines()[-1]
        orders, customers, stock, wh, pays, moves = (int(x) for x in counts.split("|"))
        assert orders >= 50 and customers >= 10 and stock >= 20 and wh == 3 and pays >= 30 and moves >= 100, counts
        n = run("docker", "exec", "rl-demo-verify-mongo", "mongosh", "--quiet", "-u", "reloop_demo", "-p", PW, "--authenticationDatabase", "admin", "--eval",
                "db.getSiblingDB('reloop_catalog').catalog.countDocuments({})").stdout.decode().strip().splitlines()[-1]
        assert int(n) >= 30, n
        say(f"OK : {orders} commandes, {customers} clients, {stock} lignes de stock, {wh} entrepôts, {pays} paiements, {moves} mouvements ; {n} produits MongoDB")
    finally:
        cleanup()
        shutil.rmtree(ctx, ignore_errors=True)

    say("export des images (docker save)")
    out = DIST / "reloop-demo-images.tar.gz"
    tmp = DIST / "reloop-demo-images.tar"
    run("docker", "save", "-o", str(tmp), *IMAGES)
    with open(tmp, "rb") as src, gzip.open(out, "wb", compresslevel=6) as dst:
        shutil.copyfileobj(src, dst)
    tmp.unlink()
    shutil.copy(DEMO / "compose.demo.yaml", DIST / "compose.demo.yaml")
    shutil.copy(DEMO / "README-DEMO.md", DIST / "README-DEMO.md")
    say(f"prêt : {out.relative_to(ROOT)} ({out.stat().st_size / 1e6:.0f} Mo) + compose.demo.yaml + README-DEMO.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
