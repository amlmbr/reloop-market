"""Migrations du schéma `analytics` (dont V9, ADR-039, et V10, trace complète de chaque moteur, ADR-034) sur une base NEUVE et sur une base EXISTANTE, dans un PostgreSQL jetable : la pile réelle n'est pas touchée.

  base neuve      : bootstrap (rôles, schémas) puis `alembic upgrade head` avec l'image DE MIGRATION construite par Compose, de zéro jusqu'à la dernière révision ;
  base existante  : arrêt à la révision 0008 (état de la pile avant V9), données déjà présentes (alerte active, incident), puis `upgrade head` : les données survivent, V9 s'applique,
                    le nouveau type est accepté, les anciens types le restent ; rejouer `upgrade head` ne change rien.
Aucun secret du `.env` : mots de passe aléatoires, conteneur et réseau supprimés en fin de test. L'image testée est `reloop-insights-migrate:dev` : celle que `compose up` utilise pour le job `migrate-analytics`."""
import secrets
import subprocess
import time
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
BOOTSTRAP = ROOT / "Backend" / "data" / "database" / "postgres" / "bootstrap"
MIGRATE_IMAGE = "reloop-insights-migrate:dev"
ROLE_PASSWORDS = ["ORDERS_OWNER", "ORDERS_SVC", "INVENTORY_OWNER", "INVENTORY_SVC", "PAYMENTS_OWNER", "PAYMENTS_SVC", "KEYCLOAK", "ANALYTICS_OWNER", "ANALYTICS_WRITER",
                  "INSIGHTS_SVC", "REPAIRS_OWNER", "REPAIRS_SVC", "ASSISTANT_OWNER", "ASSISTANT_SVC"]
HEAD_ANALYTICS = max(p.name[:4] for p in (ROOT / "Backend" / "services" / "insights-service" / "alembic" / "versions").glob("[0-9]*.py"))   # version de tête : jamais codée en dur


def docker(*args, check=True, timeout=300):
    r = subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if check and r.returncode != 0:
        raise AssertionError(f"docker {' '.join(args[:3])} : {r.returncode}\n{r.stdout[-600:]}\n{r.stderr[-900:]}")
    return r


class Scratch:
    """Un PostgreSQL jetable déjà amorcé (bootstrap) : rôles aux mots de passe aléatoires, schéma `analytics` vide."""

    def __init__(self):
        self.tag = uuid.uuid4().hex[:8]
        self.net, self.pg = f"reloop-fresh-net-{self.tag}", f"reloop-fresh-pg-{self.tag}"
        self.superpw = secrets.token_hex(12)
        self.pw = {name: secrets.token_hex(12) for name in ROLE_PASSWORDS}
        self.image = docker("inspect", "reloop-market-postgres-1", "--format", "{{.Config.Image}}").stdout.strip()
        docker("network", "create", self.net)
        docker("run", "-d", "--name", self.pg, "--network", self.net, "-e", f"POSTGRES_PASSWORD={self.superpw}", self.image)
        deadline = time.time() + 90
        while time.time() < deadline:
            if docker("exec", self.pg, "pg_isready", "-U", "postgres", check=False).returncode == 0 and docker("exec", self.pg, "psql", "-U", "postgres", "-c", "select 1", check=False).returncode == 0:
                break
            time.sleep(1)
        env = [x for name, value in self.pw.items() for x in ("-e", f"PG_{name}_PASSWORD={value}")]
        docker("run", "--rm", "--network", self.net, "-v", f"{BOOTSTRAP}:/bootstrap:ro", "-e", f"PGHOST={self.pg}", "-e", "PGUSER=postgres", "-e", f"PGPASSWORD={self.superpw}",
               "-e", "PGDATABASE=postgres", *env, self.image, "psql", "-v", "ON_ERROR_STOP=1", "-f", "/bootstrap/01-roles-and-schemas.sql")

    def alembic(self, *args):
        return docker("run", "--rm", "--network", self.net, "-e", f"MIGRATION_HOST={self.pg}", "-e", "MIGRATION_PORT=5432", "-e", f"MIGRATION_PASSWORD={self.pw['ANALYTICS_OWNER']}",
                      MIGRATE_IMAGE, "alembic", *args)

    def sql(self, statement):
        return docker("exec", self.pg, "psql", "-U", "postgres", "-d", "reloop", "-At", "-v", "ON_ERROR_STOP=1", "-c", statement).stdout.strip()

    def close(self):
        docker("rm", "-f", self.pg, check=False)
        docker("network", "rm", self.net, check=False)


@pytest.fixture()
def scratch():
    s = Scratch()
    try:
        yield s
    finally:
        s.close()


