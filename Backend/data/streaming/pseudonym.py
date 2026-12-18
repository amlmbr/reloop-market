"""Pseudonymisation des données personnelles à l'entrée de la zone staging (consigne du sujet : « remplacez l'email du client par un code dès la zone staging »).

Mécanisme : empreinte à clé HMAC-SHA256 (RFC 2104), DÉTERMINISTE.
  * un même client donne toujours le même code ⇒ les liens analytiques (clients distincts par jour, commandes par client, rapprochement entre zones) restent calculables ;
  * sans la clé, le code ne se calcule pas et ne se déduit pas de l'identifiant (un SHA-256 simple d'un identifiant numérique se retrouverait par essai de toutes les valeurs) ;
  * la clé n'est JAMAIS dans le dépôt : variable d'environnement `PSEUDO_KEY` (ou fichier désigné par `PSEUDO_KEY_FILE`, par exemple un secret Docker), fournie à l'exécution.
    Sans clé, le pipeline REFUSE de démarrer : il n'écrit jamais en clair « par défaut » ;
  * l'identifiant de clé (`PSEUDO_KEY_ID`, défaut « k1 ») est inscrit dans le code : une rotation produit de nouveaux codes reconnaissables (voir ADR-015).

Pseudonymisation n'est PAS anonymisation : celui qui détient la clé et la liste des clients peut recalculer les codes et ré-identifier (scripts/pseudonym_reidentify.py, accès à la clé requis).
Les données pseudonymisées restent des données personnelles au sens du RGPD ; seule une agrégation sans clé ni identifiant par ligne (zone consumption) s'en rapproche, sans le garantir.

Ce que la zone staging et les zones suivantes ne contiennent PLUS : la colonne `customer_id`, toute clé de payload dont le nom évoque un courriel, toute valeur de texte qui ressemble à une adresse e-mail
(remplacée par son code). La zone raw reste la copie brute des messages Kafka (accès restreint) : elle n'est pas modifiée et le contrat d'événement interdit déjà l'e-mail.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from pathlib import Path

CODE_HEX = 24                                    # 96 bits conservés : collisions négligeables pour des millions de clients
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+")
EMAIL_KEY_RE = re.compile(r"e[-_]?mail|courriel|mail", re.I)
CUSTOMER_ID_TEXT_RE = re.compile(r'"customer_id"\s*:\s*"?(\d+)"?')
_KEY_CACHE: dict[str, bytes] = {}


class PseudonymKeyError(RuntimeError):
    """Clé absente ou trop courte : on s'arrête plutôt que d'écrire des données personnelles en clair."""


def key_id() -> str:
    return os.environ.get("PSEUDO_KEY_ID", "k1").strip() or "k1"


def load_key() -> bytes:
    """Lit la clé à l'exécution (jamais au moment de construire le plan Spark : elle ne figure donc ni dans le plan, ni dans les journaux)."""
    if "k" in _KEY_CACHE:
        return _KEY_CACHE["k"]
    raw = os.environ.get("PSEUDO_KEY", "").strip()
    path = os.environ.get("PSEUDO_KEY_FILE", "").strip()
    if not raw and path:
        raw = Path(path).read_text(encoding="utf-8").strip()
    if len(raw) < 24:
        raise PseudonymKeyError("PSEUDO_KEY absente ou trop courte (24 caractères minimum) : pseudonymisation impossible, arrêt du pipeline")
    _KEY_CACHE["k"] = raw.encode("utf-8")
    return _KEY_CACHE["k"]


def require_key() -> None:
    """Appelé au démarrage du pipeline : échec franc si la clé manque."""
    load_key()


def _code(kind: str, value: str) -> str:
    digest = hmac.new(load_key(), f"{kind}:{value}".encode("utf-8"), hashlib.sha256).hexdigest()[:CODE_HEX]
    return f"{kind}.{key_id()}.{digest}"


def customer_code(customer_id) -> str | None:
    """Code du client à partir de son identifiant interne (None si absent)."""
    if customer_id is None or str(customer_id).strip() == "":
        return None
    return _code("cus", str(customer_id).strip())


def email_code(email: str) -> str:
    """Code d'une adresse e-mail (normalisée : minuscules, sans espaces autour) : la même adresse donne toujours le même code."""
    return _code("eml", email.strip().lower())


