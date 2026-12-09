#!/usr/bin/env python3
"""Déploie ReLoop dans un cluster Kubernetes local à trois nœuds : services applicatifs en double, PostgreSQL, MongoDB, Keycloak, certificats gRPC
et pipeline de données (Kafka, MinIO, relais outbox, Spark).
Kubernetes y sert de REGISTRE DE SERVICES. La pile Compose n'a pas besoin de tourner (elle ne sert qu'à construire les images).

    python scripts/k8s.py up        # cluster kind « reloop », images, secrets, bases, migrations, données de démonstration, services
    python scripts/k8s.py status    # Pods, Services et adresses inscrites derrière chaque nom
    python scripts/k8s.py down      # supprime UNIQUEMENT le cluster « reloop » (et ses données)

Chaque Service Kubernetes porte le même nom que sous Compose (stock-service, catalog-service, postgres…) : le code des services ne change pas.
La passerelle du cluster répond sur http://127.0.0.1:18090, son Keycloak sur http://localhost:18091.

Le kubeconfig créé par kind reste dans .kube/ (jamais versionné) : le contexte kubectl courant du poste n'est pas modifié. Les secrets sont lus
dans .env et envoyés à l'API Kubernetes par l'entrée standard : ils ne sont ni affichés ni écrits ailleurs.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
K8S = ROOT / "Backend" / "infrastructure" / "k8s"
KUBECONFIG = ROOT / ".kube" / "reloop.yaml"
CLUSTER, NAMESPACE, NODE = "reloop", "reloop", "reloop-control-plane"
PUBLIC_URL = "http://localhost:18091"                       # Keycloak DU CLUSTER : émetteur des jetons
HOST_PORTS = {"POSTGRES_PORT": "55433", "MONGO_PORT": "57018", "KEYCLOAK_PORT": "18091", "KEYCLOAK_PUBLIC_URL": PUBLIC_URL}
SERVICES = ["gateway-auth-service", "auth-service", "catalog-service", "stock-service", "payment-service", "orders-service", "repairs-service", "assistant-service", "insights-service", "api-gateway"]
INFRA_IMAGES = ["postgres:16.6", "mongo:7.0.16", "quay.io/keycloak/keycloak:26.8.1", "flyway/flyway:11.3.4", "reloop-insights-migrate:dev"]
DB_JOBS = ["db-bootstrap", "db-migrations", "db-grants"]      # dans cet ordre
PIPELINE_STORES = ["kafka", "minio"]                          # puis leurs topics et zones (pipeline-init), puis les traitements
PIPELINE_WORKERS = ["outbox-relay", "spark-streaming"]
# Tout le pipeline est en un exemplaire sur le plan de contrôle : ses images ne sont chargées que sur ce nœud (Spark pèse 2,6 Go).
PIPELINE_IMAGES = ["apache/kafka:4.3.2", "reloop-minio:2025-10-15", "reloop-outbox-relay:dev", "reloop-spark-streaming:4.0.5"]
SECRET_KEYS = ["POSTGRES_PASSWORD", "PG_ORDERS_OWNER_PASSWORD", "PG_ORDERS_SVC_PASSWORD", "PG_INVENTORY_OWNER_PASSWORD", "PG_INVENTORY_SVC_PASSWORD",
               "PG_PAYMENTS_OWNER_PASSWORD", "PG_PAYMENTS_SVC_PASSWORD", "PG_KEYCLOAK_PASSWORD", "PG_ANALYTICS_OWNER_PASSWORD", "PG_ANALYTICS_WRITER_PASSWORD",
               "PG_INSIGHTS_SVC_PASSWORD", "PG_REPAIRS_OWNER_PASSWORD", "PG_REPAIRS_SVC_PASSWORD", "PG_ASSISTANT_OWNER_PASSWORD", "PG_ASSISTANT_SVC_PASSWORD",
               "MONGO_ROOT_PASSWORD", "MONGO_CATALOG_OWNER_PASSWORD", "MONGO_CATALOG_SVC_PASSWORD",
               "KEYCLOAK_ADMIN_PASSWORD", "KEYCLOAK_ORDERS_CLIENT_SECRET", "KEYCLOAK_REPAIRS_CLIENT_SECRET", "SEED_USER_PASSWORD",
               "MINIO_ROOT_PASSWORD", "MINIO_SPARK_SECRET_KEY", "PSEUDO_KEY"]


def run(command: list[str], input_text: str | None = None, quiet: bool = False) -> str:
    r = subprocess.run(command, input=input_text, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise SystemExit(f"échec : {' '.join(command[:4])}…\n{(r.stderr or r.stdout)[-1500:]}")
    if not quiet and r.stdout.strip():
        print(r.stdout.rstrip())
    return r.stdout


def kubectl(*args: str, input_text: str | None = None, quiet: bool = True) -> str:
    """kubectl DANS le nœud : certains antivirus interceptent le TLS vers le port local de l'API (certificat remplacé, donc refusé).
    La vérification TLS reste active ; seul le chemin change."""
    return run(["docker", "exec", "-i", NODE, "kubectl", "--kubeconfig", "/etc/kubernetes/admin.conf", *args], input_text, quiet)


def apply(document: str | dict) -> None:
    kubectl("apply", "--server-side", "--force-conflicts", "-f", "-", input_text=document if isinstance(document, str) else json.dumps(document))


def dotenv() -> dict[str, str]:
    path = ROOT / ".env"
    if not path.exists():
        raise SystemExit(".env absent : python scripts/setup.py")
    pairs = (line.partition("=") for line in path.read_text(encoding="utf-8").splitlines() if "=" in line and not line.lstrip().startswith("#"))
    return {k.strip(): v.strip() for k, _, v in pairs}


def load_image(image: str, only_node: str | None = None) -> None:
    """kind load, puis import direct dans le nœud quand le magasin d'images de Docker ne permet pas le premier (images multi-plateformes)."""
    target = ["--nodes", only_node] if only_node else []
    if subprocess.run(["kind", "load", "docker-image", image, "--name", CLUSTER, *target], capture_output=True).returncode == 0:
        return
    for node in [only_node] if only_node else run(["kind", "get", "nodes", "--name", CLUSTER], quiet=True).split():
        save = subprocess.Popen(["docker", "save", "--platform", "linux/amd64", image], stdout=subprocess.PIPE)
        imported = subprocess.run(["docker", "exec", "-i", node, "ctr", "--namespace", "k8s.io", "images", "import", "-"], stdin=save.stdout, capture_output=True)
        if save.wait() != 0 or imported.returncode != 0:
            raise SystemExit(f"image non chargée sur {node} : {image}\n{imported.stderr[-800:].decode('utf-8', 'replace')}")


