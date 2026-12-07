"""Les utilisateurs et le realm survivent à un redémarrage de Keycloak (données dans la base PostgreSQL `keycloak`)."""
import subprocess
import time
from pathlib import Path

import httpx

import kc

ROOT = Path(__file__).resolve().parents[3]


def test_users_and_realm_survive_keycloak_restart():
    before = kc.login("reloop-admin-web", "analyst.demo", kc.seed_password())
    subprocess.run(["docker", "compose", "--profile", "core", "restart", "keycloak"], cwd=ROOT, check=True, capture_output=True, timeout=180)
    deadline = time.time() + 150
    while time.time() < deadline:
        try:
            if httpx.get(f"{kc.ISSUER}/.well-known/openid-configuration", timeout=3).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(3)
    after = kc.login("reloop-admin-web", "analyst.demo", kc.seed_password())
    import jwt
    sub = lambda t: jwt.decode(t.access_token, options={"verify_signature": False})["sub"]
    assert sub(before) == sub(after), "même identité (sub) après redémarrage : les utilisateurs sont persistés"
