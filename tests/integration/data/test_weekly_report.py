"""Rapport hebdomadaire du chiffre d'affaires (ADR-035) sur la vraie pile : API, passerelle, Airflow (DAG réel), Spark (calcul réel), PostgreSQL, Mailpit.

Ce que ces tests établissent :
  * les montants publiés par le job Spark sont égaux à un RECALCUL INDÉPENDANT en Python pur, à partir de la même version de `curated` (jointures, déduplication, rattachement date par date) ;
  * une relance de la même semaine ne crée ni doublon ni e-mail ; une correction produit une révision numérotée et un seul e-mail de correction (niveau base, concurrence comprise) ;
  * la planification est bien « lundi 08:00 Europe/Paris », y compris autour des changements d'heure ; les droits par rôle sont tenus ;
  * les exports téléchargés par l'API sont relus (PDF rendu, XLSX rouvert, CSV réanalysé) et leurs empreintes concordent.
Limite : le recalcul indépendant valide les règles de calcul ; la déduplication et la validation des événements bruts de `curated` sont couvertes par test_pipeline.py.
"""
import csv
import hashlib
import io
import json
import subprocess
import sys
import threading
import time
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest

from conftest import GATEWAY, ROOT, delta, kc, pg_connect, pg_superuser, wait_until
from http_checks import TokenBook, read_json

sys.path.insert(0, str(ROOT / "Backend" / "data" / "airflow" / "dags"))
from reloop_reporting import definitions, exports, notify, store  # noqa: E402
from reloop_reporting import periods as dag_periods  # noqa: E402

INSIGHTS = "http://127.0.0.1:8005"
SCHEDULER = "reloop-market-airflow-scheduler-1"
PARIS, UTC = ZoneInfo("Europe/Paris"), timezone.utc
WEEK_PREV, WEEK_MAIN, WEEK_ZERO = date(2026, 11, 16), date(2026, 11, 23), date(2026, 11, 30)   # W47 (avec activité), W48 (avec activité), W49 (plateforme inactive)
RECIPIENT = "tst-report@reloop.example"
PROFILES = ["compose", "--profile", "core", "--profile", "data", "--profile", "orchestration"]


def airflow(*args: str, timeout=180) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", "exec", SCHEDULER, *args], capture_output=True, text=True, timeout=timeout, encoding="utf-8")


@pytest.fixture(scope="module", autouse=True)
def reporting_stack():
    subprocess.run(["docker", *PROFILES, "up", "-d", "airflow-scheduler", "airflow-webserver"], capture_output=True, text=True, timeout=300)
    wait_until(lambda: airflow("airflow", "dags", "list", "-o", "json").stdout.count("reloop_weekly_revenue") >= 2, 240, interval=5, what="DAGs de rapport chargés")
    for dag in ("reloop_weekly_revenue_report", "reloop_weekly_revenue_requests"):
        airflow("airflow", "dags", "unpause", dag)
    airflow("airflow", "variables", "set", "reloop_report_recipients", RECIPIENT)
    with pg_superuser() as c:                                                            # auto-réparation : une passe précédente tuée en pleine panne injectée (droit retiré) ne doit pas fausser celle-ci
        c.execute("SET search_path = analytics")
        c.execute("GRANT SELECT ON weekly_report_files TO analytics_writer")
        c.commit()
    yield
    airflow("airflow", "variables", "delete", "reloop_report_recipients")
    with pg_superuser() as c:
        c.execute("SET search_path = analytics")
        c.execute("DELETE FROM weekly_report_requests WHERE requested_by LIKE 'tst-%'")
        c.commit()


@pytest.fixture()
def tokens():
    pw = kc.seed_password()
    login = lambda client, user: (lambda: kc.login(client, user, pw).access_token)      # redemandé par TokenBook si le jeton est expiré
    return TokenBook({r: login("reloop-admin-web", u) for r, u in (("admin", "admin.demo"), ("analyst", "analyst.demo"), ("sales", "sales.demo"),
                                                                   ("logistics", "logistics.demo"), ("catalog_manager", "catalog.demo"))}
                     | {"customer": login("reloop-customer-web", "customer.a")})


def api(method, path, token=None, base=INSIGHTS, **kw):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return httpx.request(method, f"{base}{path}", headers=headers, timeout=60, **kw)


def current_report(token, week: date) -> dict | None:
    items = read_json(api("GET", "/v1/reports/weekly-revenue?page_size=100", token))["items"]
    return next((r for r in items if r["week_start"] == week.isoformat()), None)


