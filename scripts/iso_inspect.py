#!/usr/bin/env python3
"""Inspection des requêtes SQL des services Java sur la pile ISOLÉE `reloop-iso` (jamais la pile de travail) : nombre d'instructions par parcours, répétitions (N+1),
transactions et durée de conservation des verrous, plans EXPLAIN (ANALYZE, BUFFERS) des lectures critiques.

    python scripts/iso_env.py scripts/iso_inspect.py <nom-de-configuration> [--iterations 5]

Méthode : PostgreSQL de la pile isolée journalise chaque instruction (`log_min_duration_statement = 0`, préfixe `%m [%p] %u`) ; chaque parcours est joué
séquentiellement (2 passes d'échauffement non comptées, puis N passes), les instructions de la fenêtre de chaque passe sont lues dans le journal du conteneur.
Les tâches de fond connues (réconciliateur de saga, balayeur de réservations, purge d'idempotence) sont écartées par motif. Résultats : JSON + plans, dans
docs/evidence/migration-jpa-20261215/inspection/.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import time
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import psycopg

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests" / "integration" / "auth"))
sys.path.insert(0, str(ROOT / "Backend" / "data" / "database"))
import kc  # noqa: E402
from common import pg_superuser  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PG_CONTAINER = "reloop-iso-postgres-1"
ORDERS, STOCK, PAYMENT = (f"http://127.0.0.1:{p}" for p in (os.environ.get("ISO_ORDERS_PORT", "28001"), os.environ.get("ISO_STOCK_PORT", "28002"), os.environ.get("ISO_PAYMENT_PORT", "28003")))
OUT = ROOT / "docs" / "evidence" / "migration-jpa-20261215" / "inspection"
BACKGROUND = re.compile(r"saga_instances.*next_action_at|skip locked|idempotency_keys.*expires_at\s*<|FROM pg_|pg_catalog|information_schema|^SET |^SHOW |^DEALLOCATE|^select 1\b|SELECT 1$", re.I | re.S)
CONTROL = re.compile(r"^(BEGIN|COMMIT|ROLLBACK|START TRANSACTION)\b", re.I)
LOCKING = re.compile(r"\bfor\s+(no\s+key\s+)?update\b", re.I)
LINE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}) UTC \[(\d+)\] (\S*) ?(LOG|DETAIL|STATEMENT|ERROR|WARNING|FATAL):\s+(.*)$")


# ---------------------------------------------------------------------------------------------------------------------------------------------------------
# journal PostgreSQL
# ---------------------------------------------------------------------------------------------------------------------------------------------------------
def read_log(since: datetime) -> list[dict]:
    raw = subprocess.run(["docker", "logs", PG_CONTAINER, "--since", since.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    entries: list[dict] = []
    for line in (raw.stdout + "\n" + raw.stderr).splitlines():
        m = LINE.match(line)
        if m:
            ts = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=timezone.utc)
            entries.append({"ts": ts, "pid": int(m.group(2)), "user": m.group(3), "level": m.group(4), "msg": m.group(5), "detail": ""})
        elif entries:
            entries[-1]["msg"] += "\n" + line if entries[-1]["level"] != "DETAIL" else ""
    # rattache chaque DETAIL à l'instruction précédente du même processus
    out, last_by_pid = [], {}
    for e in entries:
        if e["level"] == "DETAIL":
            prev = last_by_pid.get(e["pid"])
            if prev is not None:
                prev["detail"] += e["msg"]
        else:
            out.append(e)
            last_by_pid[e["pid"]] = e
    statements = []
    for e in out:
        m = re.match(r"duration: ([\d.]+) ms\s+(execute [^:]*|statement): (.*)$", e["msg"], re.S)
        if not m:
            continue
        sql = re.sub(r"\s+", " ", m.group(3)).strip()
        statements.append({"ts": e["ts"], "pid": e["pid"], "user": e["user"] or "?", "ms": float(m.group(1)), "sql": sql, "detail": e["detail"]})
    return statements


def window(statements: list[dict], t0: datetime, t1: datetime) -> list[dict]:
    return [s for s in statements if t0 - timedelta(milliseconds=5) <= s["ts"] <= t1 + timedelta(milliseconds=150) and s["user"].endswith("_svc")]


def analyse(stmts: list[dict]) -> dict:
    real = [s for s in stmts if not BACKGROUND.search(s["sql"])]
    data = [s for s in real if not CONTROL.match(s["sql"])]
    per_user = Counter(s["user"] for s in data)
    norm = Counter(re.sub(r"\$\d+|'[^']*'|\b\d+\b", "?", s["sql"]) for s in data)
    txs, begin = [], {}
    for s in real:
        key = s["pid"]
        if re.match(r"^BEGIN", s["sql"], re.I):
            begin[key] = {"t0": s["ts"], "lock_at": None, "n": 0}
        elif key in begin:
            b = begin[key]
            if re.match(r"^(COMMIT|ROLLBACK)", s["sql"], re.I):
                end = s["ts"]
                txs.append({"ms": (end - b["t0"]).total_seconds() * 1000, "statements": b["n"],
                            "lock_hold_ms": (end - b["lock_at"]).total_seconds() * 1000 if b["lock_at"] else None, "user": s["user"]})
                del begin[key]
            else:
                b["n"] += 1
                if b["lock_at"] is None and LOCKING.search(s["sql"]):
                    b["lock_at"] = s["ts"]
    return {
        "sql_count": len(data), "sql_by_user": dict(per_user), "sql_ms": round(sum(s["ms"] for s in data), 2), "transactions": len(txs),
        "max_tx_ms": round(max((t["ms"] for t in txs), default=0), 2), "max_lock_hold_ms": round(max((t["lock_hold_ms"] or 0 for t in txs), default=0), 2),
        "locking_statements": sum(1 for s in data if LOCKING.search(s["sql"])), "max_repeat": max(norm.values(), default=0),
        "most_repeated": next(iter(sorted(norm.items(), key=lambda kv: -kv[1])), ("", 0)), "tx_detail": txs, "statements": data,
    }


# ---------------------------------------------------------------------------------------------------------------------------------------------------------
# plans
# ---------------------------------------------------------------------------------------------------------------------------------------------------------
def literal(sql: str, detail: str) -> str:
    params = {int(n): v for n, v in re.findall(r"\$(\d+) = ('(?:[^']|'')*'|NULL)", detail)}
    return re.sub(r"\$(\d+)", lambda m: params.get(int(m.group(1)), "NULL"), sql)


def explain(stmts: list[dict], limit: int = 6) -> list[dict]:
    seen, picked = set(), []
    for s in sorted(stmts, key=lambda s: -s["ms"]):
        sql = s["sql"]
        if not re.match(r"^(select|with)\b", sql, re.I) or LOCKING.search(sql) or "$" not in sql and "?" in sql:
            continue
        key = re.sub(r"\$\d+|'[^']*'|\b\d+\b", "?", sql)
        if key in seen:
            continue
        seen.add(key)
        picked.append(s)
        if len(picked) >= limit:
            break
    plans = []
    schemas = {"orders_svc": "orders", "inventory_svc": "inventory", "payments_svc": "payments"}
    with pg_superuser() as con:
        con.autocommit = True
        for s in picked:
            q = literal(s["sql"], s["detail"])
            text = ""
            try:
                with con.cursor() as cur:
                    cur.execute("BEGIN READ ONLY")
                    cur.execute(f"SET LOCAL search_path = {schemas.get(s['user'], 'public')}")      # comme le rôle d'exécution du service
                    cur.execute("EXPLAIN (ANALYZE, BUFFERS) " + q)
                    text = "\n".join(r[0] for r in cur.fetchall())
            except psycopg.Error as e:
                text = f"(plan impossible : {str(e).splitlines()[0][:160]})"
            finally:
                with con.cursor() as cur:
                    cur.execute("ROLLBACK")
            ex = re.search(r"Execution Time: ([\d.]+) ms", text)
            seq = re.findall(r"Seq Scan on (\w+)", text)
            plans.append({"sql": s["sql"][:1200], "params": s["detail"][:300], "user": s["user"], "logged_ms": s["ms"], "execution_ms": float(ex.group(1)) if ex else None,
                          "seq_scans": seq, "plan": text})
    return plans


# ---------------------------------------------------------------------------------------------------------------------------------------------------------
# parcours
# ---------------------------------------------------------------------------------------------------------------------------------------------------------
class Ctx:
    def __init__(self):
        pw = kc.seed_password()
        self.pw = pw
        self.http = httpx.Client(timeout=60)
        self.sample: dict = {}
        self.tokens: dict = {}

    def refresh(self):
        pw = self.pw
        self.tokens = {
            "admin": kc.login("reloop-admin-web", "admin.demo", pw).access_token,
            "logistics": kc.login("reloop-admin-web", "logistics.demo", pw).access_token,
            "customer": kc.login("reloop-customer-web", "customer.a", pw).access_token,
            "service": kc.service_token()["access_token"],
        }

    def call(self, method, url, who, **kw):
        h = {"Authorization": "Bearer " + self.tokens[who]}
        h.update(kw.pop("headers", {}))
        r = self.http.request(method, url, headers=h, **kw)
        return r


def discover(ctx: Ctx):
    with pg_superuser() as con:
        cur = con.cursor()
        s = ctx.sample
        sub_claims = json.loads(__import__("base64").urlsafe_b64decode(ctx.tokens["customer"].split(".")[1] + "==="))
        cur.execute("SELECT customer_id FROM orders.orders GROUP BY 1 ORDER BY count(*) DESC LIMIT 1")
        s["heavy_customer"] = cur.fetchone()[0]
        # relie le compte « customer.a » au plus gros client fictif (pile isolée seulement)
        cur.execute("UPDATE orders.customers SET auth_issuer = NULL, auth_subject = NULL WHERE auth_subject = %s", (sub_claims["sub"],))
        cur.execute("UPDATE orders.customers SET auth_issuer = %s, auth_subject = %s WHERE id = %s", (sub_claims["iss"], sub_claims["sub"], s["heavy_customer"]))
        con.commit()
        cur.execute("SELECT o.id FROM orders.orders o JOIN orders.shipments sh ON sh.order_id = o.id WHERE o.customer_id = %s AND o.status = 'DELIVERED' ORDER BY o.id LIMIT 1", (s["heavy_customer"],))
        s["delivered_order"] = cur.fetchone()[0]
        cur.execute("SELECT id FROM orders.shipments WHERE status = 'DELIVERED' ORDER BY id DESC LIMIT 1")
        s["delivered_shipment"] = cur.fetchone()[0]
        cur.execute("SELECT id FROM orders.shipments WHERE status = 'READY' ORDER BY id LIMIT 40")
        s["ready_shipments"] = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT product_id FROM inventory.stock GROUP BY 1 HAVING sum(quantity_on_hand - quantity_reserved) > 30 ORDER BY 1 LIMIT 12")
        s["products"] = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT product_id FROM inventory.units WHERE status = 'IN_STOCK' GROUP BY 1 ORDER BY count(*) DESC LIMIT 6")
        s["unit_products"] = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT order_id FROM inventory.reservations WHERE order_id IS NOT NULL ORDER BY order_id DESC LIMIT 1")
        s["reserved_order"] = cur.fetchone()[0]
        cur.execute("SELECT company_name FROM orders.customers WHERE id = %s", (s["heavy_customer"],))
        s["heavy_company"] = cur.fetchone()[0]
    s["seq"] = int(time.time())


def scenarios(ctx: Ctx):
    s = ctx.sample
    pid = lambda i: s["products"][i % len(s["products"])]  # noqa: E731
    state = {"n": 0}

    def nxt():
        state["n"] += 1
        return state["n"]

    R = []  # (nom, lecture?, fonction)
    R.append(("liste des commandes, 1re page (personnel)", True, lambda: ctx.call("GET", f"{ORDERS}/v1/orders?page=1&page_size=20", "admin")))
    R.append(("liste des commandes, page profonde 2000 (personnel)", True, lambda: ctx.call("GET", f"{ORDERS}/v1/orders?page=2000&page_size=20", "admin")))
    R.append(("liste des commandes filtrée statut PAID, tri total", True, lambda: ctx.call("GET", f"{ORDERS}/v1/orders?status=PAID&sort=total_desc&page=1&page_size=20", "admin")))
    R.append(("liste des commandes du plus gros client (rôle client)", True, lambda: ctx.call("GET", f"{ORDERS}/v1/orders?page=1&page_size=20", "customer")))
    R.append(("détail d'une commande livrée (saga, envoi, suivi)", True, lambda: ctx.call("GET", f"{ORDERS}/v1/orders/{s['delivered_order']}", "admin")))
    R.append(("liste des livraisons, 1re page + compteurs", True, lambda: ctx.call("GET", f"{ORDERS}/v1/deliveries?page=1&page_size=20", "logistics")))
    R.append(("liste des livraisons : état READY + recherche texte", True, lambda: ctx.call("GET", f"{ORDERS}/v1/deliveries?state=READY&q={s['heavy_company'].split()[-1]}&page=1&page_size=20", "logistics")))
    R.append(("détail d'une livraison", True, lambda: ctx.call("GET", f"{ORDERS}/v1/deliveries/{s['delivered_shipment']}", "logistics")))
    R.append(("liste des livreurs (60) avec charge", True, lambda: ctx.call("GET", f"{ORDERS}/v1/couriers", "logistics")))
    R.append(("liste des clients, recherche", True, lambda: ctx.call("GET", f"{ORDERS}/v1/customers?q=synth&page=1&page_size=20", "admin")))
    R.append(("devis avec remises (historique d'achat du client)", True, lambda: ctx.call("GET", f"{ORDERS}/v1/offers/quote?items={pid(0)}:1&items={pid(1)}:1", "customer")))
    R.append(("stock : page de 100 lignes", True, lambda: ctx.call("GET", f"{STOCK}/v1/inventory?page=1&page_size=100", "admin")))
    R.append(("mouvements : 1re page (500 000 lignes)", True, lambda: ctx.call("GET", f"{STOCK}/v1/inventory/movements?page=1&page_size=50", "admin")))
    R.append(("mouvements : page profonde 5000", True, lambda: ctx.call("GET", f"{STOCK}/v1/inventory/movements?page=5000&page_size=50", "admin")))
    R.append(("mouvements d'une référence", True, lambda: ctx.call("GET", f"{STOCK}/v1/inventory/movements?product_id={pid(2)}&page=1&page_size=50", "admin")))
    R.append(("réservations d'une commande", True, lambda: ctx.call("GET", f"{STOCK}/v1/inventory/reservations?order_id={s['reserved_order']}", "admin")))
    R.append(("réservations ACTIVE/CONFIRMED (liste de 200)", True, lambda: ctx.call("GET", f"{STOCK}/v1/inventory/reservations?status=CONFIRMED", "admin")))
    R.append(("exemplaires IN_STOCK, 1re page", True, lambda: ctx.call("GET", f"{STOCK}/v1/inventory/units?status=IN_STOCK&page=1&page_size=50", "admin")))
    R.append(("disponibilité de 10 références", True, lambda: ctx.call("GET", f"{STOCK}/v1/availability?product_ids=" + ",".join(str(p) for p in s["products"][:10]), "admin")))
    # écritures
    created: list = []

    def create_order():
        r = ctx.call("POST", f"{ORDERS}/v1/orders", "admin", headers={"Idempotency-Key": f"insp-{s['seq']}-{nxt()}-{uuid.uuid4().hex[:6]}"},
                     json={"customer_id": s["heavy_customer"], "items": [{"product_id": pid(nxt()), "quantity": 1}, {"product_id": pid(nxt() + 3), "quantity": 1}]})
        if r.status_code in (200, 201):
            created.append(r.json()["id"])
        return r

    R.append(("création de commande (réservation + paiement + confirmation, saga complète)", False, create_order))
    R.append(("annulation d'une commande payée (remboursement + libération)", False,
              lambda: ctx.call("POST", f"{ORDERS}/v1/orders/{created.pop()}/cancel", "admin", json={"reason_code": "CHANGED_MIND"}) if created else None))
    res: list = []

    def reserve():
        o = 9_000_000 + s["seq"] % 100_000 * 10 + nxt()
        r = ctx.call("POST", f"{STOCK}/v1/inventory/reservations", "service", headers={"Idempotency-Key": f"insp-r-{o}-{uuid.uuid4().hex[:6]}"},
                     json={"order_id": o, "items": [{"product_id": pid(nxt()), "quantity": 1}]})
        if r.status_code in (200, 201):
            res.append(r.json()["id"])
        return r

    R.append(("réservation de stock (1 ligne)", False, reserve))
    R.append(("libération d'une réservation", False,
              lambda: ctx.call("POST", f"{STOCK}/v1/inventory/reservations/{res.pop()}/release", "service", json={"reason": "inspection"}) if res else None))
    units: list = []

    def new_unit():
        r = ctx.call("POST", f"{STOCK}/v1/inventory/units", "logistics", json={"product_id": s["unit_products"][0], "warehouse_id": 1,
                                                                              "serial_number": f"INSP-{s['seq']}-{nxt()}", "origin": "inspection"})
        if r.status_code in (200, 201):
            units.append(r.json()["id"])
        return r

    R.append(("réception d'un exemplaire", False, new_unit))
    R.append(("contrôle qualité réussi (entrée au stock)", False,
              lambda: ctx.call("POST", f"{STOCK}/v1/inventory/units/{units.pop()}/quality-checks", "logistics", json={"check_type": "VISUAL", "result": "PASS", "grade": "A"}) if units else None))
    cour: dict = {}

    def new_courier():
        r = ctx.call("POST", f"{ORDERS}/v1/couriers", "admin", json={"display_name": f"Livreur inspection {s['seq']}-{nxt()}", "zones": ["75"], "capacity": 50})
        if r.status_code in (200, 201):
            cour["id"] = r.json()["id"]
        return r

    R.append(("création d'un livreur", False, new_courier))
    R.append(("affectation d'une livraison (verrou livraison + livreur)", False,
              lambda: ctx.call("POST", f"{ORDERS}/v1/deliveries/{s['ready_shipments'].pop(0)}/assign", "logistics", json={"courier_id": cour["id"], "reason": "inspection"})
              if cour and s["ready_shipments"] else None))
    return R


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--iterations", type=int, default=5)
    ap.add_argument("--warmups", type=int, default=2)
    ap.add_argument("--only", default="", help="ne jouer que les parcours dont le nom contient ce texte")
    a = ap.parse_args()
    if os.environ.get("POSTGRES_PORT") != "45432":
        raise SystemExit("refusé : ce script ne vise que la pile isolée (POSTGRES_PORT=45432) ; passer par scripts/iso_env.py")
    OUT.mkdir(parents=True, exist_ok=True)
    ctx = Ctx()
    ctx.refresh()
    discover(ctx)
    results, all_plans = [], []
    for name, is_read, fn in scenarios(ctx):
        if a.only and not any(x.strip() in name for x in a.only.split(",")):
            continue
        ctx.refresh()
        errors, windows = [], []
        for i in range(a.warmups + a.iterations):
            t0 = datetime.now(timezone.utc)
            r = fn()
            t1 = datetime.now(timezone.utc)
            if r is None or r.status_code >= 400:
                errors.append(None if r is None else f"HTTP {r.status_code} {r.text[:120]}")
                continue
            if i >= a.warmups:
                windows.append((t0, t1, (t1 - t0).total_seconds() * 1000))
            time.sleep(0.4)
        if not windows:
            results.append({"scenario": name, "read": is_read, "error": errors[:2]})
            print(f"[inspection] {name} : ÉCHEC {errors[:1]}")
            continue
        stmts = read_log(min(w[0] for w in windows) - timedelta(seconds=1))
        per = [analyse(window(stmts, w[0], w[1])) for w in windows]
        med = lambda k: round(statistics.median(p[k] for p in per), 2)  # noqa: E731
        last = per[-1]
        row = {"scenario": name, "read": is_read, "iterations": len(windows), "http_ms_median": round(statistics.median(w[2] for w in windows), 1),
               "sql_count": med("sql_count"), "sql_count_min": min(p["sql_count"] for p in per), "sql_count_max": max(p["sql_count"] for p in per),
               "sql_ms": med("sql_ms"), "transactions": med("transactions"), "max_tx_ms": med("max_tx_ms"), "max_lock_hold_ms": med("max_lock_hold_ms"),
               "locking_statements": med("locking_statements"), "max_repeat": max(p["max_repeat"] for p in per), "most_repeated": last["most_repeated"][0][:240],
               "sql_by_user": last["sql_by_user"], "errors": len(errors), "tx_ms_per_pass": [p["max_tx_ms"] for p in per], "lock_hold_ms_per_pass": [p["max_lock_hold_ms"] for p in per], "http_ms_per_pass": [round(w[2], 1) for w in windows], "statements_last": [{"user": x["user"], "ms": x["ms"], "sql": x["sql"][:900], "params": x["detail"][:200]} for x in last["statements"]]}
        if is_read:
            plans = explain(last["statements"])
            row["plans"] = [{k: v for k, v in p.items() if k != "plan"} for p in plans]
            all_plans.append((name, plans))
        results.append(row)
        print(f"[inspection] {name} : {row['sql_count']} instr., {row['transactions']} tx, {row['http_ms_median']} ms HTTP, répétition max {row['max_repeat']}")
    meta = {"configuration": a.config, "date_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "iterations": a.iterations, "warmups": a.warmups,
            "images": {s: subprocess.run(["docker", "inspect", "-f", "{{.Config.Image}} {{.Image}}", f"reloop-iso-{s}-service-1"], capture_output=True, text=True).stdout.strip() for s in ("orders", "stock", "payment")},
            "volumes": {}}
    with pg_superuser() as con:
        cur = con.cursor()
        for t in ("orders.orders", "orders.order_items", "orders.shipments", "payments.payments", "inventory.stock_movements", "inventory.reservations", "inventory.units"):
            cur.execute(f"SELECT count(*) FROM {t}")
            meta["volumes"][t] = cur.fetchone()[0]
    (OUT / f"{a.config}.json").write_text(json.dumps({"meta": meta, "scenarios": results}, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    with open(OUT / f"{a.config}-plans.txt", "w", encoding="utf-8") as f:
        for name, plans in all_plans:
            f.write(f"\n===== {name}\n")
            for p in plans:
                f.write(f"\n--- exécution {p['execution_ms']} ms ; Seq Scan : {p['seq_scans'] or 'aucun'}\n{p['sql']}\n{p['plan']}\n")
    print(f"[inspection] écrit {OUT / (a.config + '.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
