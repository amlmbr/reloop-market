"""Génère les figures du dossier technique (SVG, puis PNG via Chromium/Playwright) : architecture, Saga, zones du lac, modèle de données.
Sources versionnées : modifier ce fichier puis relancer `python docs/dossier/build_figures.py` (le rendu PNG exige `npm ci` et le navigateur Playwright).
"""
from __future__ import annotations

import html
import subprocess
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)
INK, MUTED, BG = "#172033", "#566176", "#F7F8FC"
ACC, TEAL, LIME, RED = "#6D4AFF", "#0B6B5E", "#DFFF70", "#B91C1C"


class Svg:
    def __init__(self, w: int, h: int, title: str):
        self.w, self.h, self.parts = w, h, []
        self.parts.append(f'<rect width="{w}" height="{h}" fill="#FFFFFF"/>')
        self.text(24, 34, title, 22, INK, "700")

    def box(self, x, y, w, h, title, lines=(), fill="#FFFFFF", stroke=INK, tcolor=INK, rx=10):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="2"/>')
        self.text(x + w / 2, y + 22 if lines else y + h / 2 + 4, title, 14 if lines or len(title) < 45 else 11.5, tcolor, "700" if lines or len(title) < 45 else "600", "middle")
        for i, ln in enumerate(lines):
            self.text(x + w / 2, y + 42 + i * 16, ln, 11.5, MUTED if tcolor == INK else tcolor, "400", "middle")

    def group(self, x, y, w, h, label, stroke="#9AA3B8"):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="none" stroke="{stroke}" stroke-width="1.5" stroke-dasharray="7 5"/>')
        self.text(x + 12, y + 20, label, 12.5, MUTED, "700")

    def text(self, x, y, s, size=12, color=INK, weight="400", anchor="start"):
        self.parts.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}" font-family="Segoe UI, Arial, sans-serif">{html.escape(s)}</text>')

    def arrow(self, x1, y1, x2, y2, label="", color=INK, dashed=False, lx=None, ly=None):
        d = ' stroke-dasharray="6 4"' if dashed else ""
        self.parts.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="2"{d} marker-end="url(#a{color[1:]})"/>')
        if label:
            self.text(lx if lx is not None else (x1 + x2) / 2 + 4, ly if ly is not None else (y1 + y2) / 2 - 5, label, 11, color, "600")

    def save(self, name):
        colors = {INK, ACC, TEAL, RED, MUTED}
        defs = "".join(f'<marker id="a{c[1:]}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{c}"/></marker>' for c in colors)
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}"><defs>{defs}</defs>{"".join(self.parts)}</svg>'
        (OUT / f"{name}.svg").write_text(svg, encoding="utf-8")


