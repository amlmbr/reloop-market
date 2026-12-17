"""Jeu de données SYNTHÉTIQUE déterministe de ReLoop Market (aucune connexion base ici).

Tout est calculé par simulation chronologique d'un historique (2026-09-01 -> 2026-11-01) :
les quantités de stock, les réservations, les paiements, les mouvements et les événements découlent
des mêmes commandes, donc restent cohérents entre eux. Rien n'est écrit « à la main » comme résultat :
les KPI ne sont PAS préremplis, ils seront recalculés par les pipelines à partir des événements d'outbox.

Même graine => même jeu. Les identifiants produit (1001..1030) sont partagés entre MongoDB et PostgreSQL.
Le projet ne se limite pas aux machines à café : `build_extra_sector_products()` ajoute un catalogue (pompes, cartes électroniques,
moteurs, capteurs, accessoires — mêmes catégories génériques) pour l'EMBARQUÉ AUTOMOBILE et l'EMBARQUÉ AÉRONAUTIQUE, identifiants 1031+.
Catalogue + stock + mouvements (donc conforme à `test_stock_equals_sum_of_movements`) ; AUCUNE commande/réservation/paiement n'est
simulée pour ces références (le moteur de simulation chronologique, plus bas, reste dédié au jeu café pour ne rien changer à son historique).
"""
from __future__ import annotations

import heapq
import math
import random
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import photos  # noqa: E402  (photos illustratives des familles de pièces : docs/assets/photo-manifest.csv)

SEED = 20261101
ANCHOR = datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc)       # « maintenant » du jeu de données
OPENING = datetime(2026, 9, 1, 6, 0, tzinfo=timezone.utc)        # réceptions initiales
ARCHIVE_DATE = datetime(2026, 10, 20, 9, 0, tzinfo=timezone.utc) # archivage du produit 1028
RESERVATION_TTL = timedelta(minutes=30)
NS = uuid.UUID("5a1d3c7e-0b1f-4f7e-9a53-72656c6f6f70")           # espace de noms des UUID v5

TARGET_FILL = {"LYO": 0.62, "LIL": 0.935, "MRS": 0.38}           # taux de remplissage visés (LIL > 90 % : saturation)


def uid(*parts: object) -> uuid.UUID:
    return uuid.uuid5(NS, ":".join(str(p) for p in parts))


# --------------------------------------------------------------------------------------------------
# Catalogue
# --------------------------------------------------------------------------------------------------
CATEGORY_PLAN = [  # (catégorie, préfixe SKU, nombre, plage de prix en centimes)
    ("pump", "PMP", 8, (4500, 12500)),
    ("electronic_board", "BRD", 7, (9000, 42000)),
    ("motor", "MOT", 4, (6000, 25000)),
    ("sensor", "SNS", 6, (1200, 6000)),
    ("accessory", "ACC", 5, (500, 4000)),
]
EQUIPMENT_MODELS = ["BrewPro 200", "BrewPro 350", "EspressoLine X2", "EspressoLine X4", "CaféMaster 8", "Barista Duo"]
LABELS = {
    "pump": ["Pompe vibratoire", "Pompe rotative", "Pompe de circulation", "Pompe doseuse"],
    "electronic_board": ["Carte de commande", "Carte d'alimentation", "Carte d'affichage", "Carte de puissance"],
    "motor": ["Moteur de broyeur", "Moteur de pompe", "Moteur de ventilation", "Motoréducteur"],
    "sensor": ["Capteur de température", "Capteur de pression", "Capteur de niveau", "Capteur de débit", "Sonde NTC", "Capteur de présence"],
    "accessory": ["Joint de groupe", "Filtre de rechange", "Kit de détartrage", "Support de portafiltre", "Raccord inox"],
}



