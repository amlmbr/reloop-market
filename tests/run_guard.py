"""Isolation des exécutions de test : verrou exclusif, identité d'exécution, propriété des données.

POURQUOI. Les tests d'intégration et e2e partagent UNE pile réelle (PostgreSQL, MongoDB, services). Deux exécutions simultanées se détruisaient
mutuellement leurs données (la purge supprimait tout `RL-TST-*`). Trois règles, appliquées par le code et non par la discipline :

1. **Une seule exécution à la fois** : verrou fichier exclusif (`.test-run/lock.json`), exigé par le lanceur officiel, par pytest dès qu'un test
   d'intégration est sélectionné, et par Playwright (global-setup). Une seconde exécution est REFUSÉE (code 3) avec le nom du détenteur ; un verrou
   dont le processus est mort est repris et son exécution marquée « abandonnée ».
2. **Chaque exécution a une identité** `R<6 hex>` : tous les produits de test portent `RL-TST-<identité>-…` (voir `new_sku`).
3. **Une exécution ne supprime que ce qu'elle possède** : ses produits (SKU marqués) et leurs dépendances ; pour les tables sans lien produit
   (clients de test, réparations, clés d'idempotence, outbox) uniquement les lignes créées DEPUIS le début de l'exécution (horloge de la base).
   Les exécutions abandonnées (processus mort) restent identifiables par leur registre et sont récupérées par leur marque ; les données
   anciennes SANS marque ne sont jamais supprimées automatiquement (`scripts/test_residue.py`).

Le module n'importe que la bibliothèque standard : il sert de plugin pytest (`-p run_guard`), de bibliothèque et de ligne de commande.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import socket
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = Path(os.environ.get("RELOOP_TEST_STATE_DIR") or ROOT / ".test-run")
ENV_ID, ENV_TOKEN = "RELOOP_TEST_RUN_ID", "RELOOP_TEST_RUN_TOKEN"
EXIT_LOCKED = 3
SKU_PREFIX = "RL-TST-"


class RunLocked(RuntimeError):
    """Une autre exécution vivante détient le verrou."""


# ------------------------------------------------------------------------------------------------------------------------ utilitaires
def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)           # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259     # STILL_ACTIVE
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _lock_path() -> Path:
    return STATE / "lock.json"


def _ledger(run_id: str) -> Path:
    return STATE / "runs" / f"{run_id}.json"


def _read(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def update_ledger(run_id: str, **fields) -> dict:
    rec = _read(_ledger(run_id)) or {"run_id": run_id}
    rec.update(fields)
    _write(_ledger(run_id), rec)
    return rec


# ------------------------------------------------------------------------------------------------------------------------ verrou
class Run:
    def __init__(self, run_id: str, token: str, owner: bool):
        self.run_id, self.token, self.owner = run_id, token, owner

    def as_env(self) -> dict[str, str]:
        return {ENV_ID: self.run_id, ENV_TOKEN: self.token}


def inherited() -> Run | None:
    """L'exécution déjà ouverte par un processus parent (lanceur, pytest, Playwright), si son verrou est toujours le nôtre."""
    rid, tok = os.environ.get(ENV_ID), os.environ.get(ENV_TOKEN)
    lock = _read(_lock_path())
    if rid and tok and lock and lock.get("token") == tok and lock.get("run_id") == rid and pid_alive(int(lock.get("pid", 0))):
        return Run(rid, tok, owner=False)
    return None