def architecture():
    s = Svg(1180, 640, "Architecture cible : cinq couches (flux métier en trait plein, flux de données en pointillés)")
    s.group(20, 50, 1140, 90, "1. Consommateurs")
    s.box(60, 80, 230, 48, "Boutique (Expo / web)", ["réparateurs clients"], fill="#ECE8FF")
    s.box(330, 80, 230, 48, "Back-office (Expo / web)", ["équipe interne, 5 onglets + extensions"], fill="#ECE8FF")
    s.box(600, 80, 230, 48, "Keycloak (OIDC, PKCE, JWT)", ["identité, rôles, thème"], fill="#FFF7CC")
    s.box(870, 80, 250, 48, "Grafana · Prometheus · Tempo", ["santé, métriques, traces"], fill="#E5F6F2")
    s.group(20, 160, 1140, 70, "2. Passerelle")
    s.box(330, 178, 500, 44, "api-gateway (NGINX + gateway-auth-service) : JWT, limitation d'appels, routage /v1", [], fill="#DBEAFE")
    s.group(20, 250, 1140, 150, "3. Services (un propriétaire par donnée)")
    for i, (t, l) in enumerate([("orders", ["Saga, idempotence", "outbox"]), ("stock", ["réservation,", "exemplaires, gRPC"]), ("payment", ["paiement simulé"]), ("catalog", ["GraphQL, MongoDB"]),
                                  ("repairs", ["correspondance,", "achats, prévision"]), ("insights", ["indicateurs, alertes"]), ("assistant", ["assistants, rapports,", "réceptions"]), ("auth", ["façade Keycloak"])]):
        s.box(35 + i * 140, 282, 130, 100, t, l)
    s.text(310, 396, "gRPC interne (TLS mutuel) : repairs et catalog → stock", size=11, anchor="middle")
    s.group(20, 420, 560, 200, "4. Stockage transactionnel")
    s.box(40, 455, 250, 70, "PostgreSQL 16", ["schémas orders · inventory · payments", "repairs · analytics · assistant"], fill="#DBEAFE")
    s.box(310, 455, 250, 70, "MongoDB 7", ["reloop_catalog.catalog", "attributs variables par catégorie"], fill="#DCFCE7")
    s.box(40, 545, 520, 55, "Sauvegarde / restauration testées · EXPLAIN avant/après · partitionnement mensuel", [], fill="#F7F8FC")
    s.group(600, 420, 560, 200, "5. Temps réel et lac de données")
    s.box(615, 455, 120, 70, "outbox-relay", ["au moins une fois"])
    s.box(750, 455, 120, 70, "Kafka", ["3 topics × 3", "partitions"], fill="#FFE4E6")
    s.box(885, 455, 130, 70, "Spark Streaming", ["fenêtres, watermark", "checkpoints"], fill="#FFF7CC")
    s.box(1030, 455, 115, 70, "MinIO + Delta", ["raw · staging", "curated · conso."], fill="#E5F6F2")
    s.box(615, 545, 530, 55, "PostgreSQL analytics (idempotent) → insights-service → passerelle → tableau de bord", [], fill="#F7F8FC")
    s.arrow(175, 128, 475, 178, "")
    s.arrow(445, 128, 520, 178, "")
    s.arrow(580, 222, 580, 250, "REST + GraphQL")
    s.arrow(100, 382, 140, 455, "SQL", dashed=False)
    s.arrow(520, 382, 450, 455, "")
    s.arrow(735, 490, 750, 490, color=ACC, dashed=True)
    s.arrow(870, 490, 885, 490, color=ACC, dashed=True)
    s.arrow(1015, 490, 1030, 490, color=ACC, dashed=True)
    s.arrow(1000, 400, 690, 455, "outbox des services", color=ACC, dashed=True, lx=800, ly=420)
    s.save("architecture")


def saga():
    s = Svg(1180, 520, "Commande : Saga orchestrée, idempotente, avec compensation")
    xs = {"Client": 100, "orders-service": 430, "catalog": 680, "stock": 890, "payment": 1090}
    for name, x in xs.items():
        s.box(x - 75, 55, 150, 38, name, [], fill="#ECE8FF" if name == "Client" else "#FFFFFF")
        s.parts.append(f'<line x1="{x}" y1="93" x2="{x}" y2="500" stroke="#9AA3B8" stroke-width="1.5" stroke-dasharray="4 4"/>')
    steps = [("Client", "orders-service", "POST /v1/orders + Idempotency-Key", 125, INK), ("orders-service", "orders-service", "écrit commande + lignes + saga (1 transaction)", 155, MUTED),
             ("orders-service", "catalog", "prix de chaque pièce (GraphQL)", 185, INK), ("orders-service", "stock", "réserve (clé déterministe)", 215, INK),
             ("orders-service", "payment", "paiement (clé déterministe)", 255, INK), ("payment", "orders-service", "refus", 285, RED),
             ("orders-service", "stock", "COMPENSATION : libère la réservation", 315, RED), ("orders-service", "orders-service", "commande « paiement refusé » + événement (outbox)", 345, MUTED),
             ("orders-service", "Client", "réponse : statut réel (jamais un faux succès)", 385, INK), ("Client", "orders-service", "même clé rejouée : même réponse, aucun 2e paiement", 435, ACC)]
    for a, b, label, y, col in steps:
        if a == b:
            s.text(xs[a] + 8, y, label, 11.5, col, "600")
        else:
            s.arrow(xs[a], y, xs[b], y, "", col)
            s.text(min(xs[a], xs[b]) + 8, y - 6, label, 11.5, col, "600")
    s.save("saga")


