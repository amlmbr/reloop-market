"""Fixtures des tests d'authentification : jetons Keycloak RÉELS par rôle, URL de la passerelle et des services (profil Compose `core`)."""
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for p in (ROOT / "tests" / "integration" / "auth", ROOT / "Backend" / "data" / "database", ROOT / "Backend" / "services" / "catalog-service"):
    sys.path.insert(0, str(p))

# test_catalog_graphql charge le catalogue dans ce processus : mêmes stubs gRPC que ses tests unitaires (générés dans un dossier temporaire).
runpy.run_path(str(ROOT / "Backend" / "services" / "catalog-service" / "tests" / "unit" / "conftest.py"))
