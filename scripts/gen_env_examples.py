#!/usr/bin/env python3
"""Génère un `.env.example` dans le dossier de chaque service, à partir de docker-compose.yml (valeurs réellement utilisées) et de la configuration
du code (variables facultatives et leur défaut). Aucun secret n'est écrit : les secrets restent dans le `.env` racine (scripts/setup.py).

    python scripts/gen_env_examples.py            # (re)génère
    python scripts/gen_env_examples.py --check    # échoue si un fichier n'est pas à jour (tests/contract/test_env_examples.py)
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SECRET = re.compile(r"(PASSWORD|SECRET|SECRET_KEY|ACCESS_KEY|API_KEY|PSEUDO_KEY)$")
INTERPOLATION = re.compile(r"\$\{([A-Z0-9_]+)(?:(:?[-?])([^${}]*))?\}")


def folders() -> dict[Path, tuple[str, dict[str, str]]]:
    """dossier du service -> (nom Compose, variables d'environnement)."""
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    out = {}
    for name, service in compose["services"].items():
        build = service.get("build")
        if not build or name.startswith("migrate-"):    # un job de migration n'est pas un service
            continue
        if isinstance(build, str):
            folder = ROOT / build
        else:
            folder = (ROOT / build["context"] / build.get("dockerfile", "Dockerfile")).parent
        out[folder.resolve()] = (name, {k: "" if v is None else str(v) for k, v in (service.get("environment") or {}).items()})
    return out


def resolve(key: str, value: str) -> tuple[str, str]:
    """Valeur d'exemple et commentaire : défaut Compose quand il existe, sinon renvoi vers la variable du .env racine."""
    sources: list[str] = []

    def one(m: re.Match) -> str:
        name, operator, default = m.group(1), m.group(2), m.group(3) or ""
        if operator in (":-", "-") and not SECRET.search(name) and not SECRET.search(key):
            return default
        sources.append(name)
        return ""

    previous = None
    while value != previous:
        previous, value = value, INTERPOLATION.sub(one, value)
    if SECRET.search(key):
        return "", f"secret : {', '.join(sources) or 'à fournir'} (.env racine)"
    return value, f"voir {', '.join(sources)} (.env racine)" if sources else ""


def code_defaults(folder: Path) -> dict[str, str]:
    """Variables lues par le code, avec leur défaut : Spring (application.yml), pydantic-settings (core/config.py), os.environ."""
    out: dict[str, str] = {}
    for yml in sorted(folder.glob("src/main/resources/application*.y*ml")):          # triés : l'ordre de glob dépend du système (Windows alphabétique, Linux quelconque)
        for name, default in re.findall(r"\$\{([A-Z][A-Z0-9_]+):([^${}]*)\}", yml.read_text(encoding="utf-8")):
            out.setdefault(name, default)
    config = folder / "app" / "core" / "config.py"
    if config.exists():
        for node in ast.walk(ast.parse(config.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.ClassDef) and node.name == "Settings"):
                continue
            prefix = next((kw.value.value for stmt in node.body if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Call)
                           for kw in stmt.value.keywords if kw.arg == "env_prefix"), "")
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
                    value = stmt.value.value if isinstance(stmt.value, ast.Constant) else None
                    if value is not None:
                        out.setdefault(prefix + stmt.target.id.upper(), str(value).lower() if isinstance(value, bool) else str(value))
    for script in sorted(folder.glob("*.py")):                                              # triés : sinon le contrôle diffère entre Windows et Linux (CI)
        for name, default in re.findall(r"os\.(?:environ\.get|getenv)\(\s*[\"']([A-Z0-9_]+)[\"']\s*,\s*[\"']([^\"']*)[\"']", script.read_text(encoding="utf-8")):
            out.setdefault(name, default)
    return out


def render(folder: Path, name: str, environment: dict[str, str]) -> str:
    lines = [f"# Variables de {name} (valeurs du réseau Docker Compose).",
             "# Fichier généré : python scripts/gen_env_examples.py — ne pas modifier à la main.",
             "# Aucun secret ici : ils sont générés dans le .env racine par scripts/setup.py.", ""]
    for key, raw in environment.items():
        value, comment = resolve(key, raw)
        if comment:
            lines.append(f"# {comment}")
        lines.append(f"{key}={value}")
    optional = {k: v for k, v in code_defaults(folder).items() if k not in environment}
    if optional:
        lines += ["", "# --- Facultatives : valeur par défaut du code ---"]
        lines += [f"# {k}=" + ("" if SECRET.search(k) else v) for k, v in optional.items()]
    return "\n".join(lines) + "\n"


def main(check: bool) -> int:
    stale = []
    for folder, (name, environment) in sorted(folders().items()):
        target = folder / ".env.example"
        wanted = render(folder, name, environment)
        current = target.read_text(encoding="utf-8") if target.exists() else None
        if current != wanted:
            stale.append(target.relative_to(ROOT).as_posix())
            if not check:
                target.write_text(wanted, encoding="utf-8", newline="\n")
    if check and stale:
        print("à régénérer (python scripts/gen_env_examples.py) : " + ", ".join(stale))
        return 1
    print(f"{len(folders())} services ; {'à jour' if check else f'{len(stale)} fichier(s) écrit(s)'}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main("--check" in sys.argv))
