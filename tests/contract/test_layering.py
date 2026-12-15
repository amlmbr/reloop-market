"""Garde d'architecture (ADR-012) : chaque couche reste à sa place.

  - un contrôleur / routeur / résolveur GraphQL ne contient aucune requête SQL et n'importe pas le dépôt de données ;
  - un service métier Python n'importe pas le cadre HTTP (FastAPI, Starlette) ;
  - en Java, controller/ et service/ n'utilisent pas JdbcClient (le SQL est dans repository/) ; depuis l'ADR-040 aucun module Java ne l'utilise plus (JPA / Hibernate) ;
  - en Java, une entité JPA (@Entity) vit dans entity/ et n'est jamais importée par un contrôleur (l'API ne renvoie que des DTO) ; Hibernate ne modifie jamais le schéma (ddl-auto = none) ;
  - le nom du paquet Java suit le chemin du fichier (com.reloop.<domaine>…) et plus aucune trace de l'ancien paquet fr.efrei.reloop.
Le test lit les sources : aucun service n'a besoin de tourner.
"""
import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PY_SERVICES = [ROOT / "Backend" / "services" / s for s in ("catalog-service", "insights-service", "gateway-auth-service", "repairs-service", "assistant-service")]
JAVA_MODULES = ["orders-service", "stock-service", "payment-service"]
SQL = re.compile(r"\b(SELECT\s.+\sFROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM)\b", re.I | re.S)


def py_files(service: Path, *folders: str):
    for f in folders:
        d = service / "app" / f
        if d.exists():
            yield from sorted(d.rglob("*.py"))


def imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom):
            out.add(("." * n.level) + (n.module or ""))
            out.update(f"{('.' * n.level) + (n.module or '')}.{a.name}" for a in n.names)
        elif isinstance(n, ast.Import):
            out.update(a.name for a in n.names)
    return out


@pytest.mark.parametrize("service", PY_SERVICES, ids=lambda p: p.name)
def test_python_entry_layers_hold_no_sql_and_no_driver(service):
    bad = []
    for f in py_files(service, "routers", "graphql"):
        text = f.read_text(encoding="utf-8")
        if SQL.search(text):
            bad.append(f"{f.relative_to(ROOT)} : requête SQL")
        for imp in imports(f):
            if "psycopg" in imp or "pymongo" in imp or "repositories" in imp:
                bad.append(f"{f.relative_to(ROOT)} : importe {imp}")
    assert not bad, "\n".join(bad)


@pytest.mark.parametrize("service", PY_SERVICES, ids=lambda p: p.name)
def test_python_services_do_not_know_the_http_framework(service):
    bad = [f"{f.relative_to(ROOT)} : importe {imp}" for f in py_files(service, "services") for imp in imports(f) if imp.split(".")[0] in ("fastapi", "starlette")]
    assert not bad, "\n".join(bad)


@pytest.mark.parametrize("module", JAVA_MODULES)
def test_java_controllers_and_services_hold_no_sql(module):
    base = ROOT / "Backend" / "services" / module / "src" / "main" / "java"
    bad = []
    for layer in ("controller", "service"):
        for f in sorted(base.rglob(f"{layer}/*.java")):
            text = f.read_text(encoding="utf-8")
            if "JdbcClient" in text or "jdbc.sql(" in text or "import com.reloop." in text and ".repository." in text and layer == "controller":
                bad.append(f.relative_to(ROOT).as_posix())
    assert not bad, f"SQL ou dépôt dans la mauvaise couche : {bad}"


@pytest.mark.parametrize("module", JAVA_MODULES)
def test_java_controllers_never_see_a_jpa_entity(module):
    base = ROOT / "Backend" / "services" / module / "src" / "main" / "java"
    bad = [f.relative_to(ROOT).as_posix() for f in sorted(base.rglob("controller/*.java")) if re.search(r"^import com\.reloop\.[\w.]*\.entity\.", f.read_text(encoding="utf-8"), re.M)]
    assert not bad, f"un contrôleur importe une entité JPA (il ne doit voir que des DTO) : {bad}"


@pytest.mark.parametrize("module", ["reloop-common"] + JAVA_MODULES)
def test_java_entities_live_in_the_entity_package_and_jdbc_is_gone(module):
    base = ROOT / "Backend" / "services" / module / "src" / "main" / "java"
    misplaced, jdbc = [], []
    for f in sorted(base.rglob("*.java")):
        text = f.read_text(encoding="utf-8")
        if re.search(r"^@Entity\b", text, re.M) and f.parent.name != "entity":
            misplaced.append(f.relative_to(ROOT).as_posix())
        if "JdbcClient" in text or "JdbcTemplate" in text:
            jdbc.append(f.relative_to(ROOT).as_posix())
    assert not misplaced, f"@Entity hors du paquet entity : {misplaced}"
    assert not jdbc, f"accès JDBC direct : l'accès aux données passe par les dépôts Spring Data JPA (ADR-040) : {jdbc}"


@pytest.mark.parametrize("module", JAVA_MODULES)
def test_hibernate_never_changes_the_schema(module):
    yml = (ROOT / "Backend" / "services" / module / "src" / "main" / "resources" / "application.yml").read_text(encoding="utf-8")
    assert re.search(r"ddl-auto:\s*none\b", yml), "spring.jpa.hibernate.ddl-auto doit rester « none » : le schéma appartient aux migrations Flyway"
    assert re.search(r"open-in-view:\s*false\b", yml), "spring.jpa.open-in-view doit rester « false » : une session par transaction, jamais par requête"


@pytest.mark.parametrize("module", ["reloop-common"] + JAVA_MODULES)
def test_java_package_follows_the_path_and_the_old_package_is_gone(module):
    base = ROOT / "Backend" / "services" / module / "src"
    wrong = []
    for f in sorted(base.rglob("*.java")):
        rel = f.relative_to(base / ("test" if "test" in f.relative_to(base).parts[:1] else "main") / "java").parent.as_posix().replace("/", ".")
        m = re.search(r"^package ([\w.]+);", f.read_text(encoding="utf-8"), re.M)
        if not m or m.group(1) != rel or not rel.startswith("com.reloop"):
            wrong.append(f"{f.relative_to(ROOT).as_posix()} : paquet {m.group(1) if m else '?'} ≠ chemin {rel}")
    assert not wrong, "\n".join(wrong)
    assert "fr.efrei" not in (ROOT / "Backend" / "services" / module / "pom.xml").read_text(encoding="utf-8")


def test_each_java_module_has_its_application_class_at_the_package_root():
    for module, app in (("orders-service", "orders/OrdersApplication"), ("stock-service", "stock/StockApplication"),
                        ("payment-service", "payment/PaymentApplication")):
        assert (ROOT / "Backend" / "services" / module / "src" / "main" / "java" / "com" / "reloop" / f"{app}.java").exists(), app
