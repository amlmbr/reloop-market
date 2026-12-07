"""Isolation des exécutions de test (tests/run_guard.py) : verrou exclusif, héritage par les processus enfants, reprise d'un verrou mort,
marque des données et périmètre de purge. Sans pile ni réseau : un dossier d'état temporaire remplace `.test-run/` (le vrai verrou n'est jamais touché)."""
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import run_guard as rg

GUARD = str(Path(rg.__file__))
MONGO_SKU = re.compile(r"^[A-Z0-9][A-Z0-9-]{2,63}$")        # même motif que le validateur du catalogue (init-catalog.js)


@pytest.fixture()
def state(monkeypatch):
    """Dossier d'état jetable (sous `.test-run/`, ignoré par git) : le vrai verrou et le vrai registre ne sont jamais touchés."""
    import shutil
    import uuid
    base = rg.STATE / f"guard-test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setattr(rg, "STATE", base)
    for k in (rg.ENV_ID, rg.ENV_TOKEN):
        monkeypatch.delenv(k, raising=False)                  # restauré à la fin : l'exécution réelle (si elle existe) n'est pas perturbée
    yield base
    shutil.rmtree(base, ignore_errors=True)


def cli(state, *args, env_extra=None):
    import os
    env = {k: v for k, v in os.environ.items() if k not in (rg.ENV_ID, rg.ENV_TOKEN)}
    env["RELOOP_TEST_STATE_DIR"] = str(state)
    env.update(env_extra or {})
    return subprocess.run([sys.executable, GUARD, *args], capture_output=True, text=True, env=env, timeout=60)


def test_a_second_run_is_refused_while_the_first_is_alive_and_names_the_holder(state):
    first = rg.acquire("premiere")
    assert first.owner and re.fullmatch(r"R[0-9A-F]{6}", first.run_id)
    other = cli(state, "acquire", "--label", "seconde")                       # un AUTRE processus, sans l'identité du premier
    assert other.returncode == rg.EXIT_LOCKED
    assert first.run_id in other.stderr and "premiere" in other.stderr and "séquentielles" in other.stderr
    rg.release(first)
    again = cli(state, "acquire", "--label", "apres", "--pid", str(__import__("os").getpid()))
    assert again.returncode == 0 and json.loads(again.stdout)["run_id"] != first.run_id


def test_a_child_process_inherits_the_run_instead_of_competing_for_the_lock(state):
    first = rg.acquire("parent")
    child = cli(state, "acquire", "--label", "enfant", env_extra=first.as_env())
    assert child.returncode == 0
    got = json.loads(child.stdout)
    assert got["owner"] is False and got["run_id"] == first.run_id and got["token"] == first.token
    forged = cli(state, "acquire", "--label", "intrus", env_extra={rg.ENV_ID: first.run_id, rg.ENV_TOKEN: "jeton-falsifie"})
    assert forged.returncode == rg.EXIT_LOCKED                                # un identifiant sans le bon jeton n'ouvre rien
    rg.release(first)


def test_a_lock_whose_process_is_dead_is_taken_over_and_its_run_is_recorded_as_abandoned(state):
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    assert not rg.pid_alive(dead.pid)
    state.mkdir(parents=True)
    (state / "lock.json").write_text(json.dumps({"run_id": "RDEAD01", "token": "x", "pid": dead.pid, "label": "crash", "started_at": "2026-01-01T00:00:00+00:00"}))
    rg.update_ledger("RDEAD01", status="running", started_at="2026-01-01T00:00:00+00:00")
    mine = rg.acquire("reprise")
    assert mine.owner and mine.run_id != "RDEAD01"
    assert json.loads((state / "runs" / "RDEAD01.json").read_text())["status"] == "abandoned"
    assert rg.owned_run_ids() == {mine.run_id, "RDEAD01"}                     # seule la preuve du registre rend une exécution morte récupérable
    rg.mark_reclaimed({"RDEAD01", mine.run_id})
    assert json.loads((state / "runs" / "RDEAD01.json").read_text())["status"] == "reclaimed" and rg.owned_run_ids() == {mine.run_id}
    rg.release(mine)


