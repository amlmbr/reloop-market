"""Réceptions de stock : EXTRACTION, VALIDATION et EXÉCUTION sont trois étapes séparées, chacune persistée.

- Extraction (`parse_receipt`) : lit un fichier JSON, CSV ou XLSX et conserve ce qui est écrit, sans l'interpréter. Le contenu d'une cellule est une DONNÉE : jamais une instruction.
- Validation (`validate_lines`) : rapproche chaque ligne du catalogue, des entrepôts et du service Stock. Une information manquante ou ambiguë met la ligne EN ATTENTE avec la raison précise ;
  rien n'est inventé, aucune unité n'est convertie « au jugé », aucune quantité n'est remplacée par un total calculé ailleurs.
- Exécution (`execute_line`, `apply_lines`) : écrit par les API du service Stock avec le jeton de l'utilisateur (droits, transactions, contrôle qualité restent ceux du service).
  Une clé d'idempotence stable par ligne, un marqueur de traçabilité dans la référence du mouvement ou l'origine de l'exemplaire, et — après une issue inconnue — une VÉRIFICATION de l'état côté Stock
  avant tout rejeu : un même document rejoué ne double jamais un stock.

Règles métier portées par le code :
- une ligne avec numéro de série crée un EXEMPLAIRE en attente de contrôle (PENDING_QC) : il n'est pas vendable tant que le contrôle n'est pas réussi ;
- une ligne sans numéro de série ajoute de la quantité vendable immédiatement : elle n'est donc valide que si le document déclare le contrôle réussi (qc_state=PASSED), sinon elle reste en attente.
  Cette déclaration vient du document : elle est tracée avec la référence de réception, elle n'équivaut pas à un contrôle fait dans le système (limite documentée) ;
- une alerte de stock bas ou une proposition de réapprovisionnement ne passe JAMAIS par ce module : seule une réception documentée crée une quantité physique.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from ..core import metrics as M
from ..exceptions import ReceiptError, ToolDenied, ToolError, WriteInDoubt

MAX_BYTES = 1_000_000
MAX_CELL = 200
RECEIPT_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{2,79}$")
FORMATS = ("json", "csv", "xlsx")
UNIT_ALIASES = {"unit", "units", "u", "pcs", "pc", "piece", "pieces", "unite", "unites", "ea", "each", "exemplaire", "exemplaires"}
QC_PASSED = {"passed", "pass", "ok", "conforme", "controle reussi", "reussi"}
QC_FAILED = {"failed", "fail", "ko", "non conforme", "nonconforme", "echec"}
QC_NONE = {"", "pending", "a controler", "non controle", "unchecked", "en attente", "none"}
STUCK_SECONDS = 60                      # une ligne « en cours » depuis plus longtemps est reprise par vérification, jamais rejouée à l'aveugle
SCAN_PAGES = 5                          # bornes de vérification dans le journal / la liste d'exemplaires du service Stock

ALIASES = {
    "line_ref": ("line_ref", "line", "ligne", "id_ligne", "ligne_ref"),
    "sku": ("sku", "product", "produit", "reference", "ref", "product_ref", "reference_produit"),
    "product_id": ("product_id", "id_produit", "produit_id"),
    "warehouse": ("warehouse", "warehouse_id", "warehouse_code", "entrepot", "entrepot_code", "depot"),
    "quantity": ("quantity", "qty", "quantite", "qte"),
    "unit": ("unit", "unite", "uom"),
    "serial_number": ("serial_number", "serial", "numero_serie", "n_serie", "serie", "sn"),
    "qc_state": ("qc_state", "qc", "controle", "controle_qualite", "quality", "etat_controle"),
    "origin": ("origin", "provenance", "supplier", "fournisseur", "source"),
    "receipt_ref": ("receipt_ref", "receipt", "bon_reception", "document", "reception"),
}
CANON = {a: c for c, al in ALIASES.items() for a in al}


def fold(v: Any) -> str:
    s = unicodedata.normalize("NFKD", str(v if v is not None else "")).encode("ascii", "ignore").decode().lower().strip()
    return re.sub(r"\s+", " ", s)


def _header(h: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", fold(h)).strip("_")


def _cell(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float) and v.is_integer():
        v = int(v)                                             # Excel stocke 12 sous la forme 12.0 : c'est bien 12 ; 12,5 reste 12.5 (et sera refusé comme non entier)
    s = re.sub(r"\s+", " ", str(v)).strip()
    return s or None


# ---------------------------------------------------------------------------------------------------------------- extraction
@dataclass
class Parsed:
    receipt_ref: str
    lines: list[dict[str, Any]]
    sha256: str
    ignored_columns: list[str] = field(default_factory=list)


def _rows_json(data: bytes) -> list[dict]:
    try:
        doc = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as e:
        raise ReceiptError("UNREADABLE_DOCUMENT", "document JSON illisible (UTF-8 et JSON valide attendus)") from e
    rows = doc.get("lines") if isinstance(doc, dict) else doc
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ReceiptError("UNREADABLE_DOCUMENT", "le JSON doit être une liste de lignes ou un objet {\"receipt_ref\": …, \"lines\": […]}")
    if isinstance(doc, dict) and doc.get("receipt_ref") is not None:
        for r in rows:
            r.setdefault("receipt_ref", doc["receipt_ref"])
    return rows


def _rows_csv(data: bytes) -> list[dict]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise ReceiptError("UNREADABLE_DOCUMENT", "CSV illisible (UTF-8 attendu)") from e
    head = text.splitlines()[0] if text.strip() else ""
    delim = max((";", ",", "\t"), key=head.count)
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    rows = [r for r in reader if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise ReceiptError("EMPTY_DOCUMENT", "le document ne contient aucune ligne")
    heads = rows[0]
    out = []
    for r in rows[1:]:
        d = {heads[i] if i < len(heads) else f"__extra{i}": v for i, v in enumerate(r)}
        out.append(d)
    return out


def _rows_xlsx(data: bytes, limit: int) -> list[dict]:
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        ws = wb[wb.sheetnames[0]]
        it = ws.iter_rows(values_only=True)
        heads = next(it, None)
        if not heads or not any(h is not None for h in heads):
            raise ReceiptError("EMPTY_DOCUMENT", "la première feuille est vide")
        out = []
        for row in it:
            if not any(c is not None and str(c).strip() for c in row):
                continue
            out.append({heads[i] if i < len(heads) and heads[i] is not None else f"__extra{i}": v for i, v in enumerate(row)})
            if len(out) > limit:
                break
        return out
    except ReceiptError:
        raise
    except Exception as e:  # noqa: BLE001
        raise ReceiptError("UNREADABLE_DOCUMENT", f"classeur XLSX illisible ({type(e).__name__})") from e


def parse_receipt(fmt: str, data: bytes, receipt_ref: str | None = None, max_lines: int = 5000) -> Parsed:
    """Extrait les lignes d'un document SANS les interpréter. Lève ReceiptError si le document est illisible, trop gros, vide ou si la référence de réception est absente ou incohérente."""
    if fmt not in FORMATS:
        raise ReceiptError("UNSUPPORTED_FORMAT", f"format non pris en charge : {fmt} (json, csv, xlsx)")
    if len(data) > MAX_BYTES:
        raise ReceiptError("DOCUMENT_TOO_LARGE", f"document trop volumineux (plus de {MAX_BYTES // 1000} ko)", 413)
    rows = {"json": lambda: _rows_json(data), "csv": lambda: _rows_csv(data), "xlsx": lambda: _rows_xlsx(data, max_lines)}[fmt]()
    if not rows:
        raise ReceiptError("EMPTY_DOCUMENT", "le document ne contient aucune ligne")
    if len(rows) > max_lines:
        raise ReceiptError("TOO_MANY_LINES", f"plus de {max_lines} lignes : découper le document", 413)
    ignored: list[str] = []
    refs: set[str] = set()
    lines = []
    for i, row in enumerate(rows, start=1):
        fields: dict[str, str | None] = {}
        raw: dict[str, Any] = {}
        for k, v in row.items():
            c = CANON.get(_header(k))
            raw[str(k)] = v if isinstance(v, (int, float, str, bool)) or v is None else str(v)
            if c is None:
                if str(k) not in ignored:
                    ignored.append(str(k))
                continue
            val = _cell(v)
            if val is not None and len(val) > MAX_CELL:
                fields[c] = "\x00TOO_LONG"
            elif c in fields and fields[c] is not None and val is not None and fields[c] != val:
                fields[c] = "\x00CONFLICT"                              # deux colonnes de même sens avec des valeurs différentes : ambigu
            else:
                fields[c] = fields.get(c) or val
        if fields.get("receipt_ref"):
            refs.add(fields["receipt_ref"])
        lines.append({"line_no": i, "line_ref": fields.get("line_ref") or f"L{i}", "raw": raw, "fields": fields})
    ref = (receipt_ref or "").strip() or None
    if ref and refs and refs != {ref}:
        raise ReceiptError("RECEIPT_REF_MISMATCH", "la référence de réception fournie diffère de celle du document")
    ref = ref or (next(iter(refs)) if len(refs) == 1 else None)
    if ref is None:
        raise ReceiptError("RECEIPT_REF_REQUIRED", "référence du document de réception absente (colonne receipt_ref, clé JSON ou paramètre) ou incohérente entre les lignes" if refs else
                           "référence du document de réception absente (colonne receipt_ref, clé JSON ou paramètre)")
    if not RECEIPT_REF_RE.fullmatch(ref):
        raise ReceiptError("RECEIPT_REF_INVALID", "référence de réception invalide (3 à 80 caractères : lettres, chiffres, . _ / -)")
    seen: dict[str, int] = {}
    for ln in lines:                                                   # identifiants de ligne répétés : la clé reste unique, la ligne répétée sera marquée doublon à la validation
        n = seen.get(ln["line_ref"], 0)
        seen[ln["line_ref"]] = n + 1
        if n:
            ln["dup_of"] = ln["line_ref"]
            ln["line_ref"] = f"{ln['line_ref']}#dup{n}"
    return Parsed(ref, lines, hashlib.sha256(data).hexdigest(), ignored)


