"""Surveillance des demandes en attente (extension A3) : quand une pièce certifiée devient disponible, la demande passe d'elle-même à « propositions disponibles ».

Ce que fait la boucle : toutes les N secondes, elle relance la correspondance des demandes SUBMITTED / NO_MATCH. Ce qu'elle ne fait JAMAIS : réserver, accepter ou
écrire à quelqu'un. La réservation reste une décision explicite de l'utilisateur ; ici on ne fait que rendre la proposition visible (et publier `repair.matched`).
Une panne d'un service voisin ne doit pas arrêter la boucle : l'erreur est journalisée et le tour suivant réessaie.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

log = logging.getLogger("reloop.repairs.watcher")


async def auto_match_loop(service: Any, interval_seconds: float, stop: asyncio.Event) -> None:
    """Appelle `service.rematch_waiting()` (bloquant, donc dans un thread) à intervalle fixe jusqu'à l'arrêt demandé."""
    while not stop.is_set():
        try:
            changed = await asyncio.to_thread(service.rematch_waiting)
            if changed:
                log.info("correspondance automatique : %s demande(s) ont maintenant des propositions", changed, extra={"event": "auto_match", "changed": changed})
        except Exception as e:  # noqa: BLE001 : la boucle de surveillance ne doit jamais mourir
            log.warning("correspondance automatique impossible ce tour-ci : %s", e, extra={"event": "auto_match_failed"})
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            pass
