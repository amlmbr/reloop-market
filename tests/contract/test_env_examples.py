"""Chaque service qui a une image possède son `.env.example`, à jour avec docker-compose.yml, sans aucune valeur secrète."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import gen_env_examples  # noqa: E402


def test_every_service_has_an_up_to_date_env_example():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "gen_env_examples.py"), "--check"], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stdout + r.stderr


def test_no_env_example_carries_a_secret_value():
    bad = []
    for folder in gen_env_examples.folders():
        for line in (folder / ".env.example").read_text(encoding="utf-8").splitlines():
            key, _, value = line.lstrip("# ").partition("=")
            if re.fullmatch(r"[A-Z0-9_]+", key) and gen_env_examples.SECRET.search(key) and value.strip():
                bad.append(f"{folder.relative_to(ROOT).as_posix()} : {key}")
    assert not bad, bad