def idempotency_key(receipt_ref: str, line_ref: str) -> str:
    """Clé envoyée au service Stock : dérivée du document et de la ligne, donc IDENTIQUE à chaque rejeu (jamais un identifiant aléatoire ni un horodatage)."""
    return "rcpt-" + hashlib.sha256(f"{receipt_ref}|{line_ref}".encode()).hexdigest()[:40]


def marker(receipt_ref: str, line_ref: str) -> str:
    return f"RCPT:{receipt_ref}:{line_ref}"


# ----------------------------------------------------------------------------------------------------------------- validation
SEARCH_Q = """query($f: ProductFilter, $p: Int!, $n: Int!){ products(filter: $f, sort: NAME_ASC, page: $p, pageSize: $n){ total items{ productId sku name status lifecycle } } }"""
PRODUCT_Q = """query($i: Int!){ product(productId: $i){ productId sku name status lifecycle } }"""


class RefData:
    """Données de référence lues UNE fois par validation (catalogue, entrepôts, exemplaires) avec le jeton de l'utilisateur."""

    def __init__(self, gw: Any, token: str):
        self.gw, self.token = gw, token
        self._wh: list[dict] | None = None
        self._products: dict[Any, Any] = {}
        self._units: dict[tuple[int, int], tuple[list[dict], bool]] = {}

    async def warehouses(self) -> list[dict]:
        if self._wh is None:
            self._wh = await self.gw.request("GET", "/v1/warehouses", self.token)
        return self._wh

    async def product_by_sku(self, sku: str) -> tuple[list[dict], list[dict]]:
        """(correspondances exactes, suggestions par préfixe)."""
        key = ("sku", sku.lower())
        if key not in self._products:
            body = await self.gw.request("POST", "/v1/catalog/graphql", self.token, json_body={"query": SEARCH_Q, "variables": {"f": {"search": sku}, "p": 1, "n": 20}})
            if body.get("errors"):
                raise ToolError("le catalogue a refusé la requête")
            items = body["data"]["products"]["items"]
            self._products[key] = ([p for p in items if p["sku"].lower() == sku.lower()], [p for p in items if p["sku"].lower() != sku.lower()][:3])
        return self._products[key]

    async def product_by_id(self, pid: int) -> dict | None:
        key = ("id", pid)
        if key not in self._products:
            body = await self.gw.request("POST", "/v1/catalog/graphql", self.token, json_body={"query": PRODUCT_Q, "variables": {"i": pid}})
            if body.get("errors"):
                raise ToolError("le catalogue a refusé la requête")
            self._products[key] = body["data"]["product"]
        return self._products[key]

    async def units(self, product_id: int, warehouse_id: int) -> tuple[list[dict], bool]:
        """Exemplaires de la référence dans l'entrepôt : (liste lue, lecture complète ?)."""
        key = (product_id, warehouse_id)
        if key not in self._units:
            self._units[key] = await list_units(self.gw, self.token, product_id, warehouse_id)
        return self._units[key]


