#!/usr/bin/env python3
"""Sauvegarde PostgreSQL + MongoDB puis restauration dans des conteneurs JETABLES ET ISOLÉS (--network none),
puis comparaison des empreintes. Ne touche jamais aux volumes de travail.

    .venv/Scripts/python scripts/backup_restore_check.py

Sortie : backups/<horodatage>/ (ignoré par Git : contient des données et des rôles) et un compte rendu Markdown
dans docs/evidence/. Code retour 0 uniquement si toutes les empreintes sont identiques.
"""
from __future__ import annotations

import datetime as dt
import json
import secrets
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAMP = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "backups" / STAMP
EVIDENCE = ROOT / "docs" / "evidence" / f"backup-restore-{STAMP}.md"
PG_IMAGE, MONGO_IMAGE = "postgres:16.6", "mongo:7.0.16"
PG_T, MONGO_T = f"reloop-restore-pg-{STAMP.lower()}", f"reloop-restore-mongo-{STAMP.lower()}"
SCHEMAS = ("orders", "inventory", "payments")  # `analytics` exclu : projections dérivées, reconstruites par rejeu (scripts/reset_data_platform.py), et modifiées en continu par le pipeline
log: list[str] = []


def sh(args: list[str], *, cwd=ROOT, check=True, input_: bytes | None = None) -> subprocess.CompletedProcess:
    r = subprocess.run(args, cwd=cwd, capture_output=True, input=input_)
    if check and r.returncode != 0:
        raise RuntimeError(f"{' '.join(args[:6])} ... a échoué ({r.returncode}) : {r.stderr.decode(errors='replace')[:600]}")
    return r


def say(msg: str):
    print(msg, flush=True)
    log.append(msg)


def compose_exec(service: str, *cmd: str, check=True) -> subprocess.CompletedProcess:
    return sh(["docker", "compose", "--profile", "core", "exec", "-T", service, *cmd], check=check)


def psql(container: str, sql: str, db: str = "postgres", compose_service: str | None = None) -> str:
    base = (["docker", "compose", "--profile", "core", "exec", "-T", compose_service] if compose_service else ["docker", "exec", "-i", container])
    return sh([*base, "psql", "-U", "postgres", "-d", db, "-At", "-F", "|", "-c", sql]).stdout.decode().strip()


def fingerprints(container: str, compose_service: str | None = None) -> dict[str, str]:
    tables = psql(container, "SELECT table_schema||'.'||table_name FROM information_schema.tables "
                             "WHERE table_schema IN ('orders','inventory','payments') AND table_type='BASE TABLE' ORDER BY 1",
                  "reloop", compose_service).splitlines()
    out = {}
    for t in tables:
        if t.endswith("flyway_schema_history"):
            continue
        # empreinte indépendante de l'ordre physique : nombre de lignes + md5 des lignes triées
        out[t] = psql(container, f"SELECT count(*) || ':' || COALESCE(md5(string_agg(x::text, '|' ORDER BY x::text)), '-') FROM {t} x",
                      "reloop", compose_service)
    return out


