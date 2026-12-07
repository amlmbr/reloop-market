"""Exécute le job `fast` du pipeline CI (.github/workflows/ci.yml) dans un DOSSIER NEUF, sans Git ni GitHub Actions.

    .venv/Scripts/python scripts/run_ci_locally.py [--workdir D:/Temp/ci-run] [--evidence docs/evidence/cloture-20261120/02-ci-local.txt]

Ce que ce script reproduit : copie propre du dépôt (sans .venv, node_modules, dist, backups, .env), puis, dans l'ordre du workflow, les étapes `run:` du job `fast`.
Ce qu'il ne peut PAS reproduire (écarts, journalisés) : les actions `uses:` (checkout, setup-python, setup-node, upload-artifact : remplacées par la copie et les outils locaux) ;
`git diff --exit-code` (aucun dépôt Git : remplacé par la comparaison des empreintes de Frontend/packages/shared-types avant/après `npm run gen:types`) ;
`.venv/bin/` (Linux : remplacé par `.venv/Scripts/`) ; le certificat d'entreprise (Avast intercepte le TLS : `Backend/services/corporate-ca.pem` est passé à pip par PIP_CERT).
Ce n'est donc PAS un run GitHub : le lien d'un run n'existe pas (le projet n'est publié nulle part) ; c'est la preuve que les commandes du job passent dans un environnement vierge.
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
EXCLUDE = {".venv", "node_modules", "dist", "backups", ".expo", "test-results", "__pycache__", ".pytest_cache", "target", ".git"}


def copy_clean(dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst, ignore_errors=True)

    def ignore(_d, names):
        return [n for n in names if n in EXCLUDE or n == ".env" or n.endswith(".pyc")]
    shutil.copytree(ROOT, dst, ignore=ignore)


def digest(folder: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            h.update(p.relative_to(folder).as_posix().encode())
            h.update(p.read_bytes())
    return h.hexdigest()[:16]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", default="D:/Temp/reloop-ci-run")
    ap.add_argument("--evidence", default=None)
    a = ap.parse_args()
    work = Path(a.workdir)
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    steps = wf["jobs"]["fast"]["steps"]
    log: list[str] = [f"# Job « fast » de .github/workflows/ci.yml exécuté localement le {time.strftime('%Y-%m-%dT%H:%M:%S%z')}", f"# Dossier neuf : {work}", ""]
    code = 0
    t0 = time.time()
    copy_clean(work)
    log.append(f"copie propre du dépôt : OK ({time.time() - t0:.0f} s)")
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PIP_CERT": str(ROOT / "Backend" / "services" / "corporate-ca.pem"), "PIP_DISABLE_PIP_VERSION_CHECK": "1", "NODE_EXTRA_CA_CERTS": str(ROOT / "Backend" / "services" / "corporate-ca.pem")}
    bash = shutil.which("bash") or "bash"
    for s in steps:
        name = s.get("name") or s.get("uses")
        if "uses" in s:
            log.append(f"[ignorée] {name} : action GitHub (remplacée par la copie propre et les outils locaux)")
            continue
        cmd = s["run"]
        # adaptations Windows documentées dans l'en-tête
        cmd = cmd.replace(".venv/bin/pip", ".venv/Scripts/pip").replace("python scripts/", ".venv/Scripts/python scripts/").replace("python -m venv .venv", f'"{sys.executable}" -m venv .venv')
        if "git diff --exit-code" in cmd:
            types = work / "Frontend" / "packages" / "shared-types"
            before = digest(types)
            cmd = cmd.split("&& git diff")[0]
            step = subprocess.run([bash, "-e", "-c", cmd], cwd=work, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
            after = digest(types)
            ok = step.returncode == 0 and before == after
            log.append(f"[{'OK ' if ok else 'ÉCHEC'}] {name} (git absent : empreintes {before} -> {after})")
            if not ok:
                log.append((step.stdout + step.stderr)[-1500:])
                code = 1
            continue
        t = time.time()
        step = subprocess.run([bash, "-e", "-c", cmd], cwd=work, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        ok = step.returncode == 0
        tail = (step.stdout + step.stderr).strip().splitlines()[-12:]
        log.append(f"[{'OK ' if ok else 'ÉCHEC'}] {name} ({time.time() - t:.0f} s) : {cmd.splitlines()[0][:110]}")
        log += ["      " + re.sub(r"\s+$", "", l)[:200] for l in tail]
        if not ok:
            code = 1
            break
    log.append("")
    log.append(f"RÉSULTAT : {'toutes les étapes exécutables sont passées' if code == 0 else 'ÉCHEC'} ({time.time() - t0:.0f} s)")
    text = "\n".join(log)
    print(text)
    if a.evidence:
        Path(a.evidence).write_text(text + "\n", encoding="utf-8", newline="\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