# --------------------------------------------------------------------------------------------------
# Autres secteurs (catalogue seul : mêmes 5 catégories génériques de pièces, compatibles avec de nouveaux
# modèles d'équipement EMBARQUÉ AUTOMOBILE et EMBARQUÉ AÉRONAUTIQUE). Noms d'équipement et de pièces FICTIFS
# (aucune marque ni référence réelle), au même titre que les modèles « BrewPro »/« EspressoLine » du café.
# --------------------------------------------------------------------------------------------------
SECTORS = {
    "automobile": {
        "sku_prefix": "AUT",
        "desc_noun": "Pièce automobile",
        "tags": ("automobile", "véhicule léger", "pièce détachée auto"),
        "equipment_models": ["Citadine E-Compact 1", "Berline H-Drive 4", "Utilitaire U-Van 6", "SUV Crossover X5"],
        "labels": {
            "pump": ["Pompe de direction assistée", "Pompe à huile", "Pompe de refroidissement", "Pompe à carburant"],
            "electronic_board": ["Calculateur moteur (ECU)", "Calculateur de boîte de vitesses", "Calculateur ABS/ESP", "Boîtier de servitude électronique"],
            "motor": ["Moteur de lève-vitre", "Moteur d'essuie-glace", "Moteur de ventilateur de refroidissement", "Servomoteur de direction"],
            "sensor": ["Capteur de vitesse de roue (ABS)", "Capteur de pression des pneus", "Capteur de température moteur", "Capteur de position vilebrequin"],
            "accessory": ["Connecteur de faisceau électrique", "Durite hydraulique", "Kit de fixation calculateur", "Boîtier de jonction"],
        },
        "price_cents": {"pump": (8000, 25000), "electronic_board": (15000, 60000), "motor": (9000, 30000), "sensor": (2000, 9000), "accessory": (800, 6000)},
    },
    "aeronautique": {
        "sku_prefix": "AER",
        "desc_noun": "Pièce aéronautique",
        "tags": ("aéronautique", "aviation légère", "pièce détachée aéro"),
        "equipment_models": ["Monomoteur Trainer T1", "BizJet Light L2", "Hélicoptère Utilitaire U3", "Turbopropulseur Régional R4"],
        "labels": {
            "pump": ["Pompe hydraulique de commande de vol", "Pompe à carburant haute pression", "Pompe de gavage", "Pompe de dégivrage"],
            "electronic_board": ["Calculateur de gestion moteur (FADEC)", "Calculateur de pilote automatique", "Calculateur avionique de bord", "Module de gestion électrique"],
            "motor": ["Servomoteur de gouverne", "Moteur d'actionneur de volet", "Moteur de train d'atterrissage", "Moteur de ventilation avionique"],
            "sensor": ["Capteur de pression cabine", "Capteur de température réacteur", "Capteur Pitot", "Capteur de position de gouverne"],
            "accessory": ["Connecteur étanche aéronautique", "Joint hydraulique haute pression", "Faisceau de câblage blindé", "Support antivibratoire"],
        },
        "price_cents": {"pump": (20000, 80000), "electronic_board": (40000, 150000), "motor": (25000, 90000), "sensor": (5000, 25000), "accessory": (1500, 12000)},
    },
}
EXTRA_ITEMS_PER_CATEGORY = 2   # par secteur ; mêmes 5 catégories que le café (pump, electronic_board, motor, sensor, accessory)


# Descripteurs commerciaux (secteur, famille d'équipement, marque, référence fabricant). Marques et familles FICTIVES, comme les modèles d'équipement.
SECTOR_DESCRIPTORS = {
    "automobile": {"sector": "automotive", "equipment_family": "Véhicule léger et utilitaire", "brand": "Véloce"},
    "aeronautique": {"sector": "aeronautics", "equipment_family": "Aviation légère et régionale", "brand": "Aerolis"},
    "cafe": {"sector": "industrial", "equipment_family": "Machine à café professionnelle (jeu historique)", "brand": None},
}


def commercial_descriptors(sector_key: str, attrs: dict, models: list[str]) -> dict:
    """Champs facultatifs ajoutés au document catalogue. Le café (jeu historique) est rangé en « industriel » ; sa marque est celle du premier modèle compatible."""
    d = dict(SECTOR_DESCRIPTORS[sector_key])
    if d["brand"] is None:
        d["brand"] = models[0].split(" ")[0] if models else None
    if attrs.get("manufacturer_reference"):
        d["manufacturer_ref"] = attrs["manufacturer_reference"]
    return {k: v for k, v in d.items() if v}


