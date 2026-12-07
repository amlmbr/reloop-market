"""Matrice d'accessibilité des composants : un appel REPRÉSENTATIF par composant, avec l'identité prévue (jamais « le conteneur tourne »).

    .venv/Scripts/python scripts/gateway_accessibility.py [--out docs/evidence/migration-nginx-20261120/07-matrice-accessibilite.md]

Chaque ligne : composant | adresse et identité d'appel | résultat attendu | résultat observé | verdict. Aucun secret n'est affiché.
Code de sortie 1 si une ligne n'est pas conforme."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests" / "integration" / "auth"))
import kc  # noqa: E402  (lit le mot de passe de démonstration lui-même, sans l'afficher)

GW, KC = "http://127.0.0.1:18081", "http://127.0.0.1:18080"
ROWS: list[tuple[str, str, str, str, bool]] = []


def row(component, call, expected, observed, ok):
    ROWS.append((component, call, expected, str(observed).replace("|", "/")[:160], bool(ok)))


def dk(*args):
    r = subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", timeout=60, env={**__import__("os").environ, "MSYS_NO_PATHCONV": "1"})
    return r.stdout.strip() + r.stderr.strip()


def get(url, token=None, **kw):
    return httpx.get(url, headers={"Authorization": f"Bearer {token}"} if token else {}, timeout=20, **kw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    out = ap.parse_args().out
    pw = kc.seed_password()
    admin = kc.login("reloop-admin-web", "admin.demo", pw).access_token
    analyst = kc.login("reloop-admin-web", "analyst.demo", pw).access_token
    customer = kc.login("reloop-customer-web", "customer.a", pw).access_token

    # --- interfaces ---------------------------------------------------------------------------------------------------------------
    for name, port in (("Front-office (client)", 8081), ("Back-office (administration)", 8082)):
        r = get(f"http://127.0.0.1:{port}/")
        row(name, f"GET http://localhost:{port}/ (navigateur, sans identité)", "200 + application HTML", f"{r.status_code} {r.headers.get('content-type', '')[:30]}", r.status_code == 200 and "html" in r.headers.get("content-type", ""))
    # --- identité -----------------------------------------------------------------------------------------------------------------
    d = get(f"{KC}/realms/reloop/.well-known/openid-configuration").json()
    row("Keycloak (OIDC)", "GET /realms/reloop/.well-known/openid-configuration (public)", "issuer = http://localhost:18080/realms/reloop", d.get("issuer"), d.get("issuer") == "http://localhost:18080/realms/reloop")
    jw = get(d["jwks_uri"]).json()
    row("Keycloak (JWKS)", "GET jwks_uri (public)", "au moins une clé RS256 de signature", f"{len(jw['keys'])} clé(s) {sorted({k['alg'] for k in jw['keys']})}", any(k.get("alg") == "RS256" for k in jw["keys"]))
    row("Keycloak (jetons)", "login admin.demo / customer.a (PKCE, client public)", "access tokens émis", "3 jetons émis (admin, analyste, client)", all([admin, analyst, customer]))
    # --- gateway ------------------------------------------------------------------------------------------------------------------
    r = get(f"{GW}/actuator/health/readiness")
    row("NGINX (api-gateway)", "GET :18081/actuator/health/readiness (public)", "200 UP, Server: nginx", f"{r.status_code} {r.json().get('status')} Server={r.headers.get('server')}", r.status_code == 200 and r.headers.get("server") == "nginx")
    v = dk("exec", "reloop-market-api-gateway-1", "nginx", "-v")
    row("NGINX (version)", "docker exec ... nginx -v", "nginx/1.28.x", v, "nginx/1.28" in v)
    ready = dk("exec", "reloop-market-gateway-auth-service-1", "python", "-c", "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8009/health/ready').read().decode())")
    row("gateway-auth-service (validateur JWT)", "GET :8009/health/ready depuis le conteneur (réseau interne)", "UP, clés JWKS chargées", ready, '"UP"' in ready and '"loaded"' in ready)
    r = get(f"{GW}/v1/orders")
    row("Chaîne de contrôle (sans jeton)", "GET :18081/v1/orders (sans identité)", "401 Problem UNAUTHENTICATED", f"{r.status_code} {r.json().get('code')}", r.status_code == 401)
    # --- services métier : appel direct (hôte) et via la gateway authentifiée ---------------------------------------------------------
    svc = [("Commandes (orders-service)", 8001, "orders"), ("Stock (stock-service)", 8002, "inventory"), ("Paiement (payment-service)", 8003, "payment"),
           ("Catalogue (catalog-service)", 8004, "catalog"), ("Indicateurs (insights-service)", 8005, "insights"), ("Réparations (repairs-service)", 8006, "repairs"),
           ("Assistant (assistant-service)", 8007, "assistant")]
    for label, port, short in svc:
        path = "/actuator/health/readiness" if short in ("orders", "inventory", "payment") else "/health/ready"
        direct = get(f"http://127.0.0.1:{port}{path}")
        via = get(f"{GW}/v1/health/{short}", analyst)
        row(label, f"GET :{port}{path} (direct) puis GET :18081/v1/health/{short} (analyste, via NGINX)", "200 UP les deux fois", f"direct {direct.status_code} / via gateway {via.status_code} {via.json().get('status')}",
            direct.status_code == 200 and via.status_code == 200 and str(via.json().get("status")).upper() == "UP")
    # --- données ------------------------------------------------------------------------------------------------------------------
    pg = dk("exec", "reloop-market-postgres-1", "pg_isready", "-U", "postgres")
    row("PostgreSQL", "pg_isready (conteneur) ; accès applicatif prouvé par les readiness orders/inventory/payment/insights/repairs/assistant", "accepting connections", pg, "accepting connections" in pg)
    cat = get("http://127.0.0.1:8004/health/ready").json()
    row("MongoDB (depuis catalog-service, seul propriétaire)", "GET catalog-service /health/ready", "dépendance mongodb UP", cat.get("dependencies"), cat.get("dependencies", {}).get("mongodb") == "UP")
    topics = dk("exec", "reloop-market-kafka-1", "/opt/kafka/bin/kafka-topics.sh", "--bootstrap-server", "kafka:9092", "--list")
    row("Kafka", "kafka-topics.sh --list (dans le réseau Docker)", "topics reloop.* présents", topics.replace("\n", " "), "reloop" in topics)
    r = get(f"{GW}/v1/dashboard/pipeline", admin)
    zones = r.json() if r.status_code == 200 else {}
    row("Spark + Delta Lake + MinIO (vue pipeline)", "GET :18081/v1/dashboard/pipeline (admin, via NGINX)", "200 avec l'état du pipeline", f"{r.status_code} {json.dumps(zones, ensure_ascii=False)[:100]}", r.status_code == 200 and bool(zones))
    r = get("http://127.0.0.1:19000/minio/health/live")
    row("MinIO", "GET :19000/minio/health/live", "200", r.status_code, r.status_code == 200)
    r = httpx.get("http://127.0.0.1:14040/", timeout=20, follow_redirects=False)
    row("Spark (interface du streaming)", "GET :14040/", "200 ou 302 (interface en ligne)", r.status_code, r.status_code in (200, 302))
    # --- exploitation -------------------------------------------------------------------------------------------------------------
    r = get("http://127.0.0.1:19090/-/ready")
    row("Prometheus", "GET :19090/-/ready", "200", r.status_code, r.status_code == 200)
    targets = get("http://127.0.0.1:19090/api/v1/targets").json()["data"]["activeTargets"]
    down = [t["labels"].get("service") for t in targets if t["health"] != "up"]
    row("Prometheus (cibles dont gateway NGINX, validateur, spanmetrics)", "GET /api/v1/targets", "toutes les cibles « up »", f"{len(targets)} cibles, hors service : {down or 'aucune'}", not down)
    nginx_q = get("http://127.0.0.1:19090/api/v1/query", params={"query": 'nginx_connections_active{service="api-gateway"}'}).json()["data"]["result"]
    row("Métriques NGINX (nginx-prometheus-exporter)", "requête nginx_connections_active", "une série pour api-gateway", f"{len(nginx_q)} série(s)", len(nginx_q) == 1)
    r = httpx.get("http://127.0.0.1:13000/api/health", timeout=20)
    row("Grafana", "GET :13000/api/health", "200 database ok", f"{r.status_code} {r.json().get('database')}", r.status_code == 200)
    ready = dk("exec", "reloop-market-grafana-1", "wget", "-qO-", "http://tempo:3200/ready")
    found = json.loads(dk("exec", "reloop-market-grafana-1", "wget", "-qO-", "http://tempo:3200/api/search?limit=20") or "{}").get("traces", [])
    roots = sorted({t.get("rootServiceName") for t in found})
    row("Tempo (stockage et recherche des traces)", "GET http://tempo:3200/api/search depuis le réseau Docker (/ready : voir la note)", "des traces dont la racine est api-gateway (spans NGINX)", f"racines {roots} ; /ready = {ready[:60]}", "api-gateway" in roots)
    sm = get("http://127.0.0.1:19090/api/v1/query", params={"query": 'count(traces_span_metrics_calls_total{service_name="api-gateway"})'}).json()["data"]["result"]
    row("Collecteur OpenTelemetry (spans NGINX → spanmetrics)", "requête traces_span_metrics_calls_total{service_name=\"api-gateway\"}", "séries issues des spans NGINX", f"{sm[0]['value'][1] if sm else 0} série(s)", bool(sm))
    # --- IA -----------------------------------------------------------------------------------------------------------------------
    st = get(f"{GW}/v1/assistant/status", admin).json()
    az, lo = st.get("azure", {}), st.get("local", {})
    row("Assistant : fournisseur local (Ollama / Llama)", "GET :18081/v1/assistant/status (admin, via NGINX)", "local READY", f"mode={st.get('mode')} local={lo.get('state') or lo.get('status')} modèle={lo.get('model')}", str(lo.get("state") or lo.get("status")).upper() == "READY")
    row("Assistant : Azure / Foundry", "même appel", "NOT_CONFIGURED (jamais déclaré testé)", f"azure={az.get('state') or az.get('status')}", str(az.get("state") or az.get("status")).upper() == "NOT_CONFIGURED")
    r = httpx.get("http://127.0.0.1:11434/api/tags", timeout=20)
    names = [m["name"] for m in r.json().get("models", [])]
    row("Ollama", "GET :11434/api/tags", "modèle llama présent", names[:3], any("llama" in n for n in names))

    lines = ["| Composant | Appel et identité | Attendu | Observé | Verdict |", "|---|---|---|---|---|"]
    for c, call, exp, obs, ok in ROWS:
        lines.append(f"| {c} | {call} | {exp} | {obs} | {'conforme' if ok else '**ÉCART**'} |")
    bad = [r for r in ROWS if not r[4]]
    text = "\n".join(lines) + f"\n\n{len(ROWS) - len(bad)}/{len(ROWS)} lignes conformes.\n"
    print(text)
    if out:
        Path(out).write_text(text, encoding="utf-8", newline="\n")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