async def list_units(gw: Any, token: str, product_id: int, warehouse_id: int) -> tuple[list[dict], bool]:
    out: list[dict] = []
    for page in range(1, SCAN_PAGES + 1):
        d = await gw.request("GET", "/v1/inventory/units", token, params={"product_id": product_id, "warehouse_id": warehouse_id, "page": page, "page_size": 100})
        out += d.get("items", [])
        if len(d.get("items", [])) < 100 or len(out) >= d.get("total", 0):
            return out, True
    return out, False


def _bad(fields: dict, *names: str) -> str | None:
    for n in names:
        if fields.get(n) in ("\x00TOO_LONG", "\x00CONFLICT"):
            return f"champ « {n} » : " + ("valeur trop longue" if fields[n] == "\x00TOO_LONG" else "deux colonnes contradictoires")
    return None


async def validate_line(ref: RefData, line: dict[str, Any], seen_serials: dict[str, str]) -> tuple[str, str | None, dict | None]:
    """(statut, raison, normalisé) d'UNE ligne : valid | pending | rejected | duplicate. Une raison précise accompagne tout statut autre que valid."""
    f = line["fields"]
    if line.get("dup_of"):
        return "duplicate", f"identifiant de ligne « {line['dup_of']} » répété dans le document", None
    if (m := _bad(f, "quantity", "unit", "sku", "product_id", "warehouse", "serial_number", "qc_state", "origin")):
        return "pending", m, None
    # quantité
    q = f.get("quantity")
    if q is None:
        return "pending", "quantité manquante", None
    if not re.fullmatch(r"-?\d+", q):
        return "pending", f"quantité « {q} » non entière ou illisible : aucune conversion n'est devinée", None
    qty = int(q)
    if qty <= 0:
        return "rejected", "quantité nulle ou négative : une réception ne retire rien du stock (utiliser un ajustement d'inventaire)", None
    if qty > 1_000_000:
        return "rejected", "quantité supérieure à 1 000 000", None
    # unité
    u = f.get("unit")
    if u is None:
        return "pending", "unité manquante (attendu : unité/pièce)", None
    if fold(u) not in UNIT_ALIASES:
        return "pending", f"unité « {u} » non convertible en pièces : aucune conversion n'est devinée", None
    # produit
    sku, pid = f.get("sku"), f.get("product_id")
    if sku is None and pid is None:
        return "pending", "référence produit manquante (sku ou product_id)", None
    prod: dict | None = None
    if pid is not None:
        if not pid.isdigit():
            return "pending", f"product_id « {pid} » invalide", None
        prod = await ref.product_by_id(int(pid))
        if prod is None:
            return "pending", f"produit n° {pid} introuvable dans le catalogue", None
        if sku is not None and prod["sku"].lower() != sku.lower():
            return "pending", f"incohérence : le produit n° {pid} a la référence {prod['sku']}, pas « {sku} »", None
    else:
        exact, near = await ref.product_by_sku(sku)
        if not exact:
            hint = f" ; références proches : {', '.join(p['sku'] for p in near)}" if near else ""
            return "pending", f"référence « {sku} » introuvable dans le catalogue{hint}", None
        if len(exact) > 1:
            return "pending", f"référence « {sku} » ambiguë ({len(exact)} produits)", None
        prod = exact[0]
    if prod.get("status") not in (None, "ACTIVE") or prod.get("lifecycle") == "ARCHIVED":
        return "pending", f"produit {prod['sku']} archivé ou inactif : réception à confirmer par le responsable catalogue", None
    # entrepôt
    w = f.get("warehouse")
    if w is None:
        return "pending", "entrepôt manquant", None
    whs = await ref.warehouses()
    hits = [x for x in whs if str(x["id"]) == w or fold(x["code"]) == fold(w) or fold(x["name"]) == fold(w)]
    if not hits:
        return "pending", f"entrepôt « {w} » inconnu (entrepôts : {', '.join(x['code'] for x in whs[:6])})", None
    if len(hits) > 1:
        return "pending", f"entrepôt « {w} » ambigu ({len(hits)} correspondances)", None
    wh = hits[0]
    # provenance
    origin = f.get("origin")
    if origin is None:
        return "pending", "provenance manquante (fournisseur ou origine du lot)", None
    # contrôle et série
    qc = fold(f.get("qc_state") or "")
    serial = f.get("serial_number")
    if qc in QC_FAILED:
        return "rejected", "contrôle déclaré non conforme : non intégrable au stock", None
    if qc not in QC_PASSED and qc not in QC_NONE:
        return "pending", f"état de contrôle « {f.get('qc_state')} » non reconnu", None
    norm = {"product_id": prod["productId"], "sku": prod["sku"], "product_name": prod["name"], "warehouse_id": wh["id"], "warehouse_code": wh["code"], "quantity": qty, "unit": "unit",
            "origin": origin, "qc_declared": "PASSED" if qc in QC_PASSED else None, "kind": "unit" if serial else "bulk", "serial_number": serial}
    if serial:
        if qty != 1:
            return "rejected", "un numéro de série désigne UN exemplaire : la quantité doit valoir 1", norm
        if len(serial) > 80:
            return "rejected", "numéro de série de plus de 80 caractères", norm
        key = serial.lower()
        if key in seen_serials:
            return "duplicate", f"numéro de série déjà présent dans ce document (ligne {seen_serials[key]})", norm
        seen_serials[key] = line["line_ref"]
        units, _complete = await ref.units(prod["productId"], wh["id"])
        if any(x["serial_number"].lower() == key for x in units):
            return "duplicate", "numéro de série déjà enregistré dans le stock", norm
    elif qc not in QC_PASSED:
        return "pending", ("non contrôlé et sans numéro de série : cette quantité deviendrait vendable immédiatement ; elle n'est ajoutée qu'avec un contrôle déclaré réussi "
                           "(qc_state=PASSED) ou enregistrée par exemplaire (numéro de série)"), norm
    return "valid", None, norm