def image_of(service: str) -> str:
    return re.search(r"^\s+image: (\S+)$", (K8S / f"{service}.yaml").read_text(encoding="utf-8"), re.M).group(1)


def config_map(name: str, files: dict[str, Path]) -> None:
    apply({"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": name, "namespace": NAMESPACE},
           "data": {key: path.read_text(encoding="utf-8").replace("\r\n", "\n") for key, path in files.items()}})


def repository_files() -> list[dict]:
    """Les ConfigMap reprennent les fichiers du dépôt (une seule définition avec Compose). Renvoie le plan de montage du thème Keycloak."""
    database = ROOT / "Backend" / "data" / "database"
    config_map("db-bootstrap-sql", {p.name: p for p in (database / "postgres" / "bootstrap").glob("*.sql")})
    config_map("mongo-init-js", {"init-catalog.js": database / "mongodb" / "init-catalog.js"})
    for schema, service in (("orders", "orders-service"), ("inventory", "stock-service"), ("payments", "payment-service")):
        config_map(f"flyway-{schema}-sql", {p.name: p for p in (ROOT / "Backend" / "services" / service / "src" / "main" / "resources" / "db" / "migration").glob("*.sql")})
    config_map("grpc-certs-script", {"gen-certs.sh": ROOT / "Backend" / "infrastructure" / "grpc" / "gen-certs.sh", "publish-certs.py": K8S / "publish-certs.py"})
    minio = ROOT / "Backend" / "data" / "minio"
    config_map("minio-init-files", {"init.sh": minio / "init.sh", "pipeline-policy.json": minio / "pipeline-policy.json"})
    keycloak = ROOT / "Backend" / "infrastructure" / "keycloak"
    config_map("keycloak-realm", {"reloop-realm.json": keycloak / "realm" / "reloop-realm.json"})
    theme = {p.relative_to(keycloak / "theme" / "reloop").as_posix(): p for p in sorted((keycloak / "theme" / "reloop").rglob("*")) if p.is_file()}
    config_map("keycloak-theme", {path.replace("/", "__"): file for path, file in theme.items()})
    return [{"key": path.replace("/", "__"), "path": path} for path in theme]