def build_extra_sector_products(start_id: int = 1031) -> list[dict]:
    """Catalogue ADDITIF (RNG dédiée, SEED+500 : ne consomme jamais l'aléa du jeu café, donc ne change rien à son historique simulé)."""
    rng = random.Random(SEED + 500)
    out: list[dict] = []
    pid = start_id - 1
    for sector_key, sec in SECTORS.items():
        for cat, prefix, _, _ in CATEGORY_PLAN:
            lo, hi = sec["price_cents"][cat]
            for n in range(1, EXTRA_ITEMS_PER_CATEGORY + 1):
                pid += 1
                label = sec["labels"][cat][(n - 1) % len(sec["labels"][cat])]
                attrs = _attributes(rng, cat)
                models = rng.sample(sec["equipment_models"], k=rng.randint(1, 2))
                created = OPENING - timedelta(days=rng.randint(5, 60))
                out.append({
                    "product_id": pid,
                    "sku": f"RL-{sec['sku_prefix']}{prefix}-{n:04d}",
                    "name": f"{label} réf. {sec['sku_prefix']}{prefix}{n:02d}",
                    "category": cat,
                    "description": f"{sec['desc_noun']} contrôlée, issue du réemploi ou reconditionnée. Donnée de démonstration synthétique.",
                    "tags": sorted({cat, rng.choice(["réemploi", "reconditionné", "testé"]), *sec["tags"]}),
                    "price_cents": int(round(rng.randint(lo, hi), -1)) or 10,
                    "currency": "EUR",
                    "status": "active",
                    "lifecycle": "published",
                    "condition": rng.choice(["refurbished", "reused_tested", "new_surplus"]),
                    "attributes": attrs,
                    "compatibility": [{"equipment_model": m, "validated": rng.random() < 0.8, "source": "fiche technique synthétique",
                                       "verified_at": created + timedelta(days=3)} for m in models],
                    **commercial_descriptors(sector_key, attrs, models),
                    "images": photos.images_for(SECTOR_DESCRIPTORS[sector_key]["sector"], cat, label),   # photo illustrative d'une FAMILLE, ou aucune image (« Photo indisponible »)
                    "documents": [],
                    "published_at": created + timedelta(days=2),
                    "archived_at": None,
                    "created_at": created,
                    "updated_at": created + timedelta(days=2),
                    "indexed_at": None,
                    "version": 1,
                    "is_synthetic": True,   # le secteur ("automobile"/"aéronautique") est repérable via `tags` : le validateur Mongo interdit tout champ hors schéma (additionalProperties=false)
                })
                _coherent(out[-1], label)
    return out


def _attributes(rng: random.Random, cat: str) -> dict:
    if cat == "pump":
        return {"voltage": rng.choice([24, 230]), "flow_rate": rng.choice([120, 150, 200, 240]),
                "pressure": rng.choice([15, 19]),
                "dimensions": {"length_mm": rng.randint(70, 130), "width_mm": rng.randint(40, 70), "height_mm": rng.randint(40, 70)}}
    if cat == "electronic_board":
        return {"manufacturer_reference": f"MR-{rng.randint(1000, 9999)}", "connectors": rng.choice([["J1", "J2"], ["J1", "J2", "J3"], ["CN4"]]),
                "revision": rng.choice(["A", "B", "C", "2.1", "3.0"])}
    if cat == "motor":
        return {"voltage": rng.choice([24, 230]), "power_w": rng.choice([60, 120, 250, 400]), "rotation_speed_rpm": rng.choice([1400, 2800, 3000])}
    if cat == "sensor":
        return {"measurement_type": rng.choice(["temperature", "pressure", "level", "flow", "presence"]),
                "range": rng.choice(["0-120 °C", "0-20 bar", "0-500 mL/s", "binary"]), "power_supply": rng.choice(["5 V", "12 V", "24 V"])}
    return {"accessory_type": rng.choice(["joint", "filtre", "kit", "support", "raccord"])}


# Cohérence des données de démonstration (2026-12-17). Les références sont FICTIVES : aucune fiche technique n'atteste une tension, un débit, une pression, une puissance, une vitesse, une plage
# ou des dimensions. Ces valeurs, tirées au hasard, sont laissées NON RENSEIGNÉES (None). Ne reste que ce que le libellé prouve (grandeur mesurée, type d'accessoire) et les identifiants
# fictifs de carte. Les tirages aléatoires sont conservés tels quels pour ne rien changer d'autre au jeu (prix, états, historique simulé).
_MEASURES = (("température", "temperature"), ("ntc", "temperature"), ("pression", "pressure"), ("pitot", "pressure"), ("niveau", "level"), ("débit", "flow"),
             ("présence", "presence"), ("vitesse", "speed"), ("position", "position"))
_STATES = {"refurbished": ("Pièce reconditionnée", "reconditionné"), "reused_tested": ("Pièce de réemploi testée", "réemploi"), "new_surplus": ("Pièce neuve de surplus", "neuf de surplus")}


def documented_attributes(category: str, label: str, generated: dict) -> dict:
    if category == "sensor":
        return {"measurement_type": next(m for word, m in _MEASURES if word in label.lower()), "range": None, "power_supply": None}
    if category == "accessory":
        return {"accessory_type": label.split()[0].lower()}
    if category == "electronic_board":
        return {"manufacturer_reference": generated["manufacturer_reference"], "connectors": None, "revision": generated["revision"]}
    return {key: None for key in generated}


