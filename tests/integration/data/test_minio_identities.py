"""Comptes du lac séparés (chantier 1 de l'audit, point 4) : chaque compte ne fait QUE ce que son rôle exige, sur la pile MinIO réelle.
`product-images` reste isolé des quatre zones. Les objets d'essai (préfixe `_acl_test/`) sont posés et retirés avec le compte root, jamais avec les comptes testés.
Un script d'initialisation dont l'attachement de politique échoue doit s'arrêter (test avec un faux client `mc`, sans toucher à MinIO)."""
import os
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import pytest
from minio import Minio
from minio.error import S3Error

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
import common  # noqa: E402,F401  (charge .env : secrets lus, jamais affichés)

ENDPOINT = f"127.0.0.1:{os.environ.get('MINIO_API_PORT', '19000')}"
LAKE = ("raw", "staging", "curated", "consumption")
ALL = LAKE + ("product-images",)
# compte : (variable d'identifiant, variable de secret, {zone: opérations autorisées parmi get/put/delete})
ACCOUNTS = {
    "spark_pipeline": ("MINIO_SPARK_ACCESS_KEY", "MINIO_SPARK_SECRET_KEY", {z: {"get", "put", "delete"} for z in LAKE}),
    "lake_reporting": ("MINIO_REPORTING_ACCESS_KEY", "MINIO_REPORTING_SECRET_KEY", {"raw": {"get"}, "staging": {"get"}, "curated": {"get"}, "consumption": {"get", "put"}}),
    "lake_maintenance": ("MINIO_MAINTENANCE_ACCESS_KEY", "MINIO_MAINTENANCE_SECRET_KEY", {z: {"get", "put", "delete"} for z in ("staging", "curated", "consumption")}),
    "lake_backup": ("MINIO_LAKE_BACKUP_ACCESS_KEY", "MINIO_LAKE_BACKUP_SECRET_KEY", {z: {"get"} for z in LAKE}),
    "catalog_images": ("MINIO_IMAGES_ACCESS_KEY", "MINIO_IMAGES_SECRET_KEY", {"product-images": {"get", "put", "delete"}}),
    "images_backup": ("MINIO_IMAGES_BACKUP_ACCESS_KEY", "MINIO_IMAGES_BACKUP_SECRET_KEY", {"product-images": {"get"}}),
}


def client(access: str, secret: str) -> Minio:
    return Minio(ENDPOINT, access_key=access, secret_key=secret, secure=False)


@pytest.fixture(scope="module")
def probes():
    """Un objet d'essai par compartiment, posé par root (pour tester la lecture), retiré à la fin."""
    root = client(os.environ.get("MINIO_ROOT_USER", "minio_root"), os.environ["MINIO_ROOT_PASSWORD"])
    names = {b: f"_acl_test/{uuid.uuid4().hex}" for b in ALL}
    import io
    for bucket, name in names.items():
        root.put_object(bucket, name, io.BytesIO(b"essai"), 5)
    yield root, names
    for bucket, name in names.items():
        root.remove_object(bucket, name)


def allowed(op: str, c: Minio, bucket: str, probe: str) -> bool:
    import io
    scratch = f"_acl_test/{uuid.uuid4().hex}"
    try:
        if op == "get":
            c.get_object(bucket, probe).read()
        elif op == "put":
            c.put_object(bucket, scratch, io.BytesIO(b"x"), 1)
        elif op == "delete":
            c.remove_object(bucket, probe)               # retiré seulement si le compte en a le droit : l'objet d'essai est alors recréé par la fixture suivante
        return True
    except S3Error as e:
        assert e.code in ("AccessDenied", "NoSuchKey"), e.code
        return e.code == "NoSuchKey"


@pytest.mark.parametrize("account", sorted(ACCOUNTS))
def test_each_account_does_only_what_its_role_needs(account, probes):
    root, names = probes
    access_var, secret_var, rights = ACCOUNTS[account]
    c = client(os.environ[access_var], os.environ[secret_var])
    import io
    for bucket in ALL:
        for op in ("get", "put", "delete"):
            if op == "delete" and bucket in rights and "delete" in rights[bucket]:
                root.put_object(bucket, names[bucket], io.BytesIO(b"essai"), 5)       # remet l'objet d'essai avant un retrait autorisé
            want = op in rights.get(bucket, set())
            got = allowed(op, c, bucket, names[bucket])
            if op == "delete" and got:
                root.put_object(bucket, names[bucket], io.BytesIO(b"essai"), 5)
            assert got == want, f"{account} {op} sur {bucket} : autorisé={got}, attendu={want}"
    for bucket in ALL:                                            # nettoyage des objets d'écriture éventuels
        for obj in root.list_objects(bucket, prefix="_acl_test/", recursive=True):
            if obj.object_name != names[bucket]:
                root.remove_object(bucket, obj.object_name)


def test_the_init_script_stops_when_a_policy_cannot_be_attached():
    """Faux client `mc` : tout réussit sauf l'attachement de politique. Avant la correction, `|| true` masquait l'échec (code 0)."""
    tmp_path = Path(tempfile.mkdtemp(prefix="reloop-fakemc-"))
    fake = tmp_path / "mc"
    fake.write_text('#!/bin/sh\ncase "$*" in\n  *"policy attach"*) echo "boom: attach failed" >&2; exit 1 ;;\n  *"user info"*) echo "{}" ;;\n  *) exit 0 ;;\nesac\n', encoding="utf-8", newline="\n")
    fake.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}", "MINIO_ROOT_USER": "u", "MINIO_ROOT_PASSWORD": "p"}
    for n in ("SPARK", "REPORTING", "MAINTENANCE", "LAKE_BACKUP", "IMAGES", "IMAGES_BACKUP"):
        env[f"MINIO_{n}_ACCESS_KEY"], env[f"MINIO_{n}_SECRET_KEY"] = f"key_{n.lower()}", "secret-fictif-0123456789"
    r = subprocess.run(["sh", str(ROOT / "Backend" / "data" / "minio" / "init.sh")], env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode != 0 and "n'a pas pu être attachée" in r.stderr, (r.returncode, r.stderr[-300:])


def test_the_init_script_stops_when_a_secret_is_empty():
    tmp_path = Path(tempfile.mkdtemp(prefix="reloop-fakemc-"))
    fake = tmp_path / "mc"
    fake.write_text('#!/bin/sh\ncase "$*" in\n  *"user info"*) echo "reloop-pipeline reloop-lake-reporting reloop-lake-maintenance reloop-lake-backup reloop-product-images reloop-images-backup" ;;\n  *) exit 0 ;;\nesac\n', encoding="utf-8", newline="\n")
    fake.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}", "MINIO_ROOT_USER": "u", "MINIO_ROOT_PASSWORD": "p"}
    for n in ("SPARK", "REPORTING", "MAINTENANCE", "LAKE_BACKUP", "IMAGES", "IMAGES_BACKUP"):
        env[f"MINIO_{n}_ACCESS_KEY"], env[f"MINIO_{n}_SECRET_KEY"] = f"key_{n.lower()}", "" if n == "REPORTING" else "secret-fictif-0123456789"
    r = subprocess.run(["sh", str(ROOT / "Backend" / "data" / "minio" / "init.sh")], env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode != 0 and "secret vide" in r.stderr
