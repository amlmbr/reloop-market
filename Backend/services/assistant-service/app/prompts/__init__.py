"""Instructions VERSIONNÉES des assistants : une seule source par règle, chargée et assemblée ici.

Organisation (voir README.md du service, section « Instructions des assistants ») :
  blocks/regles-communes.md : règles partagées par les DEUX assistants (sources, données non fiables, droits, actions, erreurs, ambiguïté, valeurs exactes) ;
  blocks/interne.md         : rôle, outils et règles propres à l'assistant du personnel ;
  blocks/client.md          : rôle, outils et règles propres à l'assistant du client ;
  manifest.json             : version des instructions et empreinte de chaque bloc (un test échoue si un bloc change sans nouvelle version) ;
  CHANGELOG.md              : ce que chaque version change.

Assemblage : `render("interne")` ou `render("client")` = bloc du profil + règles communes. La LANGUE de la réponse n'est pas écrite ici : elle est décidée par le code
(`services/language.py`) et ajoutée en dernier à chaque requête. Ce texte ne remplace jamais un contrôle côté serveur : droits, propriété des objets, validations humaines
et refus sont appliqués par le code, quoi que dise une instruction ou un document.
Le prompt documentaire fine-tuné (`services/rag_prompt.py`) reste séparé : il est utilisé à l'identique par l'entraînement et le service.
"""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).parent
BLOCKS = HERE / "blocks"
MANIFEST = HERE / "manifest.json"
PROFILES = {"interne": ("interne.md", "regles-communes.md"), "client": ("client.md", "regles-communes.md")}


def _read(name: str) -> str:
    return (BLOCKS / name).read_text(encoding="utf-8").replace("\r\n", "\n").strip()


def fingerprint(name: str) -> str:
    return hashlib.sha256(_read(name).encode("utf-8")).hexdigest()


@lru_cache(maxsize=None)
def render(profile: str) -> str:
    """Texte système complet d'un profil (« interne » ou « client »)."""
    if profile not in PROFILES:
        raise KeyError(f"profil d'instructions inconnu : {profile}")
    return "\n".join(_read(name) for name in PROFILES[profile])


def manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def version() -> str:
    return manifest()["version"]


def describe(profile: str) -> str:
    return f"instructions {profile} v{version()}"


def write_manifest(new_version: str) -> dict:
    """Enregistre la version et l'empreinte de chaque bloc (à lancer après une modification : `python -m app.prompts <version>`)."""
    data = {"version": new_version, "blocks": {p.name: fingerprint(p.name) for p in sorted(BLOCKS.glob("*.md"))}}
    MANIFEST.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return data