# Valeurs générées AVANT cette correction, par référence : le réensemencement ne remplace un champ que s'il porte encore exactement l'une d'elles.
PREVIOUS_GENERATED: dict[str, dict] = {}


def _coherent(product: dict, label: str) -> None:
    """Caractéristiques, description et étiquettes d'état alignées sur le libellé et sur l'état (`condition`) de la référence."""
    sentence, tag = _STATES[product["condition"]]
    PREVIOUS_GENERATED[product["sku"]] = {key: product[key] for key in ("attributes", "description", "tags")}
    product["attributes"] = documented_attributes(product["category"], label, product["attributes"])
    product["description"] = f"{label}. {sentence}. Donnée de démonstration synthétique : une caractéristique non renseignée est inconnue."
    tags = {t for t in product["tags"] if t not in ("réemploi", "reconditionné", "testé")} | {tag}
    if "broyeur" in tags and "broyeur" not in label.lower():
        tags = (tags - {"broyeur"}) | {"machine à café pro"}
    product["tags"] = sorted(tags)


def build_products() -> list[dict]:
    rng = random.Random(SEED)
    products: list[dict] = []
    pid = 1000
    for cat, prefix, count, (lo, hi) in CATEGORY_PLAN:
        for n in range(1, count + 1):
            pid += 1
            label = LABELS[cat][(n - 1) % len(LABELS[cat])]
            attrs = _attributes(rng, cat)
            models = rng.sample(EQUIPMENT_MODELS, k=rng.randint(1, 3))
            created = OPENING - timedelta(days=rng.randint(5, 60))
            products.append({
                "product_id": pid,
                "sku": f"RL-{prefix}-{n:04d}",
                "name": f"{label} réf. {prefix}{n:02d}",
                "category": cat,
                "description": f"{label} contrôlée, issue du réemploi ou reconditionnée. Donnée de démonstration synthétique.",
                "tags": sorted({cat, rng.choice(["réemploi", "reconditionné", "testé"]), rng.choice(["machine à café pro", "espresso", "broyeur"])}),
                "price_cents": int(round(rng.randint(lo, hi), -1)) or 10,
                "currency": "EUR",
                "status": "active",
                "lifecycle": "published",
                "condition": rng.choice(["refurbished", "reused_tested", "new_surplus"]),
                "attributes": attrs,
                **commercial_descriptors("cafe", attrs, models),
                "compatibility": [{"equipment_model": m, "validated": rng.random() < 0.8, "source": "fiche technique synthétique",
                                   "verified_at": created + timedelta(days=3)} for m in models],
                "images": photos.images_for("industrial", cat, label),   # photo illustrative d'une FAMILLE, ou aucune image (« Photo indisponible »)
                "documents": [],
                "published_at": created + timedelta(days=2),
                "archived_at": None,
                "created_at": created,
                "updated_at": created + timedelta(days=2),
                "indexed_at": None,
                "version": 1,
                "is_synthetic": True,
            })
            _coherent(products[-1], label)
    # 1028 : référence publiée puis archivée (déjà commandée -> jamais supprimable) ; 1029/1030 : brouillons jamais publiés.
    by_id = {p["product_id"]: p for p in products}
    p = by_id[1028]
    p.update(status="inactive", archived_at=ARCHIVE_DATE, updated_at=ARCHIVE_DATE, version=2)
    for draft_id in (1029, 1030):
        d = by_id[draft_id]
        d.update(lifecycle="draft", published_at=None, status="active", updated_at=d["created_at"])
    return products


# --------------------------------------------------------------------------------------------------
# Entrepôts, clients
# --------------------------------------------------------------------------------------------------
WAREHOUSES = [
    {"id": 1, "code": "LYO", "name": "Entrepôt Lyon Saint-Priest", "location": "Saint-Priest (69)"},
    {"id": 2, "code": "LIL", "name": "Entrepôt Lille Lesquin", "location": "Lesquin (59)"},
    {"id": 3, "code": "MRS", "name": "Entrepôt Marseille Vitrolles", "location": "Vitrolles (13)"},
]