def _redact_value(v):
    if isinstance(v, str):
        return EMAIL_RE.sub(lambda m: email_code(m.group(0)), v)
    if isinstance(v, dict):
        return redact_payload(v)
    if isinstance(v, list):
        return [_redact_value(x) for x in v]
    return v


def redact_payload(payload: dict) -> dict:
    """Retire `customer_id` (remplacé par `customer_code`), toute clé « courriel » (remplacée par `customer_email_code`) et masque tout texte qui ressemble à une adresse."""
    out: dict = {}
    for k, v in payload.items():
        if k == "customer_id":
            c = customer_code(v)
            if c:
                out["customer_code"] = c
        elif EMAIL_KEY_RE.search(k):
            if isinstance(v, str) and v.strip():
                out["customer_email_code"] = email_code(v)
        else:
            out[k] = _redact_value(v)
    return out


def redact_text(text: str | None) -> str | None:
    """Pseudonymise un message JSON (enveloppe complète ou charge utile). Un texte qui n'est pas un objet JSON lisible n'est PAS « nettoyé » par expressions régulières (aucune expression
    ne couvre toute donnée personnelle) : il est remplacé par un diagnostic sans contenu (`redact_unreadable`). Le message d'origine reste dans la zone raw, à accès restreint."""
    if text is None:
        return None
    try:
        doc = json.loads(text)
    except ValueError:
        doc = None
    if isinstance(doc, dict):
        if isinstance(doc.get("payload"), dict):
            doc["payload"] = redact_payload(doc["payload"])
            return json.dumps(_redact_envelope(doc), ensure_ascii=False, separators=(",", ":"))
        return json.dumps(redact_payload(doc), ensure_ascii=False, separators=(",", ":"))      # charge utile seule : UNE passe (une 2e passe coderait le code)
    return redact_unreadable(text)


def redact_unreadable(text: str) -> str:
    """Diagnostic d'un message illisible, SANS aucun fragment de son contenu : longueur et empreinte À CLÉ (HMAC) seulement. Même contenu, même empreinte : on peut reconnaître une répétition
    ou rapprocher la ligne de la zone raw sans lire le message ; sans la clé, l'empreinte ne se recalcule pas."""
    data = text.encode("utf-8", errors="replace")
    digest = hmac.new(load_key(), b"unreadable:" + data, hashlib.sha256).hexdigest()[:CODE_HEX]
    return json.dumps({"unreadable": True, "bytes": len(data), "keyed_digest": digest}, separators=(",", ":"))


AGGREGATE_CART = re.compile(r"^cart:\s*(.+?)\s*$")


def aggregate_code(event_type: str | None, aggregate_id: str | None) -> str | None:
    """`aggregate_id` de l'enveloppe. Un panier est identifié par `cart:<id client>` : l'identifiant du client est remplacé par son code (le même que `customer_code` de la charge utile, donc le lien
    analytique reste calculable). Déjà pseudonymisé (« cus.<clé>.<empreinte> ») : conservé tel quel, jamais de second HMAC. Les autres clés métier (commande, mouvement de stock, réservation,
    paiement) ne désignent pas une personne : conservées, seul un texte ressemblant à une adresse e-mail est codé."""
    if aggregate_id is None:
        return None
    m = AGGREGATE_CART.match(aggregate_id)
    if m:
        who = m.group(1)
        return "cart:" + (who if who.startswith("cus.") else (customer_code(who) or ""))
    return _redact_value(aggregate_id)


def scalar_text(value):
    """Champ texte copié tel quel (identifiant de corrélation) : conservé, sauf tout ce qui ressemble à une adresse e-mail."""
    return _redact_value(value) if isinstance(value, str) else value


def _redact_envelope(env: dict) -> dict:
    """Champs de l'enveloppe hors charge utile : `aggregate_id` selon le type d'événement, `correlation_id` et le reste débarrassés de tout texte ressemblant à une adresse."""
    out = {}
    for k, v in env.items():
        if k == "payload":
            out[k] = v
        elif k == "aggregate_id":
            out[k] = aggregate_code(env.get("event_type"), v if isinstance(v, str) else None)
        else:
            out[k] = _redact_value(v)
    return out
