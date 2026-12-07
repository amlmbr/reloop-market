"""Plugin pytest : pose automatiquement les marqueurs de niveau d'après le dossier du test (aucun décorateur à répéter dans chaque fichier).

    tests/contract/**              -> contract
    tests/integration/<groupe>/**  -> integration + <groupe>   (db, auth, services, repairs, data)
"""
from pathlib import Path

GROUPS = {"db", "auth", "services", "repairs", "data"}


def pytest_collection_modifyitems(config, items):
    for item in items:
        parts = Path(str(item.fspath)).parts
        if "tests" not in parts:
            continue
        rest = parts[parts.index("tests") + 1:]
        if rest and rest[0] == "contract":
            item.add_marker("contract")
        elif len(rest) > 1 and rest[0] == "integration":
            item.add_marker("integration")
            if rest[1] in GROUPS:
                item.add_marker(rest[1])