CUSTOMER_NAMES = [
    "Atelier Dupont Café", "Réparations Barista Lyon", "SAV Machines Nord", "Cafés Service Méditerranée", "Techni-Café 69",
    "Maintenance Espresso Paris", "Froid & Café Toulouse", "Dépann'Café Bordeaux", "Atelier du Grain", "CaféTech Nantes",
    "Service Machines Alsace", "BrewFix Lille", "Réparateur Pro Rennes", "Cafétéria Maintenance Dijon", "Espresso SAV Nice",
    "Atelier Mécanique Café Metz", "Groupe Réparation Horeca", "TechniBar Grenoble", "Maintenance CHR Rouen", "Atelier Crème & Cie",
]
CITIES = [("Lyon", "69003"), ("Paris", "75011"), ("Lille", "59000"), ("Marseille", "13001"), ("Toulouse", "31000"),
          ("Bordeaux", "33000"), ("Nantes", "44000"), ("Strasbourg", "67000"), ("Rennes", "35000"), ("Nice", "06000")]


def build_customers() -> list[dict]:
    rng = random.Random(SEED + 1)
    out = []
    for i, name in enumerate(CUSTOMER_NAMES, start=1):
        city, pc = CITIES[(i - 1) % len(CITIES)]
        slug = "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-")
        out.append({
            "id": i, "company_name": name, "contact_name": f"Contact {i:02d}",
            "email": f"achats@{slug.replace('--', '-')}.example", "phone": f"+33 1 00 00 {i:02d} {rng.randint(10, 99)}",
            "address_line1": f"{rng.randint(1, 120)} rue de la Réparation", "postal_code": pc, "city": city, "country_code": "FR",
            "is_synthetic": True, "created_at": OPENING - timedelta(days=rng.randint(10, 300)),
        })
    return out


# --------------------------------------------------------------------------------------------------
# Simulation des commandes et du stock
# --------------------------------------------------------------------------------------------------
@dataclass
class Reservation:
    id: uuid.UUID
    order_id: int
    ref: str
    created_at: datetime
    items: list[tuple[int, int, int]]          # (product_id, warehouse_id, quantity)
    confirmed_at: datetime | None = None
    released_at: datetime | None = None
    consumed_at: datetime | None = None
    release_reason: str | None = None

    @property
    def status(self) -> str:
        if self.consumed_at:
            return "CONSUMED"
        if self.released_at:
            return "RELEASED"
        if self.confirmed_at:
            return "CONFIRMED"
        return "ACTIVE"


@dataclass
class Order:
    id: int
    customer_id: int
    created_at: datetime
    lines: list[dict]
    outcome: str                                # success | decline | cancel | retry
    transitions: list[tuple[str | None, str, datetime]] = field(default_factory=list)
    reservations: list[Reservation] = field(default_factory=list)
    attempts: list[dict] = field(default_factory=list)   # tentatives de paiement
    saga_state: str = "STARTED"
    saga_steps: list[str] = field(default_factory=list)

    @property
    def total_cents(self) -> int:
        return sum(l["quantity"] * l["unit_price_cents"] for l in self.lines)

    @property
    def status(self) -> str:
        return self.transitions[-1][1]

    @property
    def updated_at(self) -> datetime:
        return self.transitions[-1][2]


@dataclass
class World:
    products: list[dict]
    warehouses: list[dict]
    customers: list[dict]
    orders: list[Order]
    stock: dict[tuple[int, int], dict]           # (product_id, warehouse_id) -> {on_hand, reserved, threshold}
    movements: list[dict]
    events: dict[str, list[dict]]                # service -> événements d'outbox


def _active_at(prod: dict, t: datetime) -> bool:
    return prod["lifecycle"] == "published" and not (prod["archived_at"] and t >= prod["archived_at"])


