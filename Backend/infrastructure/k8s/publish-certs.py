"""Recopie les certificats produits par gen-certs.sh dans des Secrets Kubernetes : les Pods les reçoivent sur n'importe quel nœud, et le
kubelet met à jour les fichiers montés quand le Secret change. La clé de l'autorité n'est ni montée ici ni publiée.

Droits nécessaires (grpc-certs.yaml) : lire et modifier ces trois Secrets, déjà créés, et rien d'autre."""
import base64
import json
import ssl
import time
import urllib.request
from pathlib import Path

ACCOUNT = Path("/var/run/secrets/kubernetes.io/serviceaccount")
API = "https://kubernetes.default.svc/api/v1/namespaces/reloop/secrets"
TARGETS = (  # le serveur d'abord : la liste de révocation part avant le nouveau certificat d'un client
    ("grpc-server-tls", Path("/server"), ("ca.crt", "server.crt", "server.key", "revoked.crl")),
    ("grpc-repairs-tls", Path("/repairs"), ("ca.crt", "client.crt", "client.key")),
    ("grpc-catalog-tls", Path("/catalog"), ("ca.crt", "client.crt", "client.key")),
)


def read(folder: Path, names: tuple[str, ...]) -> dict[str, str] | None:
    """Les fichiers, seulement s'ils sont tous là et ne bougent plus (jamais une clé neuve avec l'ancien certificat)."""
    def once():
        try:
            return {name: base64.b64encode((folder / name).read_bytes()).decode() for name in names}
        except OSError:
            return None

    first = once()
    time.sleep(1)
    return first if first == once() else None


def publish(secret: str, data: dict[str, str]) -> None:
    request = urllib.request.Request(f"{API}/{secret}", data=json.dumps({"data": data}).encode(), method="PATCH", headers={
        "Authorization": f"Bearer {(ACCOUNT / 'token').read_text()}", "Content-Type": "application/merge-patch+json"})
    with urllib.request.urlopen(request, context=ssl.create_default_context(cafile=str(ACCOUNT / "ca.crt")), timeout=10):
        pass


def main() -> None:
    sent: dict[str, dict[str, str]] = {}
    while True:
        for secret, folder, names in TARGETS:
            data = read(folder, names)
            if data is None or data == sent.get(secret):
                continue
            try:
                publish(secret, data)
                sent[secret] = data
                print(f"secret mis à jour : {secret}", flush=True)
            except OSError as e:
                print(f"secret {secret} non mis à jour : {e}", flush=True)
        if len(sent) == len(TARGETS):
            Path("/tmp/published").touch()
        time.sleep(3)


if __name__ == "__main__":
    main()