def test_the_migration_image_used_by_compose_is_the_one_built_from_the_current_sources():
    """L'image de migration contient la dernière révision écrite dans le dépôt (sinon `compose start` d'un conteneur ancien échouerait : « révision introuvable »)."""
    head = max(p.name[:4] for p in (ROOT / "Backend" / "services" / "insights-service" / "alembic" / "versions").glob("0*.py"))
    listing = docker("run", "--rm", "--entrypoint", "ls", MIGRATE_IMAGE, "alembic/versions").stdout
    assert any(line.startswith(head) for line in listing.split()), f"la révision {head} manque dans l'image {MIGRATE_IMAGE} : reconstruire (python scripts/up.py --rebuild)"
    container = docker("inspect", "reloop-market-migrate-analytics-1", "--format", "{{.Image}}", check=False).stdout.strip()
    current = docker("image", "inspect", MIGRATE_IMAGE, "--format", "{{.Id}}").stdout.strip()
    assert not container or container == current, "le conteneur du job de migration a été créé avec une AUTRE image que l'image actuelle (conteneur périmé)"


def test_a_fresh_database_migrates_from_zero_to_the_last_revision(scratch):
    scratch.alembic("upgrade", "head")
    assert scratch.sql("SELECT version_num FROM analytics.alembic_version").startswith(HEAD_ANALYTICS)
    assert scratch.sql("SELECT string_agg(alert_type, ',' ORDER BY alert_type) FROM analytics.alert_rule_engines") == "CART_ABANDONED,LOW_STOCK,ORDER_SPIKE,PAYMENT_FAILURE,WAREHOUSE_SATURATION"
    assert scratch.sql("SELECT responsible_team || ':' || array_to_string(eligible_engines, ',') FROM analytics.alert_rule_ownership WHERE alert_type = 'CART_ABANDONED'") == "sales:SPARK"
    assert "CART_ABANDONED" in scratch.sql("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'alerts_alert_type_check'")
    scratch.alembic("upgrade", "head")                                                   # rejouer : sans effet
    assert scratch.sql("SELECT count(*) FROM analytics.alert_rule_engines") == "5"


def test_an_existing_database_at_the_previous_revision_keeps_its_data_and_gains_the_new_type(scratch):
    scratch.alembic("upgrade", "0008")
    assert scratch.sql("SELECT version_num FROM analytics.alembic_version").startswith("0008")
    scratch.sql("SET search_path = analytics; SELECT write_alert('SPARK', 'LOW_STOCK:1:1', 'LOW_STOCK', 'WARNING', '1/1', 'stock bas existant', now(), TRUE)")
    before = scratch.sql("SELECT count(*) FROM analytics.alerts") + "/" + scratch.sql("SELECT count(*) FROM analytics.alert_incidents")
    assert before == "1/1"
    with pytest.raises(AssertionError):                                                   # avant V9, le nouveau type est refusé par la base
        scratch.sql("SET search_path = analytics; SELECT write_alert('SPARK', 'CART_ABANDONED:x:1', 'CART_ABANDONED', 'WARNING', 'x', 'm', now(), TRUE)")
    scratch.alembic("upgrade", "head")
    assert scratch.sql("SELECT version_num FROM analytics.alembic_version").startswith(HEAD_ANALYTICS)
    assert scratch.sql("SELECT count(*) FROM analytics.alerts") + "/" + scratch.sql("SELECT count(*) FROM analytics.alert_incidents") == before, "les données existantes survivent"
    scratch.sql("SET search_path = analytics; SELECT write_alert('SPARK', 'CART_ABANDONED:cus.t.0123:1', 'CART_ABANDONED', 'WARNING', 'cus.t.0123', 'panier', now(), TRUE)")
    assert scratch.sql("SELECT count(*) FROM analytics.alerts WHERE alert_type = 'CART_ABANDONED' AND active") == "1"
    assert scratch.sql("SELECT count(*) FROM analytics.alert_incidents WHERE alert_type = 'CART_ABANDONED'") == "1"      # l'incident s'ouvre comme pour les autres types
    scratch.alembic("upgrade", "head")
    assert scratch.sql("SELECT count(*) FROM analytics.alert_rule_engines") == "5"


def _write(scratch, engine, key, active=True):
    return scratch.sql(f"SET search_path = analytics; SELECT write_alert('{engine}', '{key}', 'LOW_STOCK', 'WARNING', '1/1', 'stock bas', now(), {'TRUE' if active else 'FALSE'})").splitlines()[-1]


def _round_trip(scratch):
    """Retour d'urgence vers Spark (toujours permis) puis retour vers Flink (soumis à l'accord des deux moteurs)."""
    scratch.sql("SET search_path = analytics; SELECT set_alert_rule_engine('LOW_STOCK', 'SPARK', 'test', 'retour arrière')")
    scratch.sql("SET search_path = analytics; SELECT set_alert_rule_engine('LOW_STOCK', 'FLINK', 'test', 'nouvel essai')")


