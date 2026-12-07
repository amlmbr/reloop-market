#!/usr/bin/env python3
"""Garde-fou de documentation du code : chaque fichier source doit commencer par un commentaire qui dit son RÔLE (Python : docstring ; TypeScript : /** … */ ;
Java : Javadoc de la classe). Échoue (code 1) si un fichier n'en a pas : utilisé par la CI et par scripts/run_tests.py (niveau « static »).

    python scripts/check_headers.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP = {"node_modules", ".venv", "dist", "target", "test-results", "__pycache__", ".expo", "captures", "build", "playwright-report"}

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def sources(patterns: tuple[str, ...]):
    for pat in patterns:
        for p in ROOT.rglob(pat):
            if not (set(p.relative_to(ROOT).parts) & SKIP) and p.is_file() and p.stat().st_size > 0 and not p.name.endswith(".d.ts"):
                yield p


def python_ok(text: str) -> bool:
    t = re.sub(r"^#!.*\n", "", text.lstrip()).lstrip()
    return t.startswith(('"""', "'''", "#"))


def ts_ok(text: str) -> bool:
    return bool(re.match(r"\s*(/\*|//)", text))


def java_ok(text: str) -> bool:
    m = re.search(r"^(public |final |abstract )*(class|interface|record|enum|@interface) ", text, re.M)
    head = text[: m.start()] if m else text
    return "/**" in head or "/*" in head


def main() -> int:
    missing: list[str] = []
    total = 0
    for pats, check in ((("*.py",), python_ok), (("*.ts", "*.tsx"), ts_ok), (("*.java",), java_ok)):
        for p in sources(pats):
            total += 1
            if not check(p.read_text(encoding="utf-8", errors="ignore")):
                missing.append(p.relative_to(ROOT).as_posix())
    print(f"[en-têtes] {total} fichiers source analysés")
    for m in missing:
        print("  x sans commentaire d'en-tête :", m)
    print("[en-têtes] " + (f"ÉCHEC : {len(missing)} fichier(s)" if missing else "OK : tous les fichiers disent leur rôle"))
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
