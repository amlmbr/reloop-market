#!/usr/bin/env python3
"""Versions RÉELLEMENT embarquées dans les jars des services Java (BOOT-INF/lib), lues dans les conteneurs en marche ou dans des jars donnés.

    python scripts/embedded_versions.py reloop-market-orders-service-1 reloop-market-stock-service-1 reloop-market-payment-service-1

Lombok est une dépendance de COMPILATION (portée `provided`) : le processeur d'annotations de la construction est celui de la propriété `lombok.version` du parent
Spring Boot ; la ligne « Lombok » ci-dessous dit si, EN PLUS, la bibliothèque a été empaquetée dans le jar (constat à reporter tel quel).
"""
from __future__ import annotations

import io
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

WANTED = {
    "Spring Boot": r"spring-boot-(\d[\w.\-]*)\.jar",
    "Spring Framework": r"spring-core-(\d[\w.\-]*)\.jar",
    "Spring Data JPA": r"spring-data-jpa-(\d[\w.\-]*)\.jar",
    "Spring Data Commons": r"spring-data-commons-(\d[\w.\-]*)\.jar",
    "Hibernate ORM": r"hibernate-core-(\d[\w.\-]*)\.jar",
    "Jakarta Persistence API": r"jakarta\.persistence-api-(\d[\w.\-]*)\.jar",
    "Pilote PostgreSQL": r"postgresql-(\d[\w.\-]*)\.jar",
    "HikariCP": r"HikariCP-(\d[\w.\-]*)\.jar",
    "Jackson (databind 3)": r"jackson-databind-(\d[\w.\-]*)\.jar",
    "Lombok (présent dans le jar)": r"lombok-(\d[\w.\-]*)\.jar",
}

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def jar_of(container: str, tmp: Path) -> Path:
    target = tmp / f"{container}.jar"
    subprocess.run(["docker", "cp", f"{container}:/app/app.jar", str(target)], check=True, capture_output=True)
    return target


def versions(jar: Path) -> dict[str, str]:
    names = [n.rsplit("/", 1)[-1] for n in zipfile.ZipFile(jar).namelist() if n.startswith("BOOT-INF/lib/") and n.endswith(".jar")]
    out = {}
    for label, pattern in WANTED.items():
        found = sorted({m.group(1) for n in names if (m := re.fullmatch(pattern, n))})
        out[label] = ", ".join(found) if found else "absent du jar"
    return out


def main() -> int:
    targets = sys.argv[1:]
    if not targets:
        print(__doc__)
        return 2
    rows = {}
    with tempfile.TemporaryDirectory() as t:
        for c in targets:
            p = Path(c) if c.endswith(".jar") else jar_of(c, Path(t))
            rows[c] = versions(p)
    print("| Composant | " + " | ".join(rows) + " |")
    print("|---|" + "---|" * len(rows))
    for label in WANTED:
        print(f"| {label} | " + " | ".join(rows[c][label] for c in rows) + " |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