def wait_pg(container: str):
    for _ in range(60):
        if sh(["docker", "exec", container, "pg_isready", "-U", "postgres"], check=False).returncode == 0:
            # l'entrypoint redémarre le serveur après l'init : on exige deux réponses consécutives
            time.sleep(2)
            if sh(["docker", "exec", container, "pg_isready", "-U", "postgres"], check=False).returncode == 0:
                return
        time.sleep(1)
    raise RuntimeError("PostgreSQL de test non prêt")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    ok = True
    try:
        # ---- 1. sauvegardes -----------------------------------------------------------------------
        say("1. sauvegarde PostgreSQL (rôles globaux sans mots de passe, bases reloop et keycloak)")
        (OUT / "globals.sql").write_bytes(compose_exec("postgres", "pg_dumpall", "-U", "postgres", "--globals-only", "--no-role-passwords").stdout)
        for db in ("reloop", "keycloak"):
            (OUT / f"{db}.dump").write_bytes(compose_exec("postgres", "pg_dump", "-U", "postgres", "-Fc", "--create", db).stdout)
        say("2. sauvegarde MongoDB (reloop_catalog : documents, index, validateur)")
        (OUT / "mongo.archive.gz").write_bytes(compose_exec(
            "mongo", "sh", "-c",
            'mongodump --quiet --archive --gzip -u "$MONGO_INITDB_ROOT_USERNAME" -p "$MONGO_INITDB_ROOT_PASSWORD" '
            "--authenticationDatabase admin --db reloop_catalog").stdout)
        for f in sorted(OUT.iterdir()):
            say(f"   - {f.name}: {f.stat().st_size} octets")

        # ---- 2. cibles isolées -----------------------------------------------------------------------
        say("3. démarrage de cibles jetables sans réseau (--network none)")
        sh(["docker", "run", "-d", "--rm", "--network", "none", "--name", PG_T, "-e", f"POSTGRES_PASSWORD={secrets.token_urlsafe(12)}", PG_IMAGE])
        sh(["docker", "run", "-d", "--rm", "--network", "none", "--name", MONGO_T, MONGO_IMAGE])
        wait_pg(PG_T)

        # ---- 3. restauration PostgreSQL -----------------------------------------------------------------
        say("4. restauration PostgreSQL : rôles (hors postgres), puis bases avec propriétaires et privilèges")
        globals_sql = "\n".join(l for l in (OUT / "globals.sql").read_text(encoding="utf-8").splitlines()
                                if "ROLE postgres" not in l)
        sh(["docker", "exec", "-i", PG_T, "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-q"], input_=globals_sql.encode())
        for db in ("reloop", "keycloak"):
            sh(["docker", "cp", str(OUT / f"{db}.dump"), f"{PG_T}:/tmp/{db}.dump"])
            sh(["docker", "exec", PG_T, "pg_restore", "-U", "postgres", "--create", "-d", "postgres", "--exit-on-error", f"/tmp/{db}.dump"])

        src, dst = fingerprints("", "postgres"), fingerprints(PG_T)
        say(f"5. comparaison des empreintes (nombre de lignes + md5) sur {len(src)} tables")
        for t in sorted(src):
            same = src[t] == dst.get(t)
            ok &= same
            say(f"   {'OK ' if same else 'KO '} {t:42s} {src[t].split(':')[0]:>6} lignes")
        if set(src) != set(dst):
            ok = False
            say(f"   KO tables différentes : {set(src) ^ set(dst)}")

        say("6. fidélité des privilèges après restauration")
        checks = {
            "orders_svc a USAGE sur orders": ("SELECT has_schema_privilege('orders_svc','orders','USAGE')", "t"),
            "orders_svc n'a PAS USAGE sur inventory": ("SELECT has_schema_privilege('orders_svc','inventory','USAGE')", "f"),
            "orders_svc n'a PAS le droit DELETE sur orders.orders": ("SELECT has_table_privilege('orders_svc','orders.orders','DELETE')", "f"),
            "orders_svc a DELETE sur idempotency_keys": ("SELECT has_table_privilege('orders_svc','orders.idempotency_keys','DELETE')", "t"),
            "base reloop en UTC": ("SELECT setconfig::text FROM pg_db_role_setting s JOIN pg_database d ON d.oid=s.setdatabase WHERE d.datname='reloop' AND s.setrole=0", "{TimeZone=UTC}"),
        }
        for label, (sql, expected) in checks.items():
            got = psql(PG_T, sql, "reloop")
            same = got == expected
            ok &= same
            say(f"   {'OK ' if same else 'KO '} {label} (obtenu {got!r})")

        # ---- 4. restauration MongoDB -----------------------------------------------------------------
        say("7. restauration MongoDB dans la cible isolée")
        sh(["docker", "cp", str(OUT / "mongo.archive.gz"), f"{MONGO_T}:/tmp/mongo.archive.gz"])
        time.sleep(3)
        sh(["docker", "exec", MONGO_T, "mongorestore", "--quiet", "--archive=/tmp/mongo.archive.gz", "--gzip"])

        js = ("const d=db.getSiblingDB('reloop_catalog');"
              "const h=d.runCommand({dbHash:1,collections:['catalog','counters']});"
              "const o=d.getCollectionInfos({name:'catalog'})[0].options;"
              "print(JSON.stringify({catalog:h.collections.catalog,counters:h.collections.counters,n:d.catalog.countDocuments({}),"
              "idx:d.catalog.getIndexes().map(i=>i.name).sort(),validator:!!o.validator,level:o.validationLevel,"
              "counter:d.counters.findOne({_id:'product_id'}).seq.toString()}))")
        src_m = json.loads(sh(["docker", "compose", "--profile", "core", "exec", "-T", "mongo", "sh", "-c",
                               f"mongosh --quiet -u \"$MONGO_INITDB_ROOT_USERNAME\" -p \"$MONGO_INITDB_ROOT_PASSWORD\" --authenticationDatabase admin --eval \"{js}\""]).stdout)
        dst_m = json.loads(sh(["docker", "exec", MONGO_T, "mongosh", "--quiet", "--eval", js]).stdout)
        say("8. comparaison MongoDB (md5 de collection, index, validateur, compteur)")
        for k in src_m:
            same = src_m[k] == dst_m[k]
            ok &= same
            say(f"   {'OK ' if same else 'KO '} {k}: {src_m[k]}")
    finally:
        for c in (PG_T, MONGO_T):
            sh(["docker", "rm", "-f", c], check=False)
        say("9. cibles jetables supprimées")

    verdict = "RÉUSSIE" if ok else "ÉCHEC"
    say(f"\nRésultat : restauration {verdict}")
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    EVIDENCE.write_text(f"# Sauvegarde / restauration — {STAMP}\n\nCommande : `python scripts/backup_restore_check.py`\n\n```\n" + "\n".join(log) + "\n```\n", encoding="utf-8")
    print(f"compte rendu : {EVIDENCE.relative_to(ROOT)}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
