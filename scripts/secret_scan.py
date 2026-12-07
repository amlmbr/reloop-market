#!/usr/bin/env python3
"""Recherche de secrets dans les fichiers qui seraient versionnés (exigence du sujet : aucun mot de passe dans le dépôt).

Deux contrôles :
  1. FUITE DE VALEURS : aucune valeur secrète du `.env` local (s'il existe) n'apparaît dans un fichier versionné. C'est le contrôle le plus fiable.
  2. MOTIFS : clés privées, jetons connus (AWS, GitHub, Slack), affectations `password|secret|token|api_key = <valeur littérale>`.
Les mots de passe PUBLICS de démonstration (`reloop_demo`) et les valeurs de substitution (`${VAR}`, `changeme`, `<...>`) sont admis.
Fichiers ignorés : ceux de .gitignore (listés via `git ls-files` si le dépôt Git existe, sinon parcours avec exclusions équivalentes).

  python scripts/secret_scan.py          # code de sortie 1 si une fuite ou un motif suspect est trouvé ; n'affiche JAMAIS la valeur
"""
from __future__ import annotations

import re
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "node_modules", ".venv", "dist", "target", "test-results", "__pycache__", ".expo", "captures", "playwright-report", ".pytest_cache"}
SKIP_FILES = {".env", ".local-pg.env", "package-lock.json"}
SKIP_SUFFIX = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2", ".gz", ".tar", ".zip", ".jar", ".pdf", ".docx", ".pptx", ".parquet"}
PUBLIC_OK = (":'", "reloop_demo", "changeme", "change-me", "example", "placeholder", "dummy", "<", "${", "$(", "os.environ", "getenv", "process.env", "secrets.token", "test-only", "xxxxx", "****")

PATTERNS = [
    ("clé privée", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("clé AWS", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("jeton GitHub", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("jeton Slack", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}")),
    ("affectation littérale", re.compile(r"""(?i)\b(?:password|passwd|secret|api[_-]?key|access[_-]?token)\b["']?\s*[:=]\s*["']([A-Za-z0-9+/_\-\.]{12,})["']""")),
]


def files() -> list[Path]:
    try:
        out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT, capture_output=True, check=True).stdout.decode().split("\0")
        listed = [ROOT / p for p in out if p]
    except (OSError, subprocess.CalledProcessError):
        listed = [p for p in ROOT.rglob("*") if p.is_file() and not (set(p.relative_to(ROOT).parts) & SKIP_DIRS)]
    return [p for p in listed if p.is_file() and p.name not in SKIP_FILES and p.suffix.lower() not in SKIP_SUFFIX and not (set(p.relative_to(ROOT).parts) & SKIP_DIRS)]


def env_secrets() -> dict[str, str]:
    """Valeurs du .env qui ressemblent à des secrets (clés *PASSWORD*, *SECRET*, *KEY*, *TOKEN*) et assez longues pour ne pas produire de faux positifs."""
    f = ROOT / ".env"
    found = {}
    example = (ROOT / ".env.example").read_text(encoding="utf-8") if (ROOT / ".env.example").exists() else ""
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, _, v = line.partition("=")
                # une valeur identique à celle de .env.example est PUBLIQUE par construction (URL, identifiant) : seules les valeurs générées par setup.py sont des secrets
                if re.search(r"PASSWORD|SECRET|_KEY|TOKEN", k, re.I) and len(v.strip()) >= 12 and f"{k.strip()}={v.strip()}" not in example:
                    found[k.strip()] = v.strip()
    return found


def main() -> int:
    secrets = env_secrets()
    problems: list[str] = []
    scanned = 0
    for p in files():
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        scanned += 1
        rel = p.relative_to(ROOT).as_posix()
        for name, val in secrets.items():
            if val in text:
                problems.append(f"{rel} : contient la valeur de {name} (.env)")
        for lineno, line in enumerate(text.splitlines(), 1):
            for label, rx in PATTERNS:
                m = rx.search(line)
                if m and not any(ok in line.lower() for ok in PUBLIC_OK):
                    problems.append(f"{rel}:{lineno} : {label}")
    print(f"[secrets] {scanned} fichiers analysés ; {len(secrets)} valeur(s) secrète(s) du .env recherchée(s) ; motifs : {len(PATTERNS)}")
    for pb in problems:
        print("  x", pb)
    print("[secrets] " + ("ÉCHEC : " + str(len(problems)) + " problème(s)" if problems else "OK : aucun secret trouvé"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
