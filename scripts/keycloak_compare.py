#!/usr/bin/env python3
"""Compare la configuration ACTIVE du realm `reloop` (lue par l'API d'administration de Keycloak) à la configuration VERSIONNÉE (Backend/infrastructure/keycloak/realm/reloop-realm.json).

    .venv/Scripts/python scripts/keycloak_compare.py [--out docs/evidence/validation-20261123/30-keycloak-comparaison.json]

Lecture seule : aucune modification de Keycloak. Les secrets (mots de passe, secrets de client) ne sont jamais lus ni écrits ; seules leur PRÉSENCE et les paramètres de sécurité sont comparés.
Compare : réglages du realm (durées de jeton, SSL, inscription), rôles du realm, clients (type, flux autorisés, PKCE, redirections, origines, portées), mappers (audience, rôles), utilisateurs et leurs rôles.
Code retour 0 si aucune différence de sécurité, 1 sinon.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
from common import env  # noqa: E402

import os  # noqa: E402

BASE = f"http://127.0.0.1:{os.environ.get('KEYCLOAK_PORT', '18080')}"
VERSIONED = ROOT / "Backend" / "infrastructure" / "keycloak" / "realm" / "reloop-realm.json"
REALM_KEYS = ["enabled", "sslRequired", "registrationAllowed", "loginWithEmailAllowed", "duplicateEmailsAllowed", "resetPasswordAllowed", "editUsernameAllowed", "bruteForceProtected",
              "accessTokenLifespan", "ssoSessionIdleTimeout", "ssoSessionMaxLifespan", "accessTokenLifespanForImplicitFlow", "offlineSessionIdleTimeout", "revokeRefreshToken",
              "refreshTokenMaxReuse", "loginTheme", "accountTheme", "eventsEnabled", "adminEventsEnabled"]
BUILTIN_CLIENTS = {"account", "account-console", "admin-cli", "broker", "realm-management", "security-admin-console"}
CLIENT_KEYS = ["enabled", "publicClient", "standardFlowEnabled", "directAccessGrantsEnabled", "serviceAccountsEnabled", "implicitFlowEnabled", "bearerOnly", "fullScopeAllowed",
               "redirectUris", "webOrigins", "defaultClientScopes", "optionalClientScopes", "protocol"]
ATTR_KEYS = ["pkce.code.challenge.method", "access.token.lifespan", "post.logout.redirect.uris"]


def get(path: str, token: str):
    req = urllib.request.Request(f"{BASE}{path}", headers={"Authorization": f"Bearer {token}"})
    return json.load(urllib.request.urlopen(req, timeout=30))


def token() -> str:
    body = urllib.parse.urlencode({"grant_type": "password", "client_id": "admin-cli", "username": env("KEYCLOAK_ADMIN_USER"), "password": env("KEYCLOAK_ADMIN_PASSWORD")}).encode()
    return json.load(urllib.request.urlopen(urllib.request.Request(f"{BASE}/realms/master/protocol/openid-connect/token", data=body), timeout=30))["access_token"]


def norm(v):
    return sorted(v) if isinstance(v, list) else v


def mapper_view(c: dict) -> dict:
    out = {}
    for m in c.get("protocolMappers") or []:
        cfg = m.get("config", {})
        out[m["name"]] = {"protocolMapper": m.get("protocolMapper"), **{k: cfg.get(k) for k in ("included.client.audience", "included.custom.audience", "claim.name", "access.token.claim", "id.token.claim", "multivalued", "user.attribute", "introspection.token.claim") if k in cfg}}
    return out


def client_view(c: dict) -> dict:
    v = {k: norm(c.get(k)) for k in CLIENT_KEYS}
    v["attributes"] = {k: (c.get("attributes") or {}).get(k) for k in ATTR_KEYS if (c.get("attributes") or {}).get(k) is not None}
    v["mappers"] = mapper_view(c)
    v["has_secret_configured"] = bool(c.get("secret")) or c.get("publicClient") is True or c.get("bearerOnly") is True        # présence seulement, jamais la valeur
    return v


def diff(path: str, a, b, out: list, defaults: list | None = None) -> None:
    """Divergence = le fichier versionné FIXE une valeur et l'instance active en a une autre. Une clé absente (ou nulle) du fichier = valeur par défaut de Keycloak : listée à part."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or a[k] is None:
                if defaults is not None and b.get(k) is not None:
                    defaults.append({"chemin": f"{path}.{k}", "valeur_active": b[k]})
            elif k not in b:
                out.append({"chemin": f"{path}.{k}", "versionné": a[k], "actif": "(absent)"})
            else:
                diff(f"{path}.{k}", a[k], b[k], out, defaults)
    elif a != b:
        out.append({"chemin": path, "versionné": a, "actif": b})


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "docs" / "evidence" / "validation-20261123" / "30-keycloak-comparaison.json"))
    a = ap.parse_args()
    tok = token()
    ver = json.loads(VERSIONED.read_text(encoding="utf-8"))
    act = get("/admin/realms/reloop", tok)
    act_clients = {c["clientId"]: get(f"/admin/realms/reloop/clients/{c['id']}", tok) for c in get("/admin/realms/reloop/clients?max=200", tok) if c["clientId"] not in BUILTIN_CLIENTS}
    act_roles = sorted(r["name"] for r in get("/admin/realms/reloop/roles?max=200", tok))
    ver_roles = sorted(r["name"] for r in ver.get("roles", {}).get("realm", []))
    custom = lambda names: [n for n in names if n not in ("default-roles-reloop", "offline_access", "uma_authorization")]  # noqa: E731
    users = {}
    for u in get("/admin/realms/reloop/users?max=500", tok):
        roles = [r["name"] for r in get(f"/admin/realms/reloop/users/{u['id']}/role-mappings/realm", tok)]
        users[u["username"]] = {"enabled": u.get("enabled"), "roles": sorted(custom(roles)), "emailVerified": u.get("emailVerified"), "requiredActions": sorted(u.get("requiredActions") or [])}
    ver_users = {u["username"]: {"enabled": u.get("enabled"), "roles": sorted(custom(u.get("realmRoles") or [])), "emailVerified": u.get("emailVerified"),
                                 "requiredActions": sorted(u.get("requiredActions") or [])} for u in ver.get("users", [])}
    for cid, c in act_clients.items():                    # les comptes de service ne figurent pas dans /users : lus via leur client
        if c.get("serviceAccountsEnabled"):
            su = get(f"/admin/realms/reloop/clients/{c['id']}/service-account-user", tok)
            roles = [r["name"] for r in get(f"/admin/realms/reloop/users/{su['id']}/role-mappings/realm", tok)]
            users[su["username"]] = {"enabled": su.get("enabled"), "roles": sorted(custom(roles)), "emailVerified": su.get("emailVerified"), "requiredActions": sorted(su.get("requiredActions") or [])}
    # on ne compare les utilisateurs actifs qu'à ceux du fichier versionné ; les comptes créés localement par l'application (inscriptions) sont listés à part
    local_only = sorted(set(users) - set(ver_users))
    diffs: list[dict] = []
    defaults: list[dict] = []
    diff("realm", {k: norm(ver.get(k)) for k in REALM_KEYS}, {k: norm(act.get(k)) for k in REALM_KEYS}, diffs, defaults)
    diff("roles", custom(ver_roles), custom(act_roles), diffs)
    ver_clients = {c["clientId"]: c for c in ver.get("clients", [])}
    diff("clients.presence", sorted(ver_clients), sorted(act_clients), diffs)
    for cid in sorted(set(ver_clients) & set(act_clients)):
        diff(f"clients.{cid}", client_view(ver_clients[cid]), client_view(act_clients[cid]), diffs, defaults)
    for uname in sorted(set(ver_users) & set(users)):
        diff(f"users.{uname}", ver_users[uname], users[uname], diffs, defaults)
    diff("users.presence", sorted(ver_users), sorted(set(users) & set(ver_users)), diffs)
    local_detail = {u: users[u] for u in local_only}
    privileged = sorted(u for u, v in local_detail.items() if set(v["roles"]) & {"admin", "catalog_manager", "service_account"})
    report = {"realm": "reloop", "valeurs_par_defaut_non_fixees_dans_le_fichier": len(defaults), "defauts_detail": defaults, "comptes_locaux_detail": local_detail, "comptes_locaux_avec_role_privilegie": privileged, "keycloak": act.get("displayName") or "reloop", "clients_actifs": sorted(act_clients), "roles_actifs": custom(act_roles), "utilisateurs_actifs": len(users),
              "utilisateurs_locaux_hors_fichier": local_only, "differences": diffs, "nombre_de_differences": len(diffs)}
    Path(a.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"clients actifs : {', '.join(sorted(act_clients))}")
    print(f"rôles : {', '.join(custom(act_roles))} ; utilisateurs : {len(users)} (hors fichier : {len(local_only)})")
    for d in diffs:
        print("DIFF", d["chemin"], "| versionné =", d["versionné"], "| actif =", d["actif"])
    print(f"{len(defaults)} valeur(s) par défaut de Keycloak non fixée(s) dans le fichier (non divergentes) ; comptes locaux : {local_detail} ; privilégiés : {privileged or 'aucun'}")
    print(f"{len(diffs)} différence(s) de sécurité ; rapport : {a.out}")
    return 0 if not diffs and not privileged else 1


if __name__ == "__main__":
    sys.exit(main())
