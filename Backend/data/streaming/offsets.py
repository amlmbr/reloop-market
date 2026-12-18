"""Détection des trous d'offsets Kafka (fonctions PURES, testées sans Spark) : un lot dont le premier offset dépasse le prochain attendu, ou dont les offsets ne sont pas contigus,
signale des messages supprimés par Kafka AVANT d'avoir été lus. Ils ne sont jamais sautés en silence : voir `ingest_gaps` et le mode strict du pipeline."""
from __future__ import annotations

from typing import Iterable


class OffsetGapError(RuntimeError):
    """Un trou d'offsets a été détecté en mode strict : arrêt plutôt que perte silencieuse."""


def detect_gaps(stats: Iterable[dict], known_next: dict[tuple[str, int], int]) -> list[dict]:
    """`stats` : un dictionnaire par (topic, partition) du lot {topic, partition, first, last, count}. `known_next` : prochain offset attendu (ce qui a déjà été ingéré).
    Renvoie une liste de trous {topic, partition, expected, first_available, lost}."""
    gaps = []
    for s in stats:
        key = (s["topic"], s["partition"])
        expected = known_next.get(key)
        first, last, count = s["first"], s["last"], s["count"]
        if expected is not None and first > expected:                                # des messages manquent avant ce lot
            gaps.append({"topic": s["topic"], "partition": s["partition"], "expected": expected, "first_available": first, "lost": first - expected})
        holes = (last - first + 1) - count                                           # des messages manquent à l'intérieur du lot
        if holes > 0:
            gaps.append({"topic": s["topic"], "partition": s["partition"], "expected": None, "first_available": first, "lost": holes})
    return gaps


def front(batch_max: dict[tuple[str, int], int], known: dict[tuple[str, int], int]) -> dict[tuple[str, int], int]:
    """Nouveau front de progression : monotone, jamais en arrière (un lot rejoué ne le fait pas reculer)."""
    out = dict(known)
    for key, last in batch_max.items():
        out[key] = max(out.get(key, 0), last + 1)
    return out


def snapshot_ready(cut: dict[int, int], progress: dict[int, int], partitions: Iterable[int]) -> list[str]:
    """Problèmes qui empêchent de publier un instantané : pour CHAQUE partition attendue (y compris sans message), le traitement doit avoir couvert tout ce qui précède la coupure.
    Une partition vide a une coupure de 0 : rien à couvrir. Une partition inconnue du front de progression alors que la coupure est > 0 : traitement en retard."""
    problems = []
    for p in sorted(set(partitions) | set(cut)):
        needed = cut.get(p, 0)
        have = progress.get(p, 0)
        if have < needed:
            problems.append(f"partition {p} : traitement à l'offset {have}, coupure {needed}")
    return problems
