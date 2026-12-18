#!/usr/bin/env python3
"""Sauvegarde COMPLÈTE de la plateforme de données puis restauration dans une cible ISOLÉE, avec mesure du RPO et du RTO (chantier 3 de l'audit).

Contenu sauvegardé : PostgreSQL (reloop : analytics, rapports et leurs fichiers, offsets ; keycloak : comptes), MongoDB (catalogue), MinIO (zones raw, staging, curated, consumption : fichiers
Parquet, `_delta_log`, checkpoints ; compartiment `product-images` : médias), et un MANIFESTE (empreintes SHA-256 de chaque fichier, version de chaque table Delta, offsets Kafka ingérés et traités,
comptes de lignes, version du code). Les SECRETS (.env, mots de passe de rôles) ne sont PAS dans la sauvegarde : circuit séparé (scripts/backup_secrets.ps1).

Capture cohérente : le flux Spark est ARRÊTÉ proprement pendant la copie des zones Delta (une copie d'une table Delta en cours d'écriture n'est pas une restauration validée), puis relancé : il reprend à son
checkpoint. La durée de la pause est mesurée et publiée. Comptes S3 de lecture seule (`lake_backup`, `images_backup`).

Restauration : conteneurs JETABLES sur un réseau Docker dédié, volumes anonymes détruits à la fin ; les volumes de travail ne sont jamais touchés. Vérifications : empreintes des fichiers, lignes PostgreSQL,
tables Delta lisibles à la version du manifeste, checkpoints présents, offsets, rapports hebdomadaires et leurs fichiers, médias référencés par MongoDB, crédits et licences des images.

    .venv/Scripts/python scripts/lake_backup_restore.py                    # sauvegarde + restauration de contrôle
    .venv/Scripts/python scripts/lake_backup_restore.py --keep             # garde le dossier de sauvegarde (par défaut : oui) ; --offsite-dir D:\\copie pour une copie vérifiée

Honnêteté : la copie « hors hôte » est une copie dans un AUTRE dossier (autre disque ou dossier synchronisé) ; un vrai stockage distant et sa réplication sont une décision d'exploitation (docs/lac-durabilite.md).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
import backup_restore_check as B  # noqa: E402  (sh, psql, wait_pg : mêmes conventions que la sauvegarde PostgreSQL + MongoDB existante)
from common import env  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

STAMP = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
LAKE = ("raw", "staging", "curated", "consumption")
IMAGES = "product-images"
DELTA_TABLES = [("raw", "events"), ("staging", "events_valid"), ("staging", "quarantine"), ("curated", "events"), ("consumption", "sales_by_minute"), ("consumption", "payments_by_minute"),
                ("consumption", "stock_levels"), ("consumption", "alerts"), ("consumption", "orders_by_day"), ("consumption", "weekly_revenue"), ("consumption", "weekly_revenue_daily")]
CHECK_TABLES = ["analytics.weekly_revenue_reports", "analytics.weekly_report_files", "analytics.ingest_offsets", "analytics.curated_progress", "analytics.stock_snapshot_meta",
                "orders.orders", "orders.customers", "inventory.stock", "payments.payments"]
lines: list[str] = []


def say(msg: str) -> None:
    print(msg, flush=True)
    lines.append(msg)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_hashes(root: Path) -> dict[str, tuple[int, str]]:
    return {p.relative_to(root).as_posix(): (p.stat().st_size, sha256_of(p)) for p in sorted(root.rglob("*")) if p.is_file() and p.name != "manifest.json"}


def storage(access: str, secret: str, endpoint: str) -> dict:
    return {"AWS_ENDPOINT_URL": endpoint, "AWS_ACCESS_KEY_ID": access, "AWS_SECRET_ACCESS_KEY": secret, "AWS_REGION": "us-east-1", "AWS_ALLOW_HTTP": "true", "AWS_S3_ALLOW_UNSAFE_RENAME": "true"}


def minio_image() -> str:
    return B.sh(["docker", "inspect", "reloop-market-minio-1", "--format", "{{.Config.Image}}"]).stdout.decode().strip()


def mc(network: str, mounts: list[str], script: str, extra_env: dict[str, str]) -> None:
    args = ["docker", "run", "--rm", "--network", network, "--entrypoint", "sh"]
    for m in mounts:
        args += ["-v", m]
    for k, v in extra_env.items():
        args += ["-e", f"{k}={v}"]
    B.sh([*args, minio_image(), "-c", script])


def delta_state(endpoint: str, access: str, secret: str) -> dict:
    from deltalake import DeltaTable
    out = {}
    for bucket, name in DELTA_TABLES:
        try:
            dt_ = DeltaTable(f"s3://{bucket}/{name}", storage_options=storage(access, secret, endpoint))
            out[f"{bucket}/{name}"] = {"version": dt_.version(), "rows": dt_.to_pyarrow_table(columns=[dt_.schema().fields[0].name]).num_rows}
        except Exception as e:  # noqa: BLE001
            out[f"{bucket}/{name}"] = {"absent": type(e).__name__}
    return out


def fingerprint(container: str | None, tables: list[str]) -> dict[str, str]:
    res = {}
    for t in tables:
        sql = f"SELECT count(*) || ':' || COALESCE(md5(string_agg(x::text, '|' ORDER BY x::text)), '-') FROM {t} x"
        res[t] = B.psql(container or "", sql, "reloop", None if container else "postgres")
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "backups"), help="dossier racine des sauvegardes (ignoré par git)")
    ap.add_argument("--offsite-dir", default=None, help="copie vérifiée de la sauvegarde dans un autre dossier (autre disque, dossier synchronisé)")
    ap.add_argument("--no-pause", action="store_true", help="NE PAS arrêter le flux Spark : la copie des tables Delta n'est alors PAS une capture cohérente (déconseillé)")
    ap.add_argument("--skip-restore", action="store_true")
    a = ap.parse_args()
    out = Path(a.out) / f"lake-{STAMP}"
    (out / "postgres").mkdir(parents=True, exist_ok=True)
    (out / "sensitive").mkdir(exist_ok=True)
    started = time.time()
    ok = True
    manifest: dict = {"created_at": dt.datetime.now(dt.timezone.utc).isoformat(), "git": B.sh(["git", "rev-parse", "HEAD"]).stdout.decode().strip(), "components": {}}
    network = "reloop-market_default"

    # ---- 1. sauvegarde ------------------------------------------------------------------------------------------------------------------------
    paused_at = resumed_at = None
    streaming_was_running = B.sh(["docker", "inspect", "-f", "{{.State.Running}}", "reloop-market-spark-streaming-1"], check=False).stdout.decode().strip() == "true"
    try:
        if streaming_was_running and not a.no_pause:
            say("1. arrêt propre du flux Spark (capture cohérente des tables Delta)")
            B.sh(["docker", "compose", "--profile", "core", "--profile", "data", "stop", "-t", "60", "spark-streaming"])
            paused_at = time.time()
        say("2. PostgreSQL : bases reloop et keycloak (rôles SANS mots de passe) ; keycloak dans sensitive/ (comptes)")
        (out / "postgres" / "globals.sql").write_bytes(B.compose_exec("postgres", "pg_dumpall", "-U", "postgres", "--globals-only", "--no-role-passwords").stdout)
        (out / "postgres" / "reloop.dump").write_bytes(B.compose_exec("postgres", "pg_dump", "-U", "postgres", "-Fc", "--create", "reloop").stdout)
        (out / "sensitive" / "keycloak.dump").write_bytes(B.compose_exec("postgres", "pg_dump", "-U", "postgres", "-Fc", "--create", "keycloak").stdout)
        say("3. MongoDB : catalogue")
        (out / "mongo.archive.gz").write_bytes(B.compose_exec("mongo", "sh", "-c", 'mongodump --quiet --archive --gzip -u "$MONGO_INITDB_ROOT_USERNAME" -p "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin --db reloop_catalog').stdout)
        say("4. MinIO : zones du lac (Parquet, _delta_log, checkpoints) avec le compte lecture seule `lake_backup`")
        (out / "minio").mkdir(exist_ok=True)
        mc(network, [f"{out / 'minio'}:/backup"], "mc alias set src http://minio:9000 \"$K\" \"$S\" >/dev/null && for b in raw staging curated consumption; do mc mirror --quiet src/$b /backup/$b; done",
           {"K": env("MINIO_LAKE_BACKUP_ACCESS_KEY"), "S": env("MINIO_LAKE_BACKUP_SECRET_KEY")})
        say("5. MinIO : médias `product-images` avec le compte lecture seule `images_backup`")
        (out / "images").mkdir(exist_ok=True)
        mc(network, [f"{out / 'images'}:/backup"], "mc alias set src http://minio:9000 \"$K\" \"$S\" >/dev/null && mc mirror --quiet src/product-images /backup/product-images",
           {"K": env("MINIO_IMAGES_BACKUP_ACCESS_KEY"), "S": env("MINIO_IMAGES_BACKUP_SECRET_KEY")})
        say("6. état à la capture : versions Delta, offsets, comptes de lignes")
        endpoint = f"http://127.0.0.1:{os.environ.get('MINIO_API_PORT', '19000')}"
        manifest["delta"] = delta_state(endpoint, env("MINIO_LAKE_BACKUP_ACCESS_KEY"), env("MINIO_LAKE_BACKUP_SECRET_KEY"))
        manifest["postgres_fingerprints"] = fingerprint(None, CHECK_TABLES)
        manifest["offsets"] = {"ingest": B.psql("", "SELECT json_agg(json_build_object('t',topic,'p',partition_id,'n',next_offset) ORDER BY topic, partition_id) FROM analytics.ingest_offsets", "reloop", "postgres"),
                               "curated_progress": B.psql("", "SELECT json_agg(json_build_object('t',topic,'p',partition_id,'n',next_offset) ORDER BY topic, partition_id) FROM analytics.curated_progress", "reloop", "postgres")}
    finally:
        if paused_at is not None:
            B.sh(["docker", "compose", "--profile", "core", "--profile", "data", "start", "spark-streaming"], check=False)
            resumed_at = time.time()
    manifest["capture"] = {"streaming_paused_seconds": round(resumed_at - paused_at, 1) if paused_at else None, "consistent": paused_at is not None}
    manifest["backup_seconds"] = round(time.time() - started, 1)
    manifest["files"] = {k: {"bytes": s, "sha256": h} for k, (s, h) in tree_hashes(out).items()}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    total = sum(v["bytes"] for v in manifest["files"].values())
    say(f"   sauvegarde : {len(manifest['files'])} fichiers, {total / 1e6:.1f} Mo en {manifest['backup_seconds']} s ; pause du flux : {manifest['capture']['streaming_paused_seconds']} s ; dossier {out}")

    if a.offsite_dir:
        dest = Path(a.offsite_dir) / out.name
        shutil.copytree(out, dest)
        bad = [k for k, (s, h) in tree_hashes(dest).items() if manifest["files"].get(k, {}).get("sha256") != h]
        ok &= not bad
        say(f"7. copie hors du dossier de travail : {dest} — empreintes {'identiques' if not bad else 'DIFFÉRENTES : ' + str(bad[:3])}")

    if a.skip_restore:
        return 0 if ok else 1

    # ---- 2. restauration isolée ----------------------------------------------------------------------------------------------------------------
    restore_started = time.time()
    net = f"reloop-restore-{STAMP.lower()}"
    names = {"pg": f"{net}-pg", "mongo": f"{net}-mongo", "minio": f"{net}-minio"}
    root_user, root_pw = "restore_root", secrets.token_urlsafe(18)
    try:
        say("8. restauration : réseau et conteneurs jetables (volumes anonymes détruits à la fin)")
        B.sh(["docker", "network", "create", net])
        B.sh(["docker", "run", "-d", "--rm", "--network", net, "--name", names["pg"], "-e", f"POSTGRES_PASSWORD={secrets.token_urlsafe(12)}", B.PG_IMAGE])
        B.sh(["docker", "run", "-d", "--rm", "--network", net, "--name", names["mongo"], B.MONGO_IMAGE])
        B.sh(["docker", "run", "-d", "--rm", "--network", net, "--name", names["minio"], "-p", "127.0.0.1::9000", "-e", f"MINIO_ROOT_USER={root_user}", "-e", f"MINIO_ROOT_PASSWORD={root_pw}",
              "--entrypoint", "minio", minio_image(), "server", "/data"])
        B.wait_pg(names["pg"])
        time.sleep(4)
        glob = "\n".join(l for l in (out / "postgres" / "globals.sql").read_text(encoding="utf-8").splitlines() if "ROLE postgres" not in l)
        B.sh(["docker", "exec", "-i", names["pg"], "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-q"], input_=glob.encode())
        for rel in ("postgres/reloop.dump", "sensitive/keycloak.dump"):
            B.sh(["docker", "cp", str(out / rel), f"{names['pg']}:/tmp/{Path(rel).name}"])
            B.sh(["docker", "exec", names["pg"], "pg_restore", "-U", "postgres", "--create", "-d", "postgres", "--exit-on-error", f"/tmp/{Path(rel).name}"])
        B.sh(["docker", "cp", str(out / "mongo.archive.gz"), f"{names['mongo']}:/tmp/m.gz"])
        B.sh(["docker", "exec", names["mongo"], "mongorestore", "--quiet", "--archive=/tmp/m.gz", "--gzip"])
        port = B.sh(["docker", "port", names["minio"], "9000/tcp"]).stdout.decode().strip().splitlines()[0].rsplit(":", 1)[1]
        mc(net, [f"{out / 'minio'}:/b/lake:ro", f"{out / 'images'}:/b/img:ro"],
           f"mc alias set dst http://{names['minio']}:9000 \"$K\" \"$S\" >/dev/null && for b in raw staging curated consumption; do mc mb --ignore-existing dst/$b >/dev/null; mc mirror --quiet /b/lake/$b dst/$b; done; "
           "mc mb --ignore-existing dst/product-images >/dev/null; mc mirror --quiet /b/img/product-images dst/product-images", {"K": root_user, "S": root_pw})
        rto = round(time.time() - restore_started, 1)
        say(f"   restauration terminée en {rto} s (RTO mesuré de ce jeu de données)")

        say("9. vérifications")
        def check(label: str, good: bool, detail: str = "") -> None:
            nonlocal ok
            ok &= good
            say(f"   {'OK ' if good else 'KO '} {label}{(' — ' + detail) if detail else ''}")
        # 9a. empreintes de fichiers de la sauvegarde
        again = {k: h for k, (s, h) in tree_hashes(out).items()}
        check("empreintes SHA-256 de tous les fichiers de la sauvegarde inchangées", all(manifest["files"][k]["sha256"] == h for k, h in again.items()) and set(again) == set(manifest["files"]), f"{len(again)} fichiers")
        # 9b. PostgreSQL
        restored = fingerprint(names["pg"], CHECK_TABLES)
        for t in CHECK_TABLES:
            check(f"PostgreSQL {t}", restored[t] == manifest["postgres_fingerprints"][t], restored[t].split(":")[0] + " lignes")
        offs = {"ingest": B.psql(names["pg"], "SELECT json_agg(json_build_object('t',topic,'p',partition_id,'n',next_offset) ORDER BY topic, partition_id) FROM analytics.ingest_offsets", "reloop"),
                "curated_progress": B.psql(names["pg"], "SELECT json_agg(json_build_object('t',topic,'p',partition_id,'n',next_offset) ORDER BY topic, partition_id) FROM analytics.curated_progress", "reloop")}
        check("offsets Kafka ingérés et front de traitement restaurés à l'identique", offs == manifest["offsets"])
        files_ok = B.psql(names["pg"], "SELECT count(*) FROM analytics.weekly_report_files f JOIN analytics.weekly_revenue_reports r ON r.id = f.report_id WHERE length(f.content) = f.size_bytes", "reloop")
        total_files = B.psql(names["pg"], "SELECT count(*) FROM analytics.weekly_report_files", "reloop")
        check("fichiers d'export des rapports hebdomadaires intacts (taille cohérente)", files_ok == total_files, f"{total_files} fichiers")
        # 9c. Delta
        restored_delta = delta_state(f"http://127.0.0.1:{port}", root_user, root_pw)
        for name, st in manifest["delta"].items():
            check(f"Delta {name} lisible à la version du manifeste", restored_delta.get(name) == st, str(st))
        from deltalake import DeltaTable
        for zone, ck in (("raw", "_checkpoints/raw_events"), ("staging", "_checkpoints/process"), ("consumption", "_checkpoints/windows"), ("consumption", "_checkpoints/stock")):
            n = int(B.sh(["docker", "run", "--rm", "--network", net, "--entrypoint", "sh", minio_image(), "-c",
                          f"mc alias set d http://{names['minio']}:9000 {root_user} {root_pw} >/dev/null && mc ls --recursive d/{zone}/{ck} | wc -l"]).stdout.decode().strip() or 0)
            check(f"point de reprise (checkpoint) {zone}/{ck} présent", n > 0, f"{n} fichiers")
        # 9d. médias et MongoDB
        js = "JSON.stringify(db.getSiblingDB('reloop_catalog').catalog.aggregate([{$unwind:'$images'},{$group:{_id:null,n:{$sum:1},keys:{$push:'$images.key'}}}]).toArray())"
        refs = json.loads(B.sh(["docker", "exec", names["mongo"], "mongosh", "--quiet", "--eval", js]).stdout.decode() or "[]")
        keys = set((refs[0]["keys"] if refs else []))
        listing = B.sh(["docker", "run", "--rm", "--network", net, "--entrypoint", "sh", minio_image(), "-c",
                        f"mc alias set d http://{names['minio']}:9000 {root_user} {root_pw} >/dev/null && mc ls --recursive d/product-images"]).stdout.decode()
        missing = [k for k in keys if k and k.split('/')[-1] not in listing]
        check("tous les médias référencés par MongoDB existent dans la copie restaurée", not missing, f"{len(keys)} références, {len(missing)} absentes")
        lib = B.sh(["docker", "exec", names["mongo"], "mongosh", "--quiet", "--eval",
                    "JSON.stringify(db.getSiblingDB('reloop_catalog').getCollectionNames().includes('image_library') ? db.getSiblingDB('reloop_catalog').image_library.countDocuments({$or:[{credit:{$in:[null,'']}},{license:{$in:[null,'']}}]}) : -1)"]).stdout.decode().strip()
        check("crédits et licences des images de la bibliothèque conservés", lib in ("0", "-1"), f"images sans crédit ou licence : {lib} (-1 = collection absente)")
        manifest["restore"] = {"rto_seconds": rto, "ok": ok}
    except Exception as e:  # noqa: BLE001
        ok = False
        say(f"   KO restauration interrompue : {type(e).__name__}: {str(e)[:300]}")
    finally:
        for n in names.values():
            B.sh(["docker", "rm", "-f", n], check=False)
        B.sh(["docker", "network", "rm", net], check=False)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    report = ROOT / "docs" / "evidence" / f"lake-backup-restore-{STAMP}.md"
    report.write_text("# Sauvegarde et restauration isolée du lac (exécution réelle)\n\n" + "\n".join(f"- {l.strip()}" for l in lines) + f"\n\nRésultat global : **{'réussi' if ok else 'ÉCHEC'}**. Dossier : `{out}` (ignoré par git).\n", encoding="utf-8")
    say(f"compte rendu : {report}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