def acquire(label: str, holder_pid: int | None = None) -> Run:
    """Ouvre une exécution : exclusive, ou héritée du parent. Lève RunLocked si une autre exécution VIVANTE détient le verrou."""
    got = inherited()
    if got:
        return got
    STATE.mkdir(parents=True, exist_ok=True)
    pid = holder_pid or os.getpid()
    for _ in range(3):
        run_id, token = "R" + secrets.token_hex(3).upper(), secrets.token_hex(16)
        body = {"run_id": run_id, "token": token, "pid": pid, "label": label, "host": socket.gethostname(), "started_at": _now()}
        try:
            fd = os.open(_lock_path(), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            held = _read(_lock_path())
            if held and pid_alive(int(held.get("pid", 0))):
                raise RunLocked(f"une autre exécution de test est en cours : {held.get('run_id')} ({held.get('label')}, pid {held.get('pid')}, "
                                f"depuis {held.get('started_at')}). Les suites partagent une pile réelle : attendre sa fin (exécutions séquentielles).")
            if held:
                update_ledger(held["run_id"], status="abandoned", abandoned_at=_now(), note="processus détenteur mort : données reprises par leur marque")
            try:
                _lock_path().unlink()
            except FileNotFoundError:
                pass
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(body, f)
        update_ledger(run_id, label=label, pid=pid, host=body["host"], started_at=body["started_at"], status="running")
        os.environ.update({ENV_ID: run_id, ENV_TOKEN: token})
        return Run(run_id, token, owner=True)
    raise RunLocked("verrou de test indisponible après plusieurs tentatives")


def release(run: Run, status: str = "finished") -> None:
    if not run.owner:
        return
    held = _read(_lock_path())
    if held and held.get("token") == run.token:
        try:
            _lock_path().unlink()
        except FileNotFoundError:
            pass
    update_ledger(run.run_id, status=status, finished_at=_now())
    for k in (ENV_ID, ENV_TOKEN):
        os.environ.pop(k, None)


def current_run() -> Run:
    """L'exécution active (héritée ou ouverte). Sans elle, impossible de nommer ni de purger des données : erreur explicite."""
    got = inherited()
    if not got:
        raise RuntimeError("aucune exécution de test active : lancer par `python scripts/run_tests.py`, par pytest (verrou automatique) ou par `npm run e2e`")
    return got


def run_id() -> str:
    return current_run().run_id


# ------------------------------------------------------------------------------------------------------------------------ propriété des données
def new_sku(group: str = "X") -> str:
    """SKU d'un produit de test : `RL-TST-<exécution>-<groupe>-<hasard>` (conforme à `^[A-Z0-9][A-Z0-9-]{2,63}$`)."""
    g = re.sub(r"[^A-Z0-9]", "", group.upper())[:6] or "X"
    return f"{SKU_PREFIX}{run_id()}-{g}-{uuid.uuid4().hex[:8].upper()}"


def run_tag_of(sku: str) -> str | None:
    m = re.match(rf"^{SKU_PREFIX}(R[0-9A-F]{{6}})-", sku or "")
    return m.group(1) if m else None


def owned_run_ids() -> set[str]:
    """Exécutions dont CETTE exécution peut supprimer les données : la sienne, plus les exécutions ABANDONNÉES (détenteur mort, prouvé par le registre)."""
    own = {run_id()}
    runs = STATE / "runs"
    if runs.is_dir():
        for p in runs.glob("R*.json"):
            rec = _read(p)
            if rec and rec.get("status") == "abandoned":
                own.add(rec["run_id"])
    return own


def owned_sku_regex(ids: set[str] | None = None) -> str:
    return "^" + SKU_PREFIX + "(" + "|".join(sorted(ids if ids is not None else {run_id()})) + ")-"


def mark_reclaimed(ids: set[str]) -> None:
    for rid in ids - {run_id()}:
        update_ledger(rid, status="reclaimed", reclaimed_at=_now(), reclaimed_by=run_id())


def db_window_start(db_now) -> datetime:
    """Début de l'exécution exprimé à l'horloge de la BASE (la plus fiable pour comparer à `created_at`).
    `db_now` : datetime actuel de la base. Le décalage horloge hôte/base est mesuré une fois et mémorisé."""
    rec = _read(_ledger(run_id())) or {}
    if "db_offset_s" not in rec:
        rec = update_ledger(run_id(), db_offset_s=(db_now - datetime.now(timezone.utc)).total_seconds())
    return datetime.fromisoformat(rec["started_at"]) + timedelta(seconds=float(rec["db_offset_s"]))


# ------------------------------------------------------------------------------------------------------------------------ plugin pytest
def pytest_collection_finish(session):
    """Verrou exigé dès qu'un test d'intégration est sélectionné (les tests unitaires et de contrat n'en ont pas besoin)."""
    import pytest
    if any(it.get_closest_marker("integration") for it in session.items):
        try:
            session.config._run_guard = acquire("pytest " + " ".join(session.config.invocation_params.args)[:80])
        except RunLocked as e:
            pytest.exit(str(e), returncode=EXIT_LOCKED)


def pytest_sessionfinish(session, exitstatus):
    run = getattr(session.config, "_run_guard", None)
    if run:
        release(run, "finished" if exitstatus == 0 else "finished-with-failures")


# ------------------------------------------------------------------------------------------------------------------------ ligne de commande
def _cli(argv: list[str]) -> int:
    """  run_guard.py status
         run_guard.py acquire --label X [--pid N]   -> JSON {run_id, token}  (Playwright : le détenteur est son processus Node)
         run_guard.py release --token T"""
    cmd = argv[0] if argv else "status"
    opts = dict(zip(argv[1::2], argv[2::2]))
    if cmd == "status":
        held = _read(_lock_path())
        alive = bool(held and pid_alive(int(held.get("pid", 0))))
        public = {k: v for k, v in (held or {}).items() if k != "token"}                  # le jeton d'héritage n'est jamais affiché
        print(json.dumps({"locked": alive, "holder": public if alive else None}, ensure_ascii=False))
        return 0
    if cmd == "acquire":
        try:
            run = acquire(opts.get("--label", "cli"), int(opts["--pid"]) if "--pid" in opts else None)
        except RunLocked as e:
            print(str(e), file=sys.stderr)
            return EXIT_LOCKED
        print(json.dumps({"run_id": run.run_id, "token": run.token, "owner": run.owner}))
        return 0
    if cmd == "release":
        held = _read(_lock_path())
        if held and held.get("token") == opts.get("--token"):
            release(Run(held["run_id"], held["token"], owner=True))
        return 0
    print(_cli.__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