def test_without_an_active_run_nothing_can_be_named_or_purged(state):
    with pytest.raises(RuntimeError, match="aucune exécution de test active"):
        rg.new_sku("X")
    with pytest.raises(RuntimeError):
        rg.owned_run_ids()


def test_a_test_sku_carries_the_run_mark_and_the_purge_pattern_matches_only_owned_products(state):
    mine, theirs = rg.acquire("a"), "RL-TST-R0BEEF0-CUST-ABCDEF12"
    skus = [rg.new_sku(g) for g in ("cust", "Rcpt", "weird group!*", "")]
    assert all(MONGO_SKU.match(s) and rg.run_tag_of(s) == mine.run_id for s in skus), skus
    assert skus[2].startswith(f"RL-TST-{mine.run_id}-WEIRDG-")
    pattern = re.compile(rg.owned_sku_regex({mine.run_id}))
    assert all(pattern.match(s) for s in skus)
    for foreign in (theirs, "RL-TST-0001", "RL-TST-ABCDEF1234", "RL-TST-E2E-1234ABCD", "RL-TST-" + mine.run_id, "XRL-TST-" + mine.run_id + "-A"):
        assert not pattern.match(foreign), foreign                            # autre exécution, ancien format sans marque, produit réel : jamais dans le périmètre
    assert rg.run_tag_of("RL-TST-0001") is None
    rg.release(mine)


def test_the_window_for_tables_without_a_product_link_starts_at_the_run_start_on_the_database_clock(state):
    mine = rg.acquire("fenetre")
    skew = timedelta(seconds=37)
    start = rg.db_window_start(datetime.now(timezone.utc) + skew)             # base en avance de 37 s sur l'hôte
    assert abs((start - (datetime.fromisoformat(json.loads((state / "runs" / f"{mine.run_id}.json").read_text())["started_at"]) + skew)).total_seconds()) < 1
    assert rg.db_window_start(datetime.now(timezone.utc) + timedelta(hours=5)) == start     # le décalage est mesuré UNE fois puis mémorisé
    rg.release(mine)


def test_status_reports_the_holder_without_secrets(state):
    assert json.loads(cli(state, "status").stdout) == {"locked": False, "holder": None}
    first = rg.acquire("visible")
    status = json.loads(cli(state, "status").stdout)
    assert status["locked"] and status["holder"]["run_id"] == first.run_id and "token" not in status["holder"] and first.token not in json.dumps(status)
    rg.release(first)


# ---- garde-fou statique : aucun test ne crée un produit sans la marque d'exécution ---------------------------------------------------------
# Les SKU volontairement REFUSÉS par le service (jamais créés) restent des littéraux : ils n'ont aucune donnée à purger.
NEVER_CREATED = ("RL-TST-FORGED1", "RL-TST-DSC-BAD00001", "RL-TST-NGX-FORB0001")


def test_no_test_creates_a_product_whose_sku_lacks_the_run_mark():
    root = Path(rg.__file__).resolve().parent
    offenders = []
    for path in list(root.rglob("*.py")) + [p for p in root.rglob("*.ts") if "node_modules" not in p.parts]:
        if path.name in ("run_guard.py", "test_run_guard.py") or {".venv", "test-results", "node_modules", "__pycache__"} & set(path.parts):
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if line.lstrip().startswith(("*", "/**", "//", "#")):
                continue                                      # commentaires et en-têtes de documentation : aucun produit créé
            code = line.split("#", 1)[0] if path.suffix == ".py" else line.split("//", 1)[0]
            if "RL-TST-" not in code or any(x in code for x in NEVER_CREATED):
                continue
            if re.search(r"RL-TST-[^`\"'\n]*\{uuid|RL-TST-[\"'] \+|RL-TST-E2E-|RL-TST-\d|RL-TST-\$\{Math", code) or re.search(r"[\"']RL-TST-[A-Z0-9]+[\"']", code) and "$regex" not in code:
                offenders.append(f"{path.relative_to(root)}:{n}: {line.strip()[:110]}")
    assert not offenders, "SKU de test sans marque d'exécution (utiliser run_guard.new_sku / e2eSku) :\n" + "\n".join(offenders)
