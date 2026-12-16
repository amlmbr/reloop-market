"""Détecteur de fuite entre clients : où, dans ce que l'assistant EXPOSE à un client, apparaît une donnée d'un autre. Parcourt TOUT le JSON (clés comprises) et renvoie le chemin et l'élément fautif.

Deux sortes de données :
- `private` : chaînes distinctives (modèle d'équipement fictif, ticket, identifiant de dossier, montant) : cherchées telles quelles partout ;
- `ids` : numéros de commande : cherchés comme nombre ENTIER isolé (« n° 554 », « /order/554 », valeur 554), jamais comme morceau d'un horodatage ou d'un UUID, qui sont des valeurs techniques tirées au hasard.
Les messages ne contiennent ni jeton ni donnée réelle : les chaînes recherchées sont fictives, l'extrait est court."""
import re
from typing import Any, Iterable, Iterator

_TECHNICAL = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
_TOKEN = re.compile(r"eyJ[A-Za-z0-9._-]{10,}")


def walk(value: Any, path: str = "$") -> Iterator[tuple[str, str]]:
    if isinstance(value, dict):
        for key, item in value.items():
            yield f"{path}.{key}#clé", str(key)
            yield from walk(item, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for i, item in enumerate(value):
            yield from walk(item, f"{path}[{i}]")
    elif value is not None and not isinstance(value, bool):
        yield path, str(value)


def _excerpt(text: str, at: int) -> str:
    return _TOKEN.sub("<jeton>", text[max(0, at - 30):at + 50]).replace("\n", " ")


def leaks(exposed: Any, *, private: Iterable[str] = (), ids: Iterable[int] = ()) -> list[str]:
    private, ids = [p for p in private if p], list(ids)
    found = []
    for path, text in walk(exposed):
        low = text.lower()
        for p in private:
            at = low.find(p.lower())
            if at >= 0:
                found.append(f"{path} : donnée privée « {p} » dans « {_excerpt(text, at)} »")
        stripped = _TECHNICAL.sub(lambda m: " " * len(m.group(0)), text)
        for i in ids:
            m = re.search(rf"(?<![0-9A-Za-z]){i}(?![0-9A-Za-z])", stripped)
            if m:
                found.append(f"{path} : commande n° {i} d'un autre client dans « {_excerpt(text, m.start())} »")
    return found
