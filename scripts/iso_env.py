"""Charge `.env.iso` (pile isolée `reloop-iso`) dans l'environnement AVANT d'importer les modules qui lisent `.env` (ils ne remplacent jamais une variable déjà présente), puis exécute un script.

    python scripts/iso_env.py Backend/data/database/seeds/seed.py
"""
from __future__ import annotations

import os
import runpy
import sys
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
for k, v in dotenv_values(ROOT / ".env.iso").items():
    if v is not None:
        os.environ[k] = v
if len(sys.argv) < 2:
    raise SystemExit(__doc__)
script = Path(sys.argv[1]).resolve()
sys.argv = [str(script), *sys.argv[2:]]
sys.path.insert(0, str(script.parent))
runpy.run_path(str(script), run_name="__main__")
