#!/usr/bin/env python3
"""FAUX serveur Stripe LOCAL (bibliothèque standard seulement) pour essayer le paiement SANS compte ni clé Stripe.

CE N'EST PAS STRIPE : il imite la forme de l'API Checkout (sessions, remboursements) et une page de paiement hébergée, avec les cartes de test connues :
  4242 4242 4242 4242 -> paiement accepté ; 4000 0000 0000 9995 -> fonds insuffisants ; 4000 0000 0000 0002 -> carte refusée ; autre numéro -> carte invalide.
Il sert à vérifier TOUT le circuit de ReLoop (session, page de paiement, retour, relecture, remboursement) hors ligne. La preuve avec le vrai Stripe (mode test)
demande les clés de test du compte Stripe de l'utilisateur : voir docs/adr/ADR-030-paiement-stripe-mode-test.md.

    docker compose --profile core --profile stripe-stub up -d stripe-stub      # écoute 127.0.0.1:19095
    (payment-service : RELOOP_PAYMENT_PROVIDER=stripe STRIPE_SECRET_KEY=sk_test_stub STRIPE_API_BASE_URL=http://stripe-stub:8095)
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PUBLIC = os.environ.get("STUB_PUBLIC_URL", "http://localhost:19095").rstrip("/")
LOCK = threading.Lock()
SESSIONS: dict[str, dict] = {}
REFUNDS: dict[str, dict] = {}
IDEMPOTENT: dict[str, tuple[int, dict]] = {}

CARDS = {
    "4242424242424242": None,
    "4000000000009995": "Your card has insufficient funds.",
    "4000000000000002": "Your card was declined.",
}


def session_json(s: dict) -> dict:
    status = "expired" if s["status"] == "open" and time.time() > s["expires_at"] else s["status"]
    return {"id": s["id"], "object": "checkout.session", "url": s["url"] if status == "open" else None, "expires_at": s["expires_at"], "status": status,
            "payment_status": s["payment_status"], "payment_intent": s.get("payment_intent"), "client_reference_id": s["client_reference_id"],
            "amount_total": s["amount"], "currency": s["currency"], "metadata": s["metadata"]}


def page(s: dict, error: str | None = None) -> str:
    amount = f"{s['amount'] / 100:.2f} {s['currency'].upper()}"
    err = f'<p role="alert" style="color:#b00020;font-weight:700">{html.escape(error)}</p>' if error else ""
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Paiement (simulation locale de Stripe)</title>
<style>body{{font-family:system-ui,sans-serif;background:#f6f9fc;margin:0;padding:16px}}main{{max-width:420px;margin:0 auto;background:#fff;border-radius:12px;padding:20px;box-shadow:0 2px 12px #0002}}
input{{width:100%;box-sizing:border-box;font-size:18px;padding:12px;margin:6px 0 14px;border:1px solid #aab;border-radius:8px}}button{{width:100%;font-size:18px;padding:14px;border:0;border-radius:8px;background:#635bff;color:#fff;font-weight:700}}
.banner{{background:#fff4c2;border:1px solid #d9b600;border-radius:8px;padding:8px;font-size:13px;margin-bottom:14px}}a{{color:#635bff}}</style></head><body><main>
<div class="banner">FAUX Stripe local (essai hors ligne) : aucun argent, aucune vraie carte. Carte de test : 4242 4242 4242 4242, date future, CVC au choix.</div>
<h1 style="font-size:20px;margin:0 0 4px">{html.escape(s['product'])}</h1><p style="font-size:28px;margin:0 0 16px"><b>{amount}</b></p>{err}
<form method="post" action="/pay/{s['id']}"><label>Numéro de carte<input name="card" inputmode="numeric" autocomplete="cc-number" placeholder="4242 4242 4242 4242" data-testid="card-number"></label>
<label>Date d'expiration<input name="exp" placeholder="MM / AA" autocomplete="cc-exp"></label><label>CVC<input name="cvc" inputmode="numeric" placeholder="123" autocomplete="cc-csc"></label>
<button type="submit" data-testid="pay-button">Payer {amount}</button></form><p><a href="/cancel/{s['id']}">Retour à la boutique</a></p></main></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # journaux courts, sans corps de requête
        print("stripe-stub", self.command, self.path.split("?")[0], args[1] if len(args) > 1 else "", flush=True)

    # ---- utilitaires ----
    def body(self) -> dict[str, str]:
        n = int(self.headers.get("Content-Length") or 0)
        return {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode("utf-8"), keep_blank_values=True).items()}

    def send_json(self, status: int, data: dict) -> None:
        raw = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def send_html(self, status: int, text: str) -> None:
        raw = text.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def redirect(self, url: str) -> None:
        self.send_response(303)
        self.send_header("Location", url)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def authorized(self) -> bool:
        if (self.headers.get("Authorization") or "").startswith("Bearer sk_test_"):
            return True
        self.send_json(401, {"error": {"type": "invalid_request_error", "message": "Invalid API Key provided (clé de test attendue : sk_test_…)."}})
        return False

    # ---- API ----
    def do_POST(self):
        path = urlparse(self.path).path
        if path.startswith("/pay/"):
            return self.pay(path.rsplit("/", 1)[1])
        if not self.authorized():
            return
        form = self.body()
        idem = self.headers.get("Idempotency-Key")
        with LOCK:
            if idem and idem in IDEMPOTENT:
                st, data = IDEMPOTENT[idem]
                return self.send_json(st, data)
            if path == "/v1/checkout/sessions":
                st, data = self.create_session(form)
            elif path == "/v1/refunds":
                st, data = self.refund(form)
            else:
                st, data = 404, {"error": {"message": "Unrecognized request URL."}}
            if idem and st < 300:
                IDEMPOTENT[idem] = (st, data)
        self.send_json(st, data)

    def create_session(self, f: dict) -> tuple[int, dict]:
        try:
            amount = int(f["line_items[0][price_data][unit_amount]"])
            currency = f["line_items[0][price_data][currency]"]
            expires = int(f["expires_at"])
        except (KeyError, ValueError):
            return 400, {"error": {"message": "Missing required param.", "code": "parameter_missing"}}
        if expires - time.time() < 29 * 60:
            return 400, {"error": {"message": "The `expires_at` timestamp must be at least 30 minutes in the future.", "code": "parameter_invalid_integer"}}
        sid = "cs_test_" + secrets.token_hex(12)
        s = {"id": sid, "url": f"{PUBLIC}/pay/{sid}", "expires_at": expires, "status": "open", "payment_status": "unpaid", "amount": amount, "currency": currency,
             "product": f.get("line_items[0][price_data][product_data][name]", "Paiement"), "client_reference_id": f.get("client_reference_id"),
             "metadata": {"order_id": f.get("metadata[order_id]", "")}, "success_url": f["success_url"], "cancel_url": f["cancel_url"]}
        SESSIONS[sid] = s
        return 200, session_json(s)

    def refund(self, f: dict) -> tuple[int, dict]:
        pi = f.get("payment_intent", "")
        s = next((x for x in SESSIONS.values() if x.get("payment_intent") == pi), None)
        if not s or s["payment_status"] != "paid":
            return 400, {"error": {"message": f"No such payment_intent: '{pi}'", "code": "resource_missing"}}
        if s.get("refunded"):
            return 400, {"error": {"message": "Charge has already been refunded.", "code": "charge_already_refunded"}}
        s["refunded"] = True
        rid = "re_test_" + secrets.token_hex(10)
        REFUNDS[rid] = {"payment_intent": pi}
        return 200, {"id": rid, "object": "refund", "status": "succeeded", "payment_intent": pi, "amount": s["amount"]}

    def do_GET(self):
        path = urlparse(self.path).path
        m = re.fullmatch(r"/v1/checkout/sessions/(cs_test_\w+)", path)
        if m:
            if not self.authorized():
                return
            s = SESSIONS.get(m.group(1))
            return self.send_json(200, session_json(s)) if s else self.send_json(404, {"error": {"message": "No such checkout.session", "code": "resource_missing"}})
        m = re.fullmatch(r"/pay/(cs_test_\w+)", path)
        if m:
            s = SESSIONS.get(m.group(1))
            if not s or session_json(s)["status"] != "open":
                return self.send_html(410, "<p>Cette session de paiement n'est plus valable.</p>")
            return self.send_html(200, page(s))
        m = re.fullmatch(r"/cancel/(cs_test_\w+)", path)
        if m and m.group(1) in SESSIONS:
            return self.redirect(SESSIONS[m.group(1)]["cancel_url"])
        if path == "/health":
            return self.send_json(200, {"ok": True, "sessions": len(SESSIONS)})
        self.send_json(404, {"error": {"message": "Unrecognized request URL."}})

    def pay(self, sid: str) -> None:
        form = self.body()
        with LOCK:
            s = SESSIONS.get(sid)
            if not s or session_json(s)["status"] != "open":
                return self.send_html(410, "<p>Cette session de paiement n'est plus valable.</p>")
            digits = re.sub(r"\D", "", form.get("card", ""))
            if digits not in CARDS:
                return self.send_html(200, page(s, "Your card number is invalid."))
            if CARDS[digits]:
                return self.send_html(200, page(s, CARDS[digits]))
            s["status"], s["payment_status"], s["payment_intent"] = "complete", "paid", "pi_test_" + secrets.token_hex(12)
            target = s["success_url"].replace("{CHECKOUT_SESSION_ID}", sid)
        self.redirect(target)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8095)
    ap.add_argument("--host", default="0.0.0.0")   # dans un conteneur : le port est publié sur 127.0.0.1 seulement par Compose
    a = ap.parse_args()
    print(f"FAUX Stripe local sur {a.host}:{a.port} (adresse publique {PUBLIC})", flush=True)
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()