async def validate_lines(gw: Any, token: str, lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Valide les lignes (dict avec `fields`, `line_ref`…) ; renvoie pour chacune {line_ref, status, reason, normalized}. Une panne de service de référence lève ReceiptError 503 : les lignes ne sont alors NI validées NI rejetées."""
    ref = RefData(gw, token)
    seen: dict[str, str] = {}
    out = []
    try:
        for ln in lines:
            st, reason, norm = await validate_line(ref, ln, seen)
            out.append({"line_ref": ln["line_ref"], "status": st, "reason": reason, "normalized": norm})
    except ToolDenied as e:
        raise ReceiptError("REFERENCE_DATA_DENIED", f"lecture des données de référence refusée : {e.message}", 403) from e
    except ToolError as e:
        raise ReceiptError("REFERENCE_DATA_UNAVAILABLE", f"validation impossible, service de référence indisponible : {e}", 503) from e
    return out


# -------------------------------------------------------------------------------------------------------------- politique
def evaluate_policy(policy: dict, roles: set[str] | frozenset[str], fmt: str, total_lines: int, applicable: list[dict]) -> tuple[bool, list[str]]:
    """Application AUTOMATIQUE : tout-ou-rien sur les conditions du document (rôle, format, nombre de lignes, quantité totale) ; les lignes hors entrepôts autorisés ou au-delà de la limite par ligne
    restent en attente (voir `line_limits`). Retourne (autorisée, raisons du refus)."""
    why = []
    if not policy.get("auto_apply_enabled"):
        why.append("l'application automatique est désactivée (décision d'un administrateur requise)")
    if not (set(policy.get("allowed_roles", [])) & set(roles)):
        why.append("aucun rôle de l'appelant n'est autorisé par la politique")
    if fmt not in policy.get("allowed_formats", []):
        why.append(f"format {fmt} non autorisé par la politique")
    if total_lines > policy.get("max_lines", 0):
        why.append(f"{total_lines} lignes : au-delà de la limite de la politique ({policy.get('max_lines')})")
    total = sum(n["quantity"] for n in applicable)
    if total > policy.get("max_total_quantity", 0):
        why.append(f"quantité totale {total} au-delà de la limite de la politique ({policy.get('max_total_quantity')})")
    return (not why), why


def line_limits(policy: dict, norm: dict) -> str | None:
    if norm["warehouse_id"] not in set(policy.get("allowed_warehouses", [])):
        return f"entrepôt {norm['warehouse_code']} non autorisé pour l'application automatique"
    if norm["quantity"] > policy.get("max_quantity_per_line", 0):
        return f"quantité {norm['quantity']} au-delà de la limite par ligne de la politique ({policy.get('max_quantity_per_line')})"
    return None


# --------------------------------------------------------------------------------------------------------------- bilan / état
def derive_batch_state(counts: dict[str, int]) -> str:
    """État du lot déduit des statuts de ses lignes (jamais saisi à la main)."""
    n = sum(counts.values())
    applied, applying = counts.get("applied", 0), counts.get("applying", 0)
    open_ = counts.get("valid", 0) + counts.get("pending", 0) + counts.get("failed", 0)
    if n == 0 or counts.get("extracted", 0) == n:
        return "extracted"
    if applying:
        return "applying"
    if applied and applied == n:
        return "applied"
    if applied:
        return "partial"
    if open_ == 0:
        return "rejected"
    return "validated"


def balance(lines: list[dict]) -> dict[str, Any]:
    """Bilan accepté / rejeté / en attente, avec les quantités calculées PAR LE CODE à partir des lignes normalisées."""
    c: dict[str, int] = {}
    q = {"applied": 0, "accepted_not_applied": 0, "pending": 0, "rejected": 0}
    for ln in lines:
        c[ln["status"]] = c.get(ln["status"], 0) + 1
        n = (ln.get("normalized") or {}).get("quantity", 0)
        if ln["status"] == "applied":
            q["applied"] += n
        elif ln["status"] in ("valid", "applying", "failed"):
            q["accepted_not_applied"] += n
        elif ln["status"] == "pending":
            q["pending"] += n
        elif ln["status"] in ("rejected", "duplicate"):
            q["rejected"] += n
    return {"lines": len(lines), "by_status": dict(sorted(c.items())), "accepted": c.get("valid", 0) + c.get("applying", 0) + c.get("applied", 0) + c.get("failed", 0),
            "pending": c.get("pending", 0), "rejected": c.get("rejected", 0) + c.get("duplicate", 0), "applied": c.get("applied", 0), "failed": c.get("failed", 0), "quantities": q,
            "state": derive_batch_state(c)}


# ----------------------------------------------------------------------------------------------------------------- exécution
class Verification:
    FOUND, ABSENT, UNKNOWN = "found", "absent", "unknown"


async def verify_unit(gw: Any, token: str, norm: dict, mk: str) -> tuple[str, dict | None]:
    """Cherche l'exemplaire de la ligne dans le service Stock. FOUND = créé par CETTE ligne (marqueur dans l'origine) ; ABSENT = lecture complète sans lui ; UNKNOWN = lecture impossible ou partielle."""
    try:
        units, complete = await list_units(gw, token, norm["product_id"], norm["warehouse_id"])
    except (ToolError, ToolDenied):
        return Verification.UNKNOWN, None
    for u in units:
        if u["serial_number"].lower() == norm["serial_number"].lower():
            return (Verification.FOUND, u) if (u.get("origin") or "").startswith(mk) else ("other", u)
    return (Verification.ABSENT, None) if complete else (Verification.UNKNOWN, None)


async def verify_movement(gw: Any, token: str, norm: dict, mk: str) -> tuple[str, dict | None]:
    try:
        seen = 0
        for page in range(1, SCAN_PAGES + 1):
            d = await gw.request("GET", "/v1/inventory/movements", token, params={"product_id": norm["product_id"], "warehouse_id": norm["warehouse_id"], "page": page, "page_size": 100})
            items = d.get("items", [])
            seen += len(items)
            for m in items:
                if m.get("reference") == mk and m.get("movement_type") == "RECEIPT":
                    return Verification.FOUND, m
            if len(items) < 100 or seen >= d.get("total", 0):
                return Verification.ABSENT, None
        return Verification.UNKNOWN, None
    except (ToolError, ToolDenied):
        return Verification.UNKNOWN, None


async def execute_line(gw: Any, repo: Any, token: str, actor: str, batch: dict, line: dict, correlation_id: str = "assistant") -> dict:
    """Applique UNE ligne valide via le service Stock. Renvoie la ligne à jour. Jamais deux effets : réservation de la ligne en base, clé d'idempotence stable, vérification avant rejeu."""
    claimed = await repo.claim_receipt_line(line["id"], actor)
    if claimed is None:
        M.DUPLICATES_PREVENTED.labels("receipt_line_already_written").inc()
        return await repo.get_receipt_line(line["id"])               # déjà appliquée, en cours ou non applicable : aucune écriture
    norm, mk, key = claimed["normalized"], marker(batch["receipt_ref"], claimed["line_ref"]), claimed["idempotency_key"]
    replay = claimed["attempts"] > 1                                  # `attempts` inclut cette tentative : > 1 signifie qu'une écriture a déjà pu partir
    try:
        if replay:
            v, found = await (verify_unit if norm["kind"] == "unit" else verify_movement)(gw, token, norm, mk)
            if v == Verification.FOUND:
                M.DUPLICATES_PREVENTED.labels("replay_verified_before_write").inc()
                return await _finish(repo, claimed, actor, "applied", None, {"kind": norm["kind"], "verified_before_replay": True, "stock": found})
            if v == "other":
                return await _finish(repo, claimed, actor, "duplicate", "numéro de série déjà enregistré par une autre origine", {"stock": found})
            if v == Verification.UNKNOWN:
                return await _finish(repo, claimed, actor, "failed", "issue de la tentative précédente inconnue et vérification impossible ou partielle : contrôle manuel du journal de stock requis avant rejeu", None, retry=False, fatal=True)
        if norm["kind"] == "unit":
            res = await gw.send("POST", "/v1/inventory/units", token, json_body={"product_id": norm["product_id"], "warehouse_id": norm["warehouse_id"], "serial_number": norm["serial_number"],
                                                                                   "origin": f"{mk} | {norm['origin']}"[:300]}, correlation_id=correlation_id)
        else:
            res = await gw.send("POST", "/v1/inventory", token, json_body={"product_id": norm["product_id"], "warehouse_id": norm["warehouse_id"], "quantity": norm["quantity"], "reference": mk},
                                headers={"Idempotency-Key": key}, correlation_id=correlation_id)
    except ToolDenied as e:
        return await _finish(repo, claimed, actor, "failed", f"droits insuffisants pour écrire dans le stock ({e.message})", None, retry=True, fatal=True)
    except WriteInDoubt as e:
        v, found = await (verify_unit if norm["kind"] == "unit" else verify_movement)(gw, token, norm, mk)
        if v == Verification.FOUND:
            M.DUPLICATES_PREVENTED.labels("unknown_outcome_verified").inc()
            return await _finish(repo, claimed, actor, "applied", None, {"kind": norm["kind"], "verified_after_unknown_outcome": True, "stock": found})
        if v == Verification.ABSENT:
            return await _finish(repo, claimed, actor, "failed", f"{e} ; vérification : rien n'a été écrit, rejeu possible", None, retry=True)
        return await _finish(repo, claimed, actor, "failed", f"{e} ; vérification impossible : contrôle manuel du journal de stock requis avant rejeu", None, retry=False, fatal=True)
    body = res.body if isinstance(res.body, dict) else {}
    if res.status in (200, 201):
        if res.replay:
            M.DUPLICATES_PREVENTED.labels("stock_idempotent_replay").inc()
        return await _finish(repo, claimed, actor, "applied", None, {"kind": norm["kind"], "idempotent_replay": res.replay, "stock": body})
    code = body.get("code")
    if res.status == 409 and code == "SERIAL_EXISTS":
        v, found = await verify_unit(gw, token, norm, mk)
        if v == Verification.FOUND:
            return await _finish(repo, claimed, actor, "applied", None, {"kind": "unit", "verified_after_conflict": True, "stock": found})
        return await _finish(repo, claimed, actor, "duplicate", "numéro de série déjà enregistré dans le stock (autre origine)", None)
    reason = f"refusé par le service Stock ({res.status} {code or ''}) : {body.get('title') or body.get('detail') or body.get('message') or 'sans détail'}".strip()
    return await _finish(repo, claimed, actor, "failed", reason, None, retry=res.status in (408, 409, 423, 429))