def build_world() -> World:
    rng = random.Random(SEED + 2)
    products = build_products()
    customers = build_customers()
    sellable = [p for p in products if p["lifecycle"] == "published"]

    # --- stock d'ouverture : 1 à 3 entrepôts par produit publié ---------------------------------
    stock: dict[tuple[int, int], dict] = {}
    movements: list[dict] = []

    def move(pid, wid, mtype, dq, dr, t, ref=None, rid=None, batch="main"):
        movements.append({"product_id": pid, "warehouse_id": wid, "movement_type": mtype, "quantity_delta": dq,
                          "reserved_delta": dr, "reservation_id": rid, "reference": ref,
                          "correlation_id": f"seed-{ref}" if ref else "seed-opening", "occurred_at": t, "batch": batch})

    low_cases = {(1002, 2), (1010, 1), (1017, 3), (1021, 2), (1025, 1)}   # références volontairement faibles
    for p in sellable:
        for wid in rng.sample([1, 2, 3], k=rng.randint(1, 3)):
            qty = rng.randint(2, 6) if (p["product_id"], wid) in low_cases else rng.randint(12, 60)
            stock[(p["product_id"], wid)] = {"on_hand": qty, "reserved": 0, "threshold": 5}
            move(p["product_id"], wid, "RECEIPT", qty, 0, OPENING, ref="opening")
    for key in low_cases:  # garantit l'existence des cas faibles même si l'échantillon ne les a pas tirés
        if key not in stock and any(p["product_id"] == key[0] for p in sellable):
            stock[key] = {"on_hand": 4, "reserved": 0, "threshold": 5}
            move(key[0], key[1], "RECEIPT", 4, 0, OPENING, ref="opening")

    # --- commandes planifiées (chronologiques) ---------------------------------------------------
    n_orders = 70
    start, end = datetime(2026, 9, 14, tzinfo=timezone.utc), datetime(2026, 10, 31, 18, tzinfo=timezone.utc)
    span_min = int((end - start).total_seconds() // 60)
    times = sorted(start + timedelta(minutes=rng.randint(0, span_min)) for _ in range(n_orders))
    times = [t.replace(hour=rng.choice([6, 7, 8, 8, 9, 9, 9, 10, 10, 11, 12, 13, 14, 14, 15, 16, 17]), minute=rng.randint(0, 59), second=rng.randint(0, 59), microsecond=0)
             for t in times]
    times.sort()
    outcomes = (["success"] * 54 + ["decline"] * 10 + ["cancel"] * 4 + ["retry"] * 2)
    rng.shuffle(outcomes)
    orders: list[Order] = []
    for i, (t, outcome) in enumerate(zip(times, outcomes), start=1):
        pool = [p for p in sellable if _active_at(p, t)]
        chosen = rng.sample(pool, k=rng.randint(1, 4))
        lines = [{"product": p, "quantity": rng.randint(1, 4), "unit_price_cents": p["price_cents"]} for p in chosen]
        if i == 12:  # garantit au moins une commande sur la référence plus tard archivée
            archived = next(p for p in sellable if p["product_id"] == 1028)
            lines = [{"product": archived, "quantity": 2, "unit_price_cents": archived["price_cents"]}]
        orders.append(Order(i, rng.randint(1, len(customers)), t, lines, outcome))

    ev_counter = 0
    heap: list[tuple[datetime, int, str, int]] = []

    def push(t: datetime, kind: str, oid: int):
        nonlocal ev_counter
        ev_counter += 1
        if t <= ANCHOR:
            heapq.heappush(heap, (t, ev_counter, kind, oid))

    # réceptions de réapprovisionnement hebdomadaires sur les références faibles
    d = OPENING + timedelta(days=9)
    while d < ANCHOR - timedelta(days=3):
        push(d, "restock", 0)
        d += timedelta(days=9)
    for o in orders:
        o.transitions.append((None, "PENDING", o.created_at))
        push(o.created_at + timedelta(minutes=1), "reserve", o.id)
    by_id = {o.id: o for o in orders}

    def try_reserve(o: Order, t: datetime, attempt_no: int) -> Reservation | None:
        items: list[tuple[int, int, int]] = []
        tentative: dict[tuple[int, int], int] = {}
        for ln in o.lines:
            pid, q = ln["product"]["product_id"], ln["quantity"]
            cands = sorted(((w, s) for (p, w), s in stock.items() if p == pid),
                           key=lambda ws: -(ws[1]["on_hand"] - ws[1]["reserved"] - tentative.get((pid, ws[0]), 0)))
            if not cands:
                return None
            w, s = cands[0]
            if s["on_hand"] - s["reserved"] - tentative.get((pid, w), 0) < q:
                return None
            tentative[(pid, w)] = tentative.get((pid, w), 0) + q
            items.append((pid, w, q))
        r = Reservation(uid("reservation", o.id, attempt_no), o.id, f"order-{o.id}-reserve-{attempt_no}", t, items)
        for pid, w, q in items:
            stock[(pid, w)]["reserved"] += q
            move(pid, w, "RESERVE", 0, q, t, ref=r.ref, rid=r.id)
        return r

    def release(r: Reservation, t: datetime, reason: str):
        r.released_at, r.release_reason = t, reason
        for pid, w, q in r.items:
            stock[(pid, w)]["reserved"] -= q
            move(pid, w, "RELEASE", 0, -q, t, ref=r.ref, rid=r.id)

    def attempt(o: Order, t: datetime, status: str, retry: bool, reason: str | None = None):
        n = len(o.attempts) + 1
        o.attempts.append({"no": n, "status": status, "retry": retry, "reason": reason, "requested_at": t,
                           "completed_at": t + timedelta(seconds=rng.randint(1, 4))})

    def go(o: Order, new: str, t: datetime):
        o.transitions.append((o.status, new, t))

    while heap:
        t, _, kind, oid = heapq.heappop(heap)
        if kind == "restock":
            for (pid, w), s in stock.items():
                if (pid, w) in low_cases:   # en attente d'un achat : reste faible pour la démonstration d'alerte
                    continue
                if s["on_hand"] - s["reserved"] <= 10:
                    q = rng.randint(10, 30)
                    s["on_hand"] += q
                    move(pid, w, "RECEIPT", q, 0, t, ref="restock")
            continue
        o = by_id[oid]
        if kind in ("reserve", "reserve_retry"):
            attempt_no = len(o.reservations) + 1
            r = try_reserve(o, t, attempt_no)
            if r is None:
                go(o, "CANCELLED", t + timedelta(seconds=30))
                o.saga_state, o.saga_steps = "FAILED", o.saga_steps + ["STOCK_RESERVE_REFUSED"]
                continue
            o.reservations.append(r)
            go(o, "STOCK_RESERVED", t)
            o.saga_steps.append("STOCK_RESERVED")
            if o.outcome == "cancel":
                push(t + timedelta(minutes=10), "cancel", oid)
            else:
                push(t + timedelta(minutes=1), "pay", oid)
        elif kind == "cancel":
            go(o, "COMPENSATION_PENDING", t)
            r = o.reservations[-1]
            release(r, t + timedelta(minutes=1), "CUSTOMER_CANCELLED")
            go(o, "CANCELLED", t + timedelta(minutes=1))
            o.saga_state, o.saga_steps = "COMPENSATED", o.saga_steps + ["STOCK_RELEASED"]
        elif kind == "pay":
            go(o, "PAYMENT_PENDING", t)
            o.saga_steps.append("PAYMENT_REQUESTED")
            first = len(o.attempts) == 0
            ok = o.outcome == "success" or (o.outcome == "retry" and not first)
            if ok:
                attempt(o, t, "SUCCEEDED", retry=not first)
                done = t + timedelta(minutes=1)
                go(o, "PAID", done)
                o.reservations[-1].confirmed_at = done
                o.saga_steps.append("PAYMENT_SUCCEEDED")
                o.saga_state = "COMPLETED"
                push(done + timedelta(hours=rng.randint(6, 30)), "prepare", oid)
            else:
                attempt(o, t, "DECLINED", retry=False, reason=rng.choice(["INSUFFICIENT_FUNDS_SIMULATED", "AMOUNT_LIMIT_SIMULATED", "CARD_REFUSED_SIMULATED"]))
                go(o, "COMPENSATION_PENDING", t + timedelta(minutes=1))
                release(o.reservations[-1], t + timedelta(minutes=2), "PAYMENT_DECLINED")
                go(o, "PAYMENT_FAILED", t + timedelta(minutes=2))
                o.saga_state, o.saga_steps = "COMPENSATED", o.saga_steps + ["PAYMENT_DECLINED", "STOCK_RELEASED"]
                if o.outcome == "retry":
                    push(t + timedelta(minutes=45), "retry", oid)
        elif kind == "retry":
            attempt_no = len(o.reservations) + 1
            r = try_reserve(o, t, attempt_no)
            if r is None:
                go(o, "CANCELLED", t + timedelta(seconds=30))
                o.saga_state = "FAILED"
                continue
            o.reservations.append(r)
            go(o, "STOCK_RESERVED", t)
            o.saga_steps.append("STOCK_RESERVED")
            push(t + timedelta(minutes=1), "pay", oid)
        elif kind == "prepare":
            go(o, "PREPARING", t)
            push(t + timedelta(hours=rng.randint(8, 40)), "ship", oid)
        elif kind == "ship":
            go(o, "SHIPPED", t)
            r = o.reservations[-1]
            r.consumed_at = t
            for pid, w, q in r.items:
                s = stock[(pid, w)]
                s["on_hand"] -= q
                s["reserved"] -= q
                move(pid, w, "CONSUME", -q, -q, t, ref=r.ref, rid=r.id)
            push(t + timedelta(hours=rng.randint(24, 80)), "deliver", oid)
        elif kind == "deliver":
            go(o, "DELIVERED", t)

    # --- catalogue additif (autres secteurs) : stock d'ouverture simple, PAS de commande/réservation simulée --------------------
    extra_products = build_extra_sector_products()
    extra_rng = random.Random(SEED + 600)
    for p in extra_products:
        wid = extra_rng.choice([1, 2, 3])
        qty = extra_rng.randint(6, 20)
        stock[(p["product_id"], wid)] = {"on_hand": qty, "reserved": 0, "threshold": 3}
        move(p["product_id"], wid, "RECEIPT", qty, 0, OPENING, ref="opening-extra", batch="extra")
    products = products + extra_products

    # --- capacités : déduites du physique final (café + autres secteurs) pour viser les taux de remplissage voulus -------------
    used = {w["id"]: sum(s["on_hand"] for (p, wid), s in stock.items() if wid == w["id"]) for w in WAREHOUSES}
    warehouses = []
    for w in WAREHOUSES:
        cap = math.ceil(used[w["id"]] / TARGET_FILL[w["code"]])
        warehouses.append({**w, "capacity_units": cap, "created_at": OPENING - timedelta(days=90)})

    world = World(products, warehouses, customers, orders, stock, movements, {"orders": [], "inventory": [], "payments": []})
    world.events = build_events(world)
    return world


# --------------------------------------------------------------------------------------------------
# Événements d'outbox (enveloppe commune : event_id, event_type, schema_version, occurred_at, aggregate_id, correlation_id)
# --------------------------------------------------------------------------------------------------
def build_events(w: World) -> dict[str, list[dict]]:
    def ev(etype: str, key: str, agg_type: str, agg_id: str, corr: str, t: datetime, payload: dict) -> dict:
        return {"event_id": uid("event", etype, key), "event_type": etype, "schema_version": 1, "aggregate_type": agg_type,
                "aggregate_id": agg_id, "correlation_id": corr, "occurred_at": t, "payload": payload}

    out: dict[str, list[dict]] = {"orders": [], "inventory": [], "payments": []}
    for o in w.orders:
        corr = f"seed-order-{o.id}"
        out["orders"].append(ev("order.created", str(o.id), "order", str(o.id), corr, o.created_at, {
            "order_id": o.id, "customer_id": o.customer_id, "total_cents": o.total_cents, "currency": "EUR", "synthetic": True,
            "items": [{"product_id": l["product"]["product_id"], "quantity": l["quantity"], "unit_price_cents": l["unit_price_cents"]} for l in o.lines]}))
        for r in o.reservations:
            out["inventory"].append(ev("reservation.created", str(r.id), "reservation", str(r.id), corr, r.created_at, {
                "reservation_id": str(r.id), "order_id": o.id, "synthetic": True,
                "items": [{"product_id": p, "warehouse_id": wh, "quantity": q} for p, wh, q in r.items]}))
        for a in o.attempts:
            pid = uid("payment", o.id)
            etype = "payment.succeeded" if a["status"] == "SUCCEEDED" else "payment.declined"
            payload = {"payment_id": str(pid), "order_id": o.id, "attempt_no": a["no"], "amount_cents": o.total_cents,
                       "currency": "EUR", "provider": "SIMULATED", "synthetic": True}
            if a["status"] == "DECLINED":
                payload["decline_reason"] = a["reason"]
            out["payments"].append(ev(etype, f"{o.id}-{a['no']}", "payment", str(pid), corr, a["completed_at"], payload))
    for i, m in enumerate(w.movements, start=1):
        m["_seq"] = i
        out["inventory"].append(ev("stock.movement", str(i), "stock", f"{m['product_id']}:{m['warehouse_id']}",
                                   m["correlation_id"], m["occurred_at"], {
            "movement_type": m["movement_type"], "product_id": m["product_id"], "warehouse_id": m["warehouse_id"],
            "quantity_delta": m["quantity_delta"], "reserved_delta": m["reserved_delta"], "synthetic": True}))
    return out


if __name__ == "__main__":  # aperçu rapide sans base
    w = build_world()
    from collections import Counter
    print("produits", len(w.products), "clients", len(w.customers), "commandes", len(w.orders), "mouvements", len(w.movements))
    print("statuts", dict(Counter(o.status for o in w.orders)))
    for wh in w.warehouses:
        u = sum(s["on_hand"] for (p, wid), s in w.stock.items() if wid == wh["id"])
        print(wh["code"], "capacité", wh["capacity_units"], "physique", u, f"{100 * u / wh['capacity_units']:.1f} %")
    low = [(k, v) for k, v in w.stock.items() if v["on_hand"] - v["reserved"] <= v["threshold"]]
    print("références faibles", len(low))
