#!/usr/bin/env python3
"""Déploie les services applicatifs ReLoop dans un cluster Kubernetes local : Kubernetes y sert de REGISTRE DE SERVICES.

    python scripts/k8s.py up        # cluster kind « reloop », images, secrets, manifestes, attente des Pods prêts
    python scripts/k8s.py status    # Services, Pods et adresses inscrites derrière chaque nom
    python scripts/k8s.py down      # supprime UNIQUEMENT le cluster « reloop »

Chaque Service Kubernetes porte le même nom que sous Compose (stock-service, catalog-service…) : le code des services ne change pas.
Les bases et Keycloak restent dans Compose (`docker compose --profile core up -d` d'abord) et sont inscrits dans le registre par des
Services sans sélecteur (EndpointSlice vers leur adresse). La passerelle du cluster répond sur http://127.0.0.1:18090.

Le kubeconfig créé par kind reste dans .kube/ (jamais versionné) : le contexte kubectl courant du poste n'est pas modifié. Les secrets sont lus
dans .env et envoyés à l'API Kubernetes par l'entrée standard : ils ne sont ni affichés ni écrits ailleurs.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
K8S = ROOT / "Backend" / "infrastructure" / "k8s"
KUBECONFIG = ROOT / ".kube" / "reloop.yaml"
CLUSTER, NAMESPACE, NODE, NETWORK = "reloop", "reloop", "reloop-control-plane", "reloop-market_default"
SERVICES = ["gateway-auth-service", "auth-service", "catalog-service", "stock-service", "payment-service", "orders-service", "repairs-service", "assistant-service", "api-gateway"]
EXTERNAL = {"postgres": 5432, "mongo": 27017, "keycloak": 8080}     # restent sous Compose
SECRET_KEYS = ["PG_INVENTORY_SVC_PASSWORD", "PG_ORDERS_SVC_PASSWORD", "PG_PAYMENTS_SVC_PASSWORD", "PG_REPAIRS_SVC_PASSWORD", "PG_ASSISTANT_SVC_PASSWORD",
               "MONGO_CATALOG_SVC_PASSWORD", "KEYCLOAK_ORDERS_CLIENT_SECRET", "KEYCLOAK_REPAIRS_CLIENT_SECRET"]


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


def image_of(service: str) -> str:
    return re.search(r"^\s+image: (\S+)$", (K8S / f"{service}.yaml").read_text(encoding="utf-8"), re.M).group(1)


def container_address(service: str) -> str:
    out = run(["docker", "inspect", f"reloop-market-{service}-1", "--format", "{{json .NetworkSettings.Networks}}"], quiet=True)
    return json.loads(out)[NETWORK]["IPAddress"]


def grpc_certificates() -> None:
    """Copie dans le cluster les certificats générés par Compose (volumes Docker) : par l'entrée standard, rien n'est écrit sur le poste."""
    def read(volume: str, name: str) -> str:
        return run(["docker", "run", "--rm", "--network", "none", "--entrypoint", "cat", "-v", f"reloop-market_{volume}:/v:ro", "postgres:16.6", f"/v/{name}"], quiet=True)

    apply({"apiVersion": "v1", "kind": "Secret", "metadata": {"name": "grpc-server-tls", "namespace": NAMESPACE},
           "stringData": {name: read("grpc-server-tls", name) for name in ("server.crt", "server.key")}})
    apply({"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "grpc-ca", "namespace": NAMESPACE}, "data": {"ca.crt": read("grpc-ca", "ca.crt")}})


def routes_for_cluster() -> str:
    """Le résolveur de NGINX n'applique pas les domaines de recherche : la table de routage reçoit les noms complets du registre."""
    routes = (ROOT / "Backend" / "gateway" / "routes.conf").read_text(encoding="utf-8")
    return re.sub(r"\b([a-z-]+-service):(\d+);", rf"\1.{NAMESPACE}.svc.cluster.local:\2;", routes)


def up() -> None:
    env = dotenv()
    missing = [k for k in SECRET_KEYS if not env.get(k)]
    if missing:
        raise SystemExit(f"variables absentes du .env : {', '.join(missing)}")
    images = [image_of(s) for s in SERVICES]
    absent = [i for i in images if subprocess.run(["docker", "image", "inspect", i], capture_output=True).returncode != 0]
    if absent:
        raise SystemExit(f"images absentes ({', '.join(absent)}) : docker compose --profile core build")

    KUBECONFIG.parent.mkdir(exist_ok=True)
    if CLUSTER not in run(["kind", "get", "clusters"], quiet=True).split():
        print("création du cluster « reloop »…", flush=True)
        run(["kind", "create", "cluster", "--config", str(K8S / "kind-cluster.yaml"), "--kubeconfig", str(KUBECONFIG), "--wait", "180s"], quiet=True)
    if NETWORK not in run(["docker", "inspect", NODE, "--format", "{{json .NetworkSettings.Networks}}"], quiet=True):
        run(["docker", "network", "connect", NETWORK, NODE], quiet=True)   # les Pods atteignent les bases et Keycloak de Compose
    for image in images:
        print(f"chargement de {image}", flush=True)
        run(["kind", "load", "docker-image", image, "--name", CLUSTER], quiet=True)

    apply((K8S / "namespace.yaml").read_text(encoding="utf-8"))
    apply({"apiVersion": "v1", "kind": "Secret", "metadata": {"name": "reloop-secrets", "namespace": NAMESPACE},
           "data": {k: base64.b64encode(env[k].encode()).decode() for k in SECRET_KEYS}})
    apply({"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "gateway-routes", "namespace": NAMESPACE}, "data": {"routes.conf": routes_for_cluster()}})
    grpc_certificates()
    for name, port in EXTERNAL.items():
        apply({"apiVersion": "v1", "kind": "Service", "metadata": {"name": name, "namespace": NAMESPACE}, "spec": {"ports": [{"name": "tcp", "port": port}]}})
        apply({"apiVersion": "discovery.k8s.io/v1", "kind": "EndpointSlice", "addressType": "IPv4",
               "metadata": {"name": f"{name}-compose", "namespace": NAMESPACE, "labels": {"kubernetes.io/service-name": name}},
               "ports": [{"name": "tcp", "port": port}], "endpoints": [{"addresses": [container_address(name)]}]})

    dns = kubectl("-n", "kube-system", "get", "service", "kube-dns", "-o", "jsonpath={.spec.clusterIP}").strip()
    public_url = env.get("KEYCLOAK_PUBLIC_URL") or "http://localhost:18080"
    issuer = f"{public_url}/realms/reloop"
    for service in SERVICES:
        apply((K8S / f"{service}.yaml").read_text(encoding="utf-8").replace("__ISSUER__", issuer).replace("__PUBLIC_URL__", public_url).replace("__DNS__", dns))
    kubectl("-n", NAMESPACE, "rollout", "restart", "deployment")          # même étiquette d'image après une reconstruction
    for service in SERVICES:
        kubectl("-n", NAMESPACE, "rollout", "status", f"deployment/{service}", "--timeout=420s")
        print(f"prêt : {service}", flush=True)
    status()


def status() -> None:
    kubectl("-n", NAMESPACE, "get", "pods", "-o", "wide", quiet=False)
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