async def _finish(repo: Any, line: dict, actor: str, status: str, reason: str | None, effect: dict | None, retry: bool = False, fatal: bool = False) -> dict:
    out = await repo.finish_receipt_line(line["id"], status, reason, effect, actor if status == "applied" else None)
    out["retryable"] = retry
    out["fatal"] = fatal
    return out


async def apply_lines(gw: Any, repo: Any, token: str, actor: str, batch: dict, lines: list[dict], correlation_id: str = "assistant") -> dict[str, Any]:
    """Exécute les lignes demandées, une à une. COMPORTEMENT EN CAS D'ÉCHEC PARTIEL : un refus définitif d'une ligne n'annule pas les lignes déjà écrites (chacune est une opération de stock
    indépendante) et n'empêche pas les suivantes ; un échec SYSTÉMIQUE (droits refusés, issue inconnue non vérifiable) arrête le traitement : les lignes restantes demeurent valides et applicables."""
    done, stopped = [], None
    for ln in lines:
        res = await execute_line(gw, repo, token, actor, batch, ln, correlation_id)
        done.append({"line_ref": res["line_ref"], "status": res["status"], "reason": res.get("reason")})
        if res["status"] == "failed" and res.get("fatal"):
            stopped = {"line_ref": res["line_ref"], "reason": res.get("reason")}
            break
    return {"processed": done, "stopped": stopped, "remaining": len(lines) - len(done)}