def run_request(token, week: date) -> dict:
    """Passe par le chemin RÉEL : API -> demande enregistrée -> DAG de relève -> DAG du rapport -> Spark. Retourne la demande terminée."""
    r = api("POST", "/v1/reports/weekly-revenue/requests", token, json={"week_start": week.isoformat()})
    rid = read_json(r, 200, 202)["id"]

    def done():
        items = read_json(api("GET", "/v1/reports/weekly-revenue/requests?limit=50", token))["items"]
        row = next(x for x in items if x["id"] == rid)
        return row if row["status"] in ("DONE", "FAILED") else None

    row = wait_until(done, 420, interval=6, what=f"demande {rid} traitée par Airflow")
    assert row["status"] == "DONE", row
    return row


def emails_for(report_label: str) -> list[str]:
    msgs = httpx.get("http://127.0.0.1:18025/api/v1/messages?limit=500", timeout=15).json()["messages"]
    return [m["Subject"] for m in msgs if report_label in m["Subject"] and any(t["Address"] == RECIPIENT for t in m["To"])]


# ---- recalcul indépendant (Python pur, lecture de curated par deltalake) ------------------------------------------------------------------------
def reference(week: date, version: int) -> dict:
    cols = ["event_id", "event_type", "occurred_at", "order_id", "amount_cents", "total_cents", "synthetic", "is_late", "payload", "correlation_id"]
    table = delta("curated", "events")
    table.load_as_version(version)                                    # la MÊME version de curated que le job Spark a lue
    rows = table.to_pyarrow_table(columns=cols).to_pylist()
    for r in rows:                                                     # selon la version de deltalake, les instants sont avec ou sans fuseau : tout est ramené à UTC explicite
        r["occurred_at"] = r["occurred_at"] if r["occurred_at"].tzinfo else r["occurred_at"].replace(tzinfo=UTC)
    start = datetime.combine(week, dtime.min, tzinfo=PARIS).astimezone(UTC)
    end = datetime.combine(week + timedelta(days=7), dtime.min, tzinfo=PARIS).astimezone(UTC)
    inside = lambda t: start <= t < end  # noqa: E731
    real = [r for r in rows if not r["synthetic"]]
    j = lambda r, k, d=None: (json.loads(r["payload"]) if r["payload"] else {}).get(k, d)  # noqa: E731

    def dedupe(events, key):
        kept, dup = {}, []
        for r in sorted(events, key=lambda r: (r["occurred_at"], r["event_id"])):
            k = key(r)
            if k in kept:
                dup.append(r)
            else:
                kept[k] = r
        return list(kept.values()), dup

    pays, dup_pays = dedupe([r for r in real if r["event_type"] == "payment.succeeded"], lambda r: j(r, "payment_id") or "evt:" + r["event_id"])
    refs, dup_refs = dedupe([r for r in real if r["event_type"] == "payment.refunded"],
                            lambda r: j(r, "refund_reference") or ":".join(filter(None, [j(r, "payment_id"), str(r["amount_cents"])])) or r["event_id"])
    orders = sorted([r for r in real if r["event_type"] == "order.created"], key=lambda r: (r["occurred_at"], r["event_id"]))
    by_order: dict[int, list] = {}
    for o in orders:
        by_order.setdefault(o["order_id"], []).append(o)
    for lst in by_order.values():
        for a, b in zip(lst, lst[1:]):
            a["next_at"] = b["occurred_at"]

    def asof(items, r):          # le plus récent de `items` antérieur ou égal à r
        cand = [x for x in items if x["occurred_at"] <= r["occurred_at"]]
        return max(cand, key=lambda x: (x["occurred_at"], x["event_id"])) if cand else None

    by_corr: dict[tuple, dict] = {}
    for o in orders:
        if o["correlation_id"]:
            by_corr[(o["correlation_id"], o["order_id"])] = o                    # identification durable : même requête ET même numéro

    def match_order(p):
        o = by_corr.get((p["correlation_id"], p["order_id"])) if p["correlation_id"] else None
        return (o, "correlation") if o else ((asof(by_order.get(p["order_id"], []), p), "date_rule"))

    all_matches = [(p, *match_order(p)) for p in pays]                            # tous les paiements : savoir quelles commandes sont payées
    paid_events = {o["event_id"] for _p, o, _k in all_matches if o}
    pays_w = [p for p in pays if inside(p["occurred_at"])]
    matched = [(p, o) for p, o, _k in all_matches if inside(p["occurred_at"])]
    pay_kinds = {"correlation": 0, "date_rule": 0, "none": 0}
    for _p, o, k in (m for m in all_matches if inside(m[0]["occurred_at"])):
        pay_kinds[k if o else "none"] += 1
    refs_w = [r for r in refs if inside(r["occurred_at"])]
    pays_by_order: dict[int, list] = {}
    for p in pays:
        pays_by_order.setdefault(p["order_id"], []).append(p)
    pays_by_id = {(j(p, "payment_id") or "evt:" + p["event_id"]): p for p in pays}

    def match_payment(r):
        pid = j(r, "payment_id")
        if pid and pid in pays_by_id:
            return pays_by_id[pid], "payment_id"
        return asof(pays_by_order.get(r["order_id"], []), r), "date_rule"

    ref_all = [(r, *match_payment(r)) for r in refs]
    ref_match = [(r, p) for r, p, _k in ref_all]
    ref_kinds = {"payment_id": 0, "date_rule": 0, "none": 0}
    for r, p, k in ref_all:
        if inside(r["occurred_at"]):
            ref_kinds[k if p else "none"] += 1
    refunded: dict[str, int] = {}
    last_refund: dict[str, datetime] = {}
    for r, p in ref_match:
        if p is not None:
            k = j(p, "payment_id") or "evt:" + p["event_id"]
            refunded[k] = refunded.get(k, 0) + r["amount_cents"]
            last_refund[k] = max(last_refund.get(k, r["occurred_at"]), r["occurred_at"])
    paid_by_key = {(j(p, "payment_id") or "evt:" + p["event_id"]): p["amount_cents"] for p in pays}
    orders_w = [o for o in orders if inside(o["occurred_at"])]
    sales_orders = [o for o in orders_w if o["event_id"] in paid_events]
    money = {"payment.succeeded", "payment.refunded", "payment.declined", "order.created"}
    days: dict[str, dict] = {}
    for p, o in matched:
        d = days.setdefault(p["occurred_at"].replace(tzinfo=UTC).astimezone(PARIS).date().isoformat(), {"gross": 0, "refund": 0, "orders": set()})
        d["gross"] += p["amount_cents"]
        d["orders"].add(o["event_id"] if o else f"orphan:{p['order_id']}")
    for r in refs_w:
        d = days.setdefault(r["occurred_at"].replace(tzinfo=UTC).astimezone(PARIS).date().isoformat(), {"gross": 0, "refund": 0, "orders": set()})
        d["refund"] += r["amount_cents"]
    gross = sum(p["amount_cents"] for p, _ in matched)
    refunds = sum(r["amount_cents"] for r in refs_w)
    paid_orders = len({(o["event_id"] if o else f"orphan:{p['order_id']}") for p, o in matched})
    return {
        "gross": gross, "refunds": refunds, "net": gross - refunds, "sales": sum(o["total_cents"] for o in sales_orders), "paid_orders": paid_orders, "created_orders": len(orders_w),
        "avg_basket": (gross // paid_orders) if paid_orders else None,
        "declined": sum(1 for r in real if r["event_type"] == "payment.declined" and inside(r["occurred_at"])),
        "days": {d: (v["gross"], v["refund"], len(v["orders"])) for d, v in days.items()},
        "orphans": sum(1 for _, o in matched if o is None), "mismatch": sum(1 for p, o in matched if o is not None and p["amount_cents"] != o["total_cents"]),
        "refunds_without_payment": sum(1 for r, p in ref_match if inside(r["occurred_at"]) and p is None),
        "over_refunded": sum(1 for k, v in refunded.items() if v > paid_by_key[k] and inside(last_refund[k])),
        "dup_payments": sum(1 for r in dup_pays if inside(r["occurred_at"])), "dup_refunds": sum(1 for r in dup_refs if inside(r["occurred_at"])),
        "synthetic_excluded": sum(1 for r in rows if r["synthetic"] and r["event_type"] in money and inside(r["occurred_at"])),
        "late": sum(1 for r in real if r["event_type"] in money and r["is_late"] and inside(r["occurred_at"])),
        "matching": {"payments": pay_kinds, "refunds": ref_kinds},
    }


# ---- tests --------------------------------------------------------------------------------------------------------------------------------------
def test_the_weekly_dag_is_scheduled_monday_0800_paris_and_survives_both_clock_changes():
    probe = """
import pendulum
from airflow.models import DagBag
from airflow.timetables.base import DataInterval, TimeRestriction
d = DagBag('/opt/airflow/dags', include_examples=False).get_dag('reloop_weekly_revenue_report')
P = 'Europe/Paris'
def nxt(y, m, day):
    last = DataInterval(pendulum.datetime(y, m, day, 8, tz=P).subtract(weeks=1), pendulum.datetime(y, m, day, 8, tz=P))
    return d.timetable.next_dagrun_info(last_automated_data_interval=last, restriction=TimeRestriction(earliest=None, latest=None, catchup=True)).data_interval.end
print('CRON', d.schedule_interval, d.timezone.name, d.catchup, d.max_active_runs)
print('SPRING', nxt(2026, 3, 23).in_timezone('UTC').to_iso8601_string(), nxt(2026, 3, 23).in_timezone(P).format('dddd HH:mm'))
print('AUTUMN', nxt(2026, 10, 19).in_timezone('UTC').to_iso8601_string(), nxt(2026, 10, 19).in_timezone(P).format('dddd HH:mm'))
"""
    out = airflow("python", "-c", probe).stdout
    assert "CRON 0 8 * * 1 Europe/Paris False 1" in out, out
    assert "SPRING 2026-03-30T06:00:00Z Monday 08:00" in out, out        # lundi 30 mars 08:00 CEST = 06:00 UTC
    assert "AUTUMN 2026-10-26T07:00:00Z Monday 08:00" in out, out        # lundi 26 octobre 08:00 CET = 07:00 UTC


def test_a_failed_quality_or_export_step_can_never_be_followed_by_a_success_email():
    """La notification dépend, de façon transitive, du calcul, des contrôles ET des exports relus : si l'un échoue, rien ne la déclenche (aucun faux rapport réussi, aucun e-mail de succès)."""
    probe = """
from airflow.models import DagBag
d = DagBag('/opt/airflow/dags', include_examples=False).get_dag('reloop_weekly_revenue_report')
up = sorted(d.get_task('send_notification').get_flat_relative_ids(upstream=True))
print('UP', up)
print('RULES', {t: d.get_task(t).trigger_rule.value for t in ('send_notification', 'make_exports', 'controls', 'close_request')})
print('RETRIES', d.default_args.get('retries'))
"""
    out = airflow("python", "-c", probe).stdout
    assert "UP ['compute', 'controls', 'make_exports', 'resolve_period']" in out, out
    assert "'send_notification': 'all_success'" in out and "'close_request': 'all_done'" in out, out


def test_the_dag_period_is_the_civil_week_not_the_airflow_interval():
    interval_end = datetime(2026, 12, 14, 8, 0, tzinfo=PARIS)
    p = dag_periods.last_completed_week(interval_end)
    assert p.week_start == date(2026, 12, 7) and p.start_utc == datetime(2026, 12, 6, 23, 0, tzinfo=UTC) and p.end_utc == datetime(2026, 12, 13, 23, 0, tzinfo=UTC)


def test_roles_and_inputs_are_enforced(tokens):
    assert api("GET", "/v1/reports/weekly-revenue").status_code == 401
    for role in ("sales", "logistics", "catalog_manager", "customer"):
        assert api("GET", "/v1/reports/weekly-revenue", tokens[role]).status_code == 403, role
        assert api("POST", "/v1/reports/weekly-revenue/requests", tokens[role], json={"week_start": "2026-11-23"}).status_code == 403, role
    assert api("GET", "/v1/reports/weekly-revenue", tokens["analyst"]).status_code == 200
    assert api("POST", "/v1/reports/weekly-revenue/requests", tokens["analyst"], json={"week_start": "2026-11-23"}).status_code == 403, "l'analyse lit, elle ne relance pas"
    now_monday = datetime.now(PARIS).date() - timedelta(days=datetime.now(PARIS).weekday())
    r = api("POST", "/v1/reports/weekly-revenue/requests", tokens["admin"], json={"week_start": now_monday.isoformat()})
    assert r.status_code == 422 and "pas terminée" in r.text, "une semaine en cours n'est jamais publiée comme un rapport définitif"
    assert api("POST", "/v1/reports/weekly-revenue/requests", tokens["admin"], json={"week_start": "pas-une-date"}).status_code == 422
    assert api("GET", "/v1/reports/weekly-revenue/999999999", tokens["admin"]).status_code == 404
    assert api("GET", "/v1/reports/weekly-revenue/1/files/exe", tokens["admin"]).status_code in (404, 422)


def test_the_gateway_exposes_the_reports_to_the_right_roles(tokens):
    ok = api("GET", "/v1/reports/weekly-revenue", tokens["admin"], base=GATEWAY)
    assert ok.status_code == 200 and "items" in ok.json()
    assert api("GET", "/v1/reports/weekly-revenue", tokens["sales"], base=GATEWAY).status_code == 403


def test_a_week_with_no_activity_gives_a_valid_zero_report_without_undefined_values(tokens):
    if current_report(tokens["admin"], WEEK_ZERO) is None:
        run_request(tokens["admin"], WEEK_ZERO)
    r = current_report(tokens["admin"], WEEK_ZERO)
    assert (r["gross_paid_cents"], r["refunds_cents"], r["net_cash_cents"], r["paid_orders"]) == (0, 0, 0, 0)
    assert r["avg_basket_cents"] is None, "aucun panier moyen sans commande payée (jamais une division par zéro)"
    detail = api("GET", f"/v1/reports/weekly-revenue/{r['id']}", tokens["admin"]).json()
    assert len(detail["detail"]["daily"]) == 7 and detail["detail"]["comparison"]["available"] is True
    assert detail["detail"]["comparison"]["gross_paid_cents"]["percent"] == -100.0       # la semaine précédente avait des paiements
    assert all(f in r["formats"] for f in ("pdf", "csv", "xlsx"))


@pytest.mark.parametrize("week", [WEEK_PREV, WEEK_MAIN])
def test_every_published_amount_equals_an_independent_recalculation(tokens, week):
    if current_report(tokens["admin"], week) is None:
        run_request(tokens["admin"], week)
    r = current_report(tokens["admin"], week)
    ref = reference(week, r["curated_version"])
    assert ref["gross"] > 0, "la semaine de contrôle doit contenir de vrais paiements"
    got = {"gross": r["gross_paid_cents"], "refunds": r["refunds_cents"], "net": r["net_cash_cents"], "sales": r["sales_cents"], "paid_orders": r["paid_orders"],
           "created_orders": r["created_orders"], "avg_basket": r["avg_basket_cents"], "declined": r["declined_attempts"]}
    assert got == {k: ref[k] for k in got}, (got, {k: ref[k] for k in got})
    detail = api("GET", f"/v1/reports/weekly-revenue/{r['id']}", tokens["admin"]).json()["detail"]
    assert {d["day"]: (d["gross_cents"], d["refund_cents"], d["paid_orders"]) for d in detail["daily"] if d["gross_cents"] or d["refund_cents"]} == \
           {d: v for d, v in ref["days"].items() if v[0] or v[1]}
    q = detail["quality"]
    counts = {a["code"]: a["count"] for a in q["anomalies"]}
    assert counts.get("ORPHAN_PAYMENTS", 0) == ref["orphans"] and counts.get("AMOUNT_MISMATCH", 0) == ref["mismatch"]
    assert counts.get("REFUNDS_WITHOUT_PAYMENT", 0) == ref["refunds_without_payment"] and counts.get("OVER_REFUNDED_ORDERS", 0) == ref["over_refunded"]
    assert (q["duplicates_removed"]["payments"], q["duplicates_removed"]["refunds"], q["late_events"], q["synthetic_excluded"]) == (ref["dup_payments"], ref["dup_refunds"], ref["late"], ref["synthetic_excluded"])
    assert q["matching"] == ref["matching"], (q["matching"], ref["matching"])
    total_week_payments = ref["matching"]["payments"]["correlation"] + ref["matching"]["payments"]["date_rule"] + ref["matching"]["payments"]["none"]
    assert total_week_payments >= ref["paid_orders"], "aucun paiement n'est exclu faute de rattachement : tous sont comptés dans le brut"
    assert r["net_cash_cents"] == r["gross_paid_cents"] - r["refunds_cents"]
    print(f"\n{r['week_label']} : brut {r['gross_paid_cents']} c, net {r['net_cash_cents']} c, {r['paid_orders']} commandes payées — identique au recalcul indépendant")


def test_a_rerun_of_the_same_week_creates_no_duplicate_and_sends_no_new_email(tokens):
    before = current_report(tokens["admin"], WEEK_MAIN)
    emails_before = emails_for(before["week_label"])
    revisions_before = len(read_json(api("GET", "/v1/reports/weekly-revenue?current_only=false&page_size=100", tokens["admin"]))["items"])
    first = api("POST", "/v1/reports/weekly-revenue/requests", tokens["admin"], json={"week_start": WEEK_MAIN.isoformat()})
    second = api("POST", "/v1/reports/weekly-revenue/requests", tokens["admin"], json={"week_start": (WEEK_MAIN + timedelta(days=3)).isoformat()})   # un autre jour de la même semaine
    assert first.status_code == 202 and second.status_code == 200 and second.json()["already_in_flight"] is True and second.json()["id"] == first.json()["id"], \
        "deux demandes simultanées pour la même semaine ne lancent qu'un calcul"
    done = wait_until(lambda: next((x for x in read_json(api("GET", "/v1/reports/weekly-revenue/requests?limit=50", tokens["admin"]))["items"]
                                    if x["id"] == first.json()["id"] and x["status"] in ("DONE", "FAILED")), None), 420, interval=6, what="relance traitée")
    assert done["status"] == "DONE" and done["outcome"] == "UNCHANGED", done
    after = current_report(tokens["admin"], WEEK_MAIN)
    assert (after["id"], after["revision"]) == (before["id"], before["revision"]), "mêmes chiffres : aucune nouvelle révision"
    assert after["last_checked_at"] > before["last_checked_at"], "la relance est tracée (dernière vérification)"
    assert len(read_json(api("GET", "/v1/reports/weekly-revenue?current_only=false&page_size=100", tokens["admin"]))["items"]) == revisions_before
    assert emails_for(before["week_label"]) == emails_before, "aucun e-mail renvoyé pour une relance sans changement"


def test_simultaneous_requests_for_one_week_create_exactly_one_request(tokens):
    """Six administrateurs relancent la même semaine au même instant : une seule demande est créée, les cinq autres reçoivent la demande en cours (aucun calcul en double)."""
    sys.path.insert(0, str(ROOT / "tests" / "integration"))
    from burst import burst
    with pg_superuser() as c:
        c.execute("SET search_path = analytics")
        c.execute("UPDATE weekly_report_requests SET status = 'DONE', outcome = 'nettoyage de test' WHERE week_start = %s AND status IN ('PENDING', 'RUNNING')", (WEEK_ZERO,))
        c.commit()
    answers, codes = burst(lambda: api("POST", "/v1/reports/weekly-revenue/requests", tokens["admin"], json={"week_start": WEEK_ZERO.isoformat()}))
    ids = {a.json()["id"] for a in answers}
    assert codes.count(202) == 1 and codes.count(200) == len(codes) - 1 and len(ids) == 1, (codes, ids)
    with pg_superuser() as c:
        assert c.execute("SELECT count(*) FROM analytics.weekly_report_requests WHERE week_start = %s AND status IN ('PENDING', 'RUNNING')", (WEEK_ZERO,)).fetchone()[0] == 1
    rid = ids.pop()
    wait_until(lambda: next((x for x in read_json(api("GET", "/v1/reports/weekly-revenue/requests?limit=50", tokens["admin"]))["items"] if x["id"] == rid and x["status"] in ("DONE", "FAILED")), None),
               420, interval=6, what="demande unique traitée")


def test_the_downloaded_exports_are_the_stored_ones_and_are_readable(tokens):
    import openpyxl
    import pypdfium2
    r = current_report(tokens["admin"], WEEK_MAIN)
    for role in ("admin", "analyst"):
        for fmt in ("pdf", "csv", "xlsx"):
            resp = api("GET", f"/v1/reports/weekly-revenue/{r['id']}/files/{fmt}", tokens[role])
            assert resp.status_code == 200 and resp.headers["X-Content-SHA256"] == hashlib.sha256(resp.content).hexdigest(), (role, fmt)
            assert f"rev{r['revision']}" in resp.headers["Content-Disposition"]
    pdf = api("GET", f"/v1/reports/weekly-revenue/{r['id']}/files/pdf", tokens["admin"]).content
    doc = pypdfium2.PdfDocument(pdf)
    text = "\n".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
    assert r["week_label"] in text and exports.euros(r["gross_paid_cents"]) in text and exports.euros(r["net_cash_cents"]) in text and "aucun encaissement réel" in text
    wb = openpyxl.load_workbook(io.BytesIO(api("GET", f"/v1/reports/weekly-revenue/{r['id']}/files/xlsx", tokens["admin"]).content))
    assert {row[0].value: row[1].value for row in wb["Résumé"].iter_rows(min_row=2) if row[0].value}["CA payé brut"] == r["gross_paid_cents"]
    rows = list(csv.DictReader(io.StringIO(api("GET", f"/v1/reports/weekly-revenue/{r['id']}/files/csv", tokens["analyst"]).text)))
    assert next(x["valeur"] for x in rows if x["cle"] == "net_cash_cents") == str(r["net_cash_cents"])
    assert api("GET", f"/v1/reports/weekly-revenue/{r['id']}/files/pdf", tokens["sales"]).status_code == 403


def test_the_recipients_and_delivery_states_are_visible_to_the_administration_only(tokens):
    r = current_report(tokens["admin"], WEEK_MAIN)
    # La vraie notification est exécutée DANS le conteneur Airflow (même code que la tâche du DAG), pour la révision courante : déterministe, quel que soit le moment où la révision a été produite.
    probe = f"""
import sys
sys.path.insert(0, '/opt/airflow/dags')
from reloop_reporting import notify, store
conn = store.connect()
report = store.load_report(conn, {r['id']})
kind = 'REVISION' if report['supersedes_id'] else 'NEW'
print('RESULT', notify.notify(conn, {r['id']}, report, kind, report.get('change_summary')))
"""
    with pg_superuser() as c:                                      # le destinataire d'essai est celui du test : on efface SON état d'envoi pour que la vraie notification parte (le serveur de capture est vide après un redémarrage de Docker)
        c.execute("SET search_path = analytics")
        c.execute("DELETE FROM weekly_report_notifications WHERE report_id = %s AND recipient = %s", (r["id"], RECIPIENT))
        c.commit()
    out = airflow("python", "-c", probe)
    assert "RESULT" in out.stdout, out.stdout + out.stderr
    admin_view = api("GET", f"/v1/reports/weekly-revenue/{r['id']}", tokens["admin"]).json()
    analyst_view = api("GET", f"/v1/reports/weekly-revenue/{r['id']}", tokens["analyst"]).json()
    assert "notifications" in admin_view and "notifications" not in analyst_view
    assert any(n["recipient"] == RECIPIENT and n["status"] == "SENT" for n in admin_view["notifications"])
    assert RECIPIENT not in json.dumps(analyst_view)
    assert emails_for(r["week_label"]), "l'e-mail est bien dans le serveur de capture"


# ---- publication par révisions : niveau base, sans Spark ------------------------------------------------------------------------------------------
@pytest.fixture()
def past_week():
    """Une semaine très ancienne (2020-01-06) réservée aux tests de publication : aucune donnée réelle n'est touchée, tout est nettoyé."""
    def clean():
        with pg_superuser() as c:
            c.execute("SET search_path = analytics")
            c.execute("DELETE FROM weekly_revenue_reports WHERE week_start = '2020-01-06'")
            c.commit()
    clean()
    yield dag_periods.period_for_week(date(2020, 1, 6))
    clean()


def make_report(period, gross=100000, refunds=0, note="v1"):
    days = [d.isoformat() for d in period.local_days()]
    m = {"by_provider": [{"currency": "EUR", "provider": "SIMULATED", "gross_cents": gross, "gross_count": 2, "refund_cents": refunds, "refund_count": 1 if refunds else 0}],
         "by_day": [{"day": days[0], "currency": "EUR", "gross_cents": gross, "refund_cents": refunds, "paid_orders": 2}], "sales": [{"currency": "EUR", "sales_cents": gross}],
         "paid_orders": [{"currency": "EUR", "n": 2}], "created_orders": [{"currency": "EUR", "n": 2}], "declined": [], "quality": {},
         "pilotage": {"repairs": {}, "low_stock_raised_in_week": 0, "snapshot": {"active_low_stock": 1, "critical_low_stock": 0}, "deliveries": {"available": False, "reason": note}}}
    return definitions.assemble(period.label, days, m)


def publish(conn, period, report, run="test-run"):
    return store.publish_report(conn, period=period, report=report, run_id=run, trigger_kind="MANUAL", requested_by="tst", curated_version=1, fresh_until=None, calc_version=definitions.CALC_VERSION)


def test_the_publication_creates_then_keeps_then_revises(past_week):
    with pg_connect("analytics_writer") as c:
        first = publish(c, past_week, make_report(past_week))
        same = publish(c, past_week, make_report(past_week), run="relance")
        fixed = publish(c, past_week, make_report(past_week, gross=120000), run="correction")
        again = publish(c, past_week, make_report(past_week, gross=120000), run="relance-2")
    assert (first.outcome, first.revision) == ("CREATED", 1)
    assert (same.outcome, same.report_id) == ("UNCHANGED", first.report_id), "mêmes chiffres : rien n'est créé"
    assert (fixed.outcome, fixed.revision) == ("REVISED", 2) and fixed.change_summary["fields"]["gross_paid_cents"] == {"before": 100000, "after": 120000, "delta": 20000}
    assert (again.outcome, again.report_id) == ("UNCHANGED", fixed.report_id)
    with pg_superuser() as c:
        rows = c.execute("SELECT revision, status, supersedes_id, last_run_id FROM analytics.weekly_revenue_reports WHERE week_start = '2020-01-06' ORDER BY revision").fetchall()
    assert [(r[0], r[1]) for r in rows] == [(1, "SUPERSEDED"), (2, "CURRENT")] and rows[1][2] == first.report_id and rows[1][3] == "relance-2"


def test_concurrent_publications_of_the_same_week_never_create_a_silent_duplicate(past_week):
    results: list = []
    barrier = threading.Barrier(6)

    def worker(i):
        with pg_connect("analytics_writer") as c:
            barrier.wait()
            results.append(publish(c, past_week, make_report(past_week), run=f"w{i}"))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    [t.start() for t in threads]
    [t.join(60) for t in threads]
    assert sorted(r.outcome for r in results) == ["CREATED"] + ["UNCHANGED"] * 5, [r.outcome for r in results]
    with pg_superuser() as c:
        assert c.execute("SELECT count(*), count(*) FILTER (WHERE status = 'CURRENT') FROM analytics.weekly_revenue_reports WHERE week_start = '2020-01-06'").fetchone() == (1, 1)


def test_the_database_refuses_inconsistent_reports(past_week):
    report = make_report(past_week)
    with pg_connect("analytics_writer") as c:
        res = publish(c, past_week, report)
        with pytest.raises(Exception, match="check|violates"):
            c.execute("UPDATE analytics.weekly_revenue_reports SET net_cash_cents = net_cash_cents + 1 WHERE id = %s", (res.report_id,))
        c.rollback()
        with pytest.raises(Exception, match="duplicate key|unique"):
            c.execute("INSERT INTO analytics.weekly_revenue_reports (week_start, week_label, period_start, period_end, revision, status, currency, gross_paid_cents, refunds_cents, net_cash_cents, "
                      "sales_cents, paid_orders, created_orders, declined_attempts, detail, fingerprint, calc_version, curated_version, run_id, trigger_kind, last_run_id) "
                      "SELECT week_start, week_label, period_start, period_end, 9, 'CURRENT', currency, gross_paid_cents, refunds_cents, net_cash_cents, sales_cents, paid_orders, created_orders, "
                      "declined_attempts, detail, fingerprint, calc_version, curated_version, run_id, trigger_kind, last_run_id FROM analytics.weekly_revenue_reports WHERE id = %s", (res.report_id,))
        c.rollback()


def test_one_email_per_revision_and_recipient_with_retry_after_failure_and_no_resend(past_week, monkeypatch):
    sent: list = []
    outcomes = iter([RuntimeError("serveur injoignable")])

    def fake_send(msg):
        err = next(outcomes, None)
        if err:
            raise err
        sent.append((msg["To"], msg["Subject"]))

    monkeypatch.setattr(notify, "send", fake_send)
    monkeypatch.setenv("REPORT_RECIPIENTS", "tst-a@reloop.example")
    with pg_connect("analytics_writer") as c:
        res = publish(c, past_week, make_report(past_week))
        store.save_files(c, res.report_id, exports.build_all(store.load_report(c, res.report_id)))
        report = store.load_report(c, res.report_id)
        with pytest.raises(RuntimeError, match="sera retent"):
            notify.notify(c, res.report_id, report, "NEW", None)
        assert store.notification_status(c, res.report_id, "tst-a@reloop.example") == "FAILED" and not sent, "un échec est enregistré, le rapport reste publié"
        assert notify.notify(c, res.report_id, report, "NEW", None) == [{"recipient": "tst-a@reloop.example", "status": "SENT"}]
        assert notify.notify(c, res.report_id, report, "NEW", None) == [{"recipient": "tst-a@reloop.example", "status": "SKIPPED_ALREADY_SENT"}]
        revised = publish(c, past_week, make_report(past_week, gross=130000), run="correction")
        store.save_files(c, revised.report_id, exports.build_all(store.load_report(c, revised.report_id)))
        rev = store.load_report(c, revised.report_id)
        notify.notify(c, revised.report_id, rev, "REVISION", rev["change_summary"])
    assert len(sent) == 2 and "(correction)" in sent[1][1] and "révision 2" in sent[1][1] and "(correction)" not in sent[0][1]
    msg = notify.build_message(rev, "REVISION", rev["change_summary"], "x@y.test", {})
    body = msg.get_content()
    assert "REMPLACE la révision 1" in body and "gross_paid_cents" in body and "Paiements simulés" in body


def test_without_recipients_nothing_is_sent_and_the_state_says_so(past_week, monkeypatch):
    monkeypatch.delenv("REPORT_RECIPIENTS", raising=False)
    monkeypatch.setattr(notify, "send", lambda m: pytest.fail("aucun e-mail ne doit partir sans destinataire configuré"))
    with pg_connect("analytics_writer") as c:
        res = publish(c, past_week, make_report(past_week))
        assert notify.notify(c, res.report_id, store.load_report(c, res.report_id), "NEW", None) == [{"recipient": "-", "status": "NOT_CONFIGURED"}]


def test_a_real_transport_refuses_demonstration_addresses_and_requires_a_configured_server(monkeypatch):
    monkeypatch.setenv("REPORT_NOTIFY_TRANSPORT", "smtp")
    monkeypatch.delenv("REPORT_SMTP_HOST", raising=False)
    msg = notify.build_message({"week_label": "2026-W50", "week_start": "2026-12-07", "revision": 1, "gross_paid_cents": 1, "refunds_cents": 0, "net_cash_cents": 1, "paid_orders": 1,
                                "avg_basket_cents": 1, "computed_at": datetime.now(UTC), "run_id": "r", "calc_version": "v", "curated_version": 1}, "NEW", None, "demo@reloop.example", {})
    with pytest.raises(RuntimeError, match="NOT_CONFIGURED"):
        notify.send(msg)
    monkeypatch.setenv("REPORT_SMTP_HOST", "smtp.invalide.test")
    with pytest.raises(RuntimeError, match="REFUSED"):
        notify.send(msg)