def manifest(name: str, values: dict[str, str]) -> str:
    text = (K8S / f"{name}.yaml").read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace(f"__{key}__", value)
    return text


def rolled_out(name: str) -> None:
    kubectl("-n", NAMESPACE, "rollout", "status", f"deployment/{name}", "--timeout=600s")
    print(f"prêt : {name}", flush=True)


def load_demo_data(env: dict[str, str]) -> None:
    """Le chargeur de données du dépôt, pointé sur les bases du cluster (relançable : rien n'est écrit deux fois)."""
    r = subprocess.run([sys.executable, str(ROOT / "Backend" / "data" / "database" / "seeds" / "seed.py")], env={**os.environ, **env, **HOST_PORTS},
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise SystemExit(f"chargement des données en échec (lancez ce script avec .venv) :\n{r.stderr[-1500:]}")
    print("données de démonstration chargées", flush=True)


def routes_for_cluster() -> str:
    """Le résolveur de NGINX n'applique pas les domaines de recherche : la table de routage reçoit les noms complets du registre."""
    routes = (ROOT / "Backend" / "gateway" / "routes.conf").read_text(encoding="utf-8")
    return re.sub(r"\b([a-z-]+-service):(\d+);", rf"\1.{NAMESPACE}.svc.cluster.local:\2;", routes)


def up() -> None:
    env = dotenv()
    missing = [k for k in SECRET_KEYS if not env.get(k)]
    if missing:
        raise SystemExit(f"variables absentes du .env : {', '.join(missing)}")
    images = [image_of(s) for s in SERVICES] + INFRA_IMAGES
    absent = [i for i in images + PIPELINE_IMAGES if subprocess.run(["docker", "image", "inspect", i], capture_output=True).returncode != 0]
    if absent:
        raise SystemExit(f"images absentes ({', '.join(absent)}) : docker compose --profile core --profile data build, puis docker pull pour les images publiques")

    KUBECONFIG.parent.mkdir(exist_ok=True)
    if CLUSTER not in run(["kind", "get", "clusters"], quiet=True).split():
        print("création du cluster « reloop »…", flush=True)
        run(["kind", "create", "cluster", "--config", str(K8S / "kind-cluster.yaml"), "--kubeconfig", str(KUBECONFIG), "--wait", "180s"], quiet=True)
    for image, node in [(i, None) for i in images] + [(i, NODE) for i in PIPELINE_IMAGES]:
        print(f"chargement de {image}", flush=True)
        load_image(image, node)

    apply((K8S / "namespace.yaml").read_text(encoding="utf-8"))
    apply({"apiVersion": "v1", "kind": "Secret", "metadata": {"name": "reloop-secrets", "namespace": NAMESPACE},
           "data": {k: base64.b64encode(env[k].encode()).decode() for k in SECRET_KEYS}})
    apply({"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "gateway-routes", "namespace": NAMESPACE}, "data": {"routes.conf": routes_for_cluster()}})
    theme_items = repository_files()
    for name in ("grpc-server-tls", "grpc-repairs-tls", "grpc-catalog-tls"):      # vides : remplis par grpc-certs, jamais écrasés ensuite
        if not kubectl("-n", NAMESPACE, "get", "secret", name, "--ignore-not-found", "-o", "name").strip():
            kubectl("-n", NAMESPACE, "create", "secret", "generic", name)
    dns = kubectl("-n", "kube-system", "get", "service", "kube-dns", "-o", "jsonpath={.spec.clusterIP}").strip()
    values = {"ISSUER": f"{PUBLIC_URL}/realms/reloop", "PUBLIC_URL": PUBLIC_URL, "DNS": dns, "THEME_ITEMS": json.dumps(theme_items),
              "PG_SUPERUSER": env.get("POSTGRES_SUPERUSER") or "postgres", "MONGO_ROOT_USER": env.get("MONGO_ROOT_USER") or "mongo_root",
              "KEYCLOAK_ADMIN_USER": env.get("KEYCLOAK_ADMIN_USER") or "kc_admin",
              "MINIO_ROOT_USER": env.get("MINIO_ROOT_USER") or "minio_root", "MINIO_SPARK_ACCESS_KEY": env.get("MINIO_SPARK_ACCESS_KEY") or "spark_pipeline",
              "PSEUDO_KEY_ID": env.get("PSEUDO_KEY_ID") or "k1"}

    for name in ("postgres", "mongo"):
        apply(manifest(name, values))
        rolled_out(name)
    kubectl("-n", NAMESPACE, "delete", "job", "--all", "--ignore-not-found")      # un Job ne se modifie pas : il est rejoué
    for stage in DB_JOBS:
        apply(manifest(stage, values))
        kubectl("-n", NAMESPACE, "wait", "--for=condition=complete", "job", "--all", "--timeout=420s")
        print(f"terminé : {stage}", flush=True)
    for name in ("keycloak", "grpc-certs"):
        apply(manifest(name, values))
        rolled_out(name)
    load_demo_data(env)

    for name in PIPELINE_STORES:
        apply(manifest(name, values))
        rolled_out(name)
    apply(manifest("pipeline-init", values))
    kubectl("-n", NAMESPACE, "wait", "--for=condition=complete", "job/kafka-init", "job/minio-init", "--timeout=420s")
    print("terminé : topics Kafka et zones du lac", flush=True)
    for name in PIPELINE_WORKERS:
        apply(manifest(name, values))
    kubectl("-n", NAMESPACE, "rollout", "restart", *(f"deployment/{w}" for w in PIPELINE_WORKERS))
    for name in PIPELINE_WORKERS:
        rolled_out(name)

    for service in SERVICES:
        apply(manifest(service, values))
    kubectl("-n", NAMESPACE, "rollout", "restart", *(f"deployment/{s}" for s in SERVICES))      # même étiquette d'image après une reconstruction
    for service in SERVICES:
        rolled_out(service)
    status()


def status() -> None:
    kubectl("-n", NAMESPACE, "get", "pods", "-o", "wide", quiet=False)
    kubectl("-n", NAMESPACE, "get", "persistentvolumeclaims", quiet=False)
    kubectl("-n", NAMESPACE, "get", "services", quiet=False)
    kubectl("-n", NAMESPACE, "get", "endpointslices", quiet=False)


def down() -> None:
    run(["kind", "delete", "cluster", "--name", CLUSTER, "--kubeconfig", str(KUBECONFIG)], quiet=True)
    print("cluster « reloop » supprimé")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["up", "status", "down"])
    {"up": up, "status": status, "down": down}[parser.parse_args().command]()
