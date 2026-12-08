"""Envois SIMULTANÉS : la même requête libérée au même instant par une barrière. Aucune réponse 5xx n'est tolérée."""
import threading
from concurrent.futures import ThreadPoolExecutor

SENDS = 6


def burst(send, sends: int = SENDS):
    """Appelle `send` depuis `sends` fils libérés ensemble. Renvoie (réponses, codes triés)."""
    gate = threading.Barrier(sends, timeout=30)

    def one(_):
        gate.wait()
        return send()

    with ThreadPoolExecutor(sends) as pool:
        answers = list(pool.map(one, range(sends)))
    codes = sorted(a.status_code for a in answers)
    assert codes[-1] < 500, [(a.status_code, a.text[:300]) for a in answers if a.status_code >= 500][:2]
    return answers, codes


def first_ok(answers, *statuses):
    """Au moins une réponse a réussi ; renvoie la première."""
    ok = [a for a in answers if a.status_code in (statuses or (200, 201))]
    assert ok, [(a.status_code, a.text[:300]) for a in answers]
    return ok[0]