def test_before_v10_a_stale_copy_of_the_former_owner_blocks_the_return_after_an_emergency_fallback(scratch):
    """Défaut mesuré sur la pile (22 clés sur 5 753, puis 243 sur 5 717) : les clés écrites pendant la propriété de Flink n'existent pas dans sa copie shadow."""
    scratch.alembic("upgrade", "0009")
    scratch.sql("UPDATE analytics.alert_rule_engines SET owner_engine = 'FLINK' WHERE alert_type = 'LOW_STOCK'")            # état de la pile : Flink propriétaire
    assert _write(scratch, "FLINK", "LOW_STOCK:1:1") == "OWNER"
    assert _write(scratch, "SPARK", "LOW_STOCK:1:1") == "SHADOW"                                                           # les deux moteurs voient la même alerte
    with pytest.raises(AssertionError, match="accord insuffisant"):
        _round_trip(scratch)


def test_after_v10_every_engine_keeps_its_own_trace_and_the_round_trip_is_allowed_when_the_engines_agree(scratch):
    scratch.alembic("upgrade", "0009")
    scratch.sql("UPDATE analytics.alert_rule_engines SET owner_engine = 'FLINK' WHERE alert_type = 'LOW_STOCK'")
    _write(scratch, "FLINK", "LOW_STOCK:1:1")                                                                              # écrit AVANT V10 : copie shadow de Flink absente
    _write(scratch, "SPARK", "LOW_STOCK:1:1")
    scratch.alembic("upgrade", "head")
    assert scratch.sql("SELECT active FROM analytics.alerts_shadow WHERE engine = 'FLINK' AND alert_key = 'LOW_STOCK:1:1'") == "t", "le rattrapage reprend l'état de `alerts` pour le propriétaire"

    assert _write(scratch, "FLINK", "LOW_STOCK:2:1") == "OWNER"                                                            # propriétaire : alerts ET trace
    assert _write(scratch, "SPARK", "LOW_STOCK:2:1") == "SHADOW"
    assert scratch.sql("SELECT string_agg(engine, ',' ORDER BY engine) FROM analytics.alerts_shadow WHERE alert_key = 'LOW_STOCK:2:1'") == "FLINK,SPARK"
    assert scratch.sql("SELECT count(*) FROM analytics.alerts WHERE alert_key = 'LOW_STOCK:2:1'") == "1", "une seule alerte officielle"
    assert scratch.sql("SELECT count(*) FROM analytics.alert_incidents WHERE alert_key = 'LOW_STOCK:2:1'") == "1", "un seul incident, ouvert par le propriétaire"

    _round_trip(scratch)                                                                                                   # n'est plus refusé : les deux moteurs s'accordent
    assert scratch.sql("SELECT owner_engine FROM analytics.alert_rule_engines WHERE alert_type = 'LOW_STOCK'") == "FLINK"


def test_after_v10_a_real_disagreement_still_blocks_the_switch_to_flink(scratch):
    scratch.alembic("upgrade", "head")                                                                                    # Spark propriétaire (état d'origine)
    assert _write(scratch, "SPARK", "LOW_STOCK:3:1") == "OWNER"
    assert _write(scratch, "FLINK", "LOW_STOCK:3:1") == "SHADOW"                                                          # accord
    assert _write(scratch, "SPARK", "LOW_STOCK:4:1") == "OWNER"                                                           # Flink n'a pas vu cette alerte : désaccord réel
    assert scratch.sql("SELECT agreement FROM analytics.alert_engine_comparison WHERE alert_key = 'LOW_STOCK:4:1'") == "ONLY_OWNER"
    with pytest.raises(AssertionError, match="accord insuffisant"):
        scratch.sql("SET search_path = analytics; SELECT set_alert_rule_engine('LOW_STOCK', 'FLINK', 'test', 'bascule')")


def test_after_v10_resolving_an_alert_closes_the_trace_of_the_engine_that_resolved_it(scratch):
    scratch.alembic("upgrade", "head")
    _write(scratch, "SPARK", "LOW_STOCK:5:1")
    _write(scratch, "SPARK", "LOW_STOCK:5:1", active=False)
    assert scratch.sql("SELECT active FROM analytics.alerts_shadow WHERE engine = 'SPARK' AND alert_key = 'LOW_STOCK:5:1'") == "f"
    assert scratch.sql("SELECT active FROM analytics.alerts WHERE alert_key = 'LOW_STOCK:5:1'") == "f"
    _write(scratch, "FLINK", "LOW_STOCK:6:1", active=False)                                                                # résoudre une clé jamais vue : aucune création
    assert scratch.sql("SELECT count(*) FROM analytics.alerts_shadow WHERE alert_key = 'LOW_STOCK:6:1'") == "0"