def lake():
    s = Svg(1180, 400, "Lac de données : quatre zones, Delta Lake sur MinIO (S3)")
    zones = [("RAW", ["copie brute des événements", "tels que reçus de Kafka", "jamais modifiée"], "#E5E7EB"), ("STAGING", ["validation (JSON, UUID, type, version)", "lignes invalides → quarantaine", "avec la liste des motifs"], "#FEF3C7"),
             ("CURATED", ["événements propres, dédupliqués", "par event_id (au plus une fois)", "Delta : voyage dans le temps"], "#DCFCE7"), ("CONSUMPTION", ["agrégats par minute, stock, alertes", "MERGE sur la clé naturelle", "→ PostgreSQL analytics"], "#DBEAFE")]
    for i, (t, lines, f) in enumerate(zones):
        x = 30 + i * 285
        s.box(x, 100, 250, 150, t, lines, fill=f)
        if i < 3:
            s.arrow(x + 250, 175, x + 285, 175, "", ACC)
    s.box(30, 290, 1115, 70, "Garanties : livraison au moins une fois + écritures idempotentes (txnAppId/txnVersion, MERGE, ON CONFLICT) = effet exactement une fois ; watermark 10 min ; reprise au checkpoint après arrêt brutal", [], fill="#F7F8FC")
    s.save("lake")


def model():
    s = Svg(1180, 560, "Données : un schéma PostgreSQL par service + MongoDB pour le catalogue")
    s.group(20, 55, 540, 220, "schéma orders (orders-service)")
    s.box(40, 85, 150, 60, "customers", ["id, company_name, email…", "auth_subject (Keycloak)"])
    s.box(220, 85, 150, 60, "orders", ["id, customer_id, status", "total_cents, version"])
    s.box(400, 85, 140, 60, "order_items", ["order_id, product_id", "unit_price_cents"])
    s.box(40, 175, 200, 80, "saga_instances", ["état, étapes faites, reprise", "outbox_events, idempotency_keys"], fill="#F7F8FC")
    s.box(280, 175, 260, 80, "order_status_history", ["append-only : qui, quand, de→vers"], fill="#F7F8FC")
    s.arrow(190, 115, 220, 115, "", INK)
    s.arrow(400, 115, 370, 115, "", INK)
    s.group(580, 55, 580, 220, "schéma inventory (stock-service)")
    s.box(600, 85, 130, 60, "warehouses", ["capacity_units"])
    s.box(760, 85, 130, 60, "stock", ["on_hand, reserved", "réservé ≤ physique (CHECK)"])
    s.box(920, 85, 220, 60, "reservations (+ items)", ["order_id XOR repair_id", "libération unique"])
    s.box(600, 175, 250, 80, "units · quality_checks · unit_events", ["exemplaire physique, grade, historique"], fill="#F7F8FC")
    s.box(880, 175, 260, 80, "stock_movements", ["partitionnée par mois (12 partitions)"], fill="#F7F8FC")
    s.arrow(760, 115, 730, 115, "", INK)
    s.group(20, 300, 340, 120, "schéma payments (payment-service)")
    s.box(40, 330, 140, 70, "payments", ["order_id, amount_cents", "status"])
    s.box(200, 330, 140, 70, "payment_attempts", ["tentatives, motif de refus"])
    s.group(380, 300, 380, 120, "schéma repairs (repairs-service)")
    s.box(400, 330, 160, 70, "repair_requests", ["modèle, symptôme, budget"])
    s.box(580, 330, 160, 70, "repair_proposals", ["score + explication"])
    s.group(780, 300, 380, 120, "MongoDB : reloop_catalog.catalog")
    s.box(800, 330, 340, 70, "document produit", ["product_id (unique), name, category, price_cents,", "status, tags, attributes{…variables}, compatibility[]"], fill="#DCFCE7")
    s.text(40, 450, "Liens applicatifs (aucune clé étrangère entre bases) : order_items.product_id ↔ catalog.product_id ; stock.product_id ↔ catalog.product_id ; payments.order_id ↔ orders.id ;", 12, RED, "600")
    s.text(40, 470, "reservations.order_id / repair_id ↔ orders / repair_requests. Chaque service n'a accès qu'à son schéma (rôle SQL dédié) ; ces liens sont vérifiés par appel d'API.", 12, RED, "600")
    s.text(40, 505, "Prix en centimes (entiers) dans les deux bases · dates en UTC · quantités contrôlées par CHECK · migrations Flyway jamais modifiées après application.", 12, MUTED, "600")
    s.save("model")


if __name__ == "__main__":
    for f in (architecture, saga, lake, model):
        f()
    shot = Path(__file__).with_name("render_figures.mjs")
    r = subprocess.run(["node", str(shot)], cwd=Path(__file__).resolve().parents[2] / "tests" / "e2e", capture_output=True, text=True)
    print(r.stdout.strip() or r.stderr.strip()[-300:])
    sys.exit(r.returncode)
