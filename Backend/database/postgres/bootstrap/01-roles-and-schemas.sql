-- ReLoop Market - bootstrap PostgreSQL (idempotent).
-- Exécuté en superutilisateur UNIQUEMENT par le job `db-bootstrap` : crée bases, rôles, schémas, privilèges.
-- Les tables sont créées par Flyway (migrations dans Backend/services/*/src/main/resources/db/migration),
-- jamais ici : une seule définition par table.
-- Les mots de passe viennent de variables d'environnement (\getenv), jamais du dépôt.

\set ON_ERROR_STOP on

\getenv orders_owner_pw    PG_ORDERS_OWNER_PASSWORD
\getenv orders_svc_pw      PG_ORDERS_SVC_PASSWORD
\getenv inventory_owner_pw PG_INVENTORY_OWNER_PASSWORD
\getenv inventory_svc_pw   PG_INVENTORY_SVC_PASSWORD
\getenv payments_owner_pw  PG_PAYMENTS_OWNER_PASSWORD
\getenv payments_svc_pw    PG_PAYMENTS_SVC_PASSWORD
\getenv keycloak_pw        PG_KEYCLOAK_PASSWORD
\getenv analytics_owner_pw  PG_ANALYTICS_OWNER_PASSWORD
\getenv analytics_writer_pw PG_ANALYTICS_WRITER_PASSWORD
\getenv insights_svc_pw     PG_INSIGHTS_SVC_PASSWORD
\getenv repairs_owner_pw    PG_REPAIRS_OWNER_PASSWORD
\getenv repairs_svc_pw      PG_REPAIRS_SVC_PASSWORD
\getenv assistant_owner_pw  PG_ASSISTANT_OWNER_PASSWORD
\getenv assistant_svc_pw    PG_ASSISTANT_SVC_PASSWORD

-- Refuse de continuer si un mot de passe manque (évite des rôles sans secret).
SELECT (:'orders_owner_pw' <> '' AND :'orders_svc_pw' <> '' AND :'inventory_owner_pw' <> ''
        AND :'inventory_svc_pw' <> '' AND :'payments_owner_pw' <> '' AND :'payments_svc_pw' <> ''
        AND :'keycloak_pw' <> '' AND :'analytics_owner_pw' <> '' AND :'analytics_writer_pw' <> ''
        AND :'insights_svc_pw' <> '' AND :'repairs_owner_pw' <> '' AND :'repairs_svc_pw' <> ''
        AND :'assistant_owner_pw' <> '' AND :'assistant_svc_pw' <> '') AS all_secrets_present \gset
\if :all_secrets_present
\else
  \echo 'ERREUR : une variable PG_*_PASSWORD est vide. Lancez scripts/setup.py.'
  \quit 3
\endif

-- ---------------------------------------------------------------------------
-- Rôles : propriétaire (migrations) + exécution (DML limité) par service.
-- NOINHERIT/NOSUPERUSER/NOCREATEDB/NOCREATEROLE partout.
-- ---------------------------------------------------------------------------
SELECT format('CREATE ROLE %I LOGIN', r) FROM unnest(ARRAY[
  'orders_owner','orders_svc','inventory_owner','inventory_svc','payments_owner','payments_svc','keycloak',
  'analytics_owner','analytics_writer','insights_svc','repairs_owner','repairs_svc','assistant_owner','assistant_svc'
]) AS r WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) \gexec

ALTER ROLE orders_owner    WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD :'orders_owner_pw';
ALTER ROLE orders_svc      WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD :'orders_svc_pw';
ALTER ROLE inventory_owner WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD :'inventory_owner_pw';
ALTER ROLE inventory_svc   WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD :'inventory_svc_pw';
ALTER ROLE payments_owner  WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD :'payments_owner_pw';
ALTER ROLE payments_svc    WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD :'payments_svc_pw';
ALTER ROLE keycloak        WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD :'keycloak_pw';
-- analytics : propriétaire (migrations), écrivain (pipeline Spark : upserts), lecteur (insights-service : SELECT seulement)
ALTER ROLE analytics_owner  WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD :'analytics_owner_pw';
ALTER ROLE analytics_writer WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD :'analytics_writer_pw';
ALTER ROLE insights_svc     WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD :'insights_svc_pw';
ALTER ROLE repairs_owner    WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD :'repairs_owner_pw';
ALTER ROLE repairs_svc      WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD :'repairs_svc_pw';
ALTER ROLE assistant_owner  WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD :'assistant_owner_pw';
ALTER ROLE assistant_svc    WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD :'assistant_svc_pw';

-- ---------------------------------------------------------------------------
-- Bases : reloop (services métier) et keycloak (Keycloak, tables gérées par Keycloak).
-- ---------------------------------------------------------------------------
SELECT 'CREATE DATABASE reloop ENCODING ''UTF8''' WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'reloop') \gexec
SELECT 'CREATE DATABASE keycloak OWNER keycloak ENCODING ''UTF8''' WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'keycloak') \gexec

-- Stockage en UTC ; l'affichage Europe/Paris est une responsabilité de la couche présentation.
ALTER DATABASE reloop SET timezone TO 'UTC';
ALTER DATABASE keycloak OWNER TO keycloak;

REVOKE ALL ON DATABASE reloop   FROM PUBLIC;
REVOKE ALL ON DATABASE keycloak FROM PUBLIC;
GRANT CONNECT ON DATABASE reloop TO orders_owner, orders_svc, inventory_owner, inventory_svc, payments_owner, payments_svc,
  analytics_owner, analytics_writer, insights_svc, repairs_owner, repairs_svc, assistant_owner, assistant_svc;
GRANT CONNECT ON DATABASE keycloak TO keycloak;

-- ---------------------------------------------------------------------------
-- Base reloop : schémas et privilèges
-- ---------------------------------------------------------------------------
\connect reloop

-- Plus aucun droit implicite sur public : ni création, ni usage.
REVOKE ALL ON SCHEMA public FROM PUBLIC;

CREATE SCHEMA IF NOT EXISTS orders    AUTHORIZATION orders_owner;
CREATE SCHEMA IF NOT EXISTS inventory AUTHORIZATION inventory_owner;
CREATE SCHEMA IF NOT EXISTS payments  AUTHORIZATION payments_owner;
CREATE SCHEMA IF NOT EXISTS analytics AUTHORIZATION analytics_owner;
CREATE SCHEMA IF NOT EXISTS repairs   AUTHORIZATION repairs_owner;
CREATE SCHEMA IF NOT EXISTS assistant AUTHORIZATION assistant_owner;

REVOKE ALL ON SCHEMA orders, inventory, payments, analytics, repairs, assistant FROM PUBLIC;

-- Le rôle d'exécution peut utiliser SON schéma, jamais en créer des objets, jamais voir les autres.
GRANT USAGE ON SCHEMA orders    TO orders_svc;
GRANT USAGE ON SCHEMA inventory TO inventory_svc;
GRANT USAGE ON SCHEMA payments  TO payments_svc;
GRANT USAGE ON SCHEMA analytics TO analytics_writer, insights_svc;
GRANT USAGE ON SCHEMA repairs   TO repairs_svc;
GRANT USAGE ON SCHEMA assistant TO assistant_svc;

-- search_path explicite par rôle (et pas de fallback sur public).
ALTER ROLE orders_owner    IN DATABASE reloop SET search_path = orders;
ALTER ROLE orders_svc      IN DATABASE reloop SET search_path = orders;
ALTER ROLE inventory_owner IN DATABASE reloop SET search_path = inventory;
ALTER ROLE inventory_svc   IN DATABASE reloop SET search_path = inventory;
ALTER ROLE payments_owner  IN DATABASE reloop SET search_path = payments;
ALTER ROLE payments_svc    IN DATABASE reloop SET search_path = payments;
ALTER ROLE analytics_owner  IN DATABASE reloop SET search_path = analytics;
ALTER ROLE analytics_writer IN DATABASE reloop SET search_path = analytics;
ALTER ROLE insights_svc     IN DATABASE reloop SET search_path = analytics;
ALTER ROLE repairs_owner    IN DATABASE reloop SET search_path = repairs;
ALTER ROLE repairs_svc      IN DATABASE reloop SET search_path = repairs;
ALTER ROLE assistant_owner  IN DATABASE reloop SET search_path = assistant;
ALTER ROLE assistant_svc    IN DATABASE reloop SET search_path = assistant;

-- Privilèges par défaut sur les objets que Flyway (rôle *_owner) créera.
-- DML sans DELETE : les suppressions ciblées sont accordées table par table (02-post-migrate-grants.sql).
ALTER DEFAULT PRIVILEGES FOR ROLE orders_owner IN SCHEMA orders
  GRANT SELECT, INSERT, UPDATE ON TABLES TO orders_svc;
ALTER DEFAULT PRIVILEGES FOR ROLE orders_owner IN SCHEMA orders
  GRANT USAGE, SELECT ON SEQUENCES TO orders_svc;
ALTER DEFAULT PRIVILEGES FOR ROLE inventory_owner IN SCHEMA inventory
  GRANT SELECT, INSERT, UPDATE ON TABLES TO inventory_svc;
ALTER DEFAULT PRIVILEGES FOR ROLE inventory_owner IN SCHEMA inventory
  GRANT USAGE, SELECT ON SEQUENCES TO inventory_svc;
ALTER DEFAULT PRIVILEGES FOR ROLE payments_owner IN SCHEMA payments
  GRANT SELECT, INSERT, UPDATE ON TABLES TO payments_svc;
ALTER DEFAULT PRIVILEGES FOR ROLE payments_owner IN SCHEMA payments
  GRANT USAGE, SELECT ON SEQUENCES TO payments_svc;

ALTER DEFAULT PRIVILEGES FOR ROLE repairs_owner IN SCHEMA repairs
  GRANT SELECT, INSERT, UPDATE ON TABLES TO repairs_svc;
ALTER DEFAULT PRIVILEGES FOR ROLE repairs_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

-- assistant : mémoire des conversations, registre des actions d'interface, brouillons d'achats (DELETE accordé table par table après migration).
ALTER DEFAULT PRIVILEGES FOR ROLE assistant_owner IN SCHEMA assistant
  GRANT SELECT, INSERT, UPDATE ON TABLES TO assistant_svc;
ALTER DEFAULT PRIVILEGES FOR ROLE assistant_owner IN SCHEMA assistant
  GRANT USAGE, SELECT ON SEQUENCES TO assistant_svc;
ALTER DEFAULT PRIVILEGES FOR ROLE assistant_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

-- analytics : l'écrivain (Spark) fait des upserts ; le service insights ne peut que lire.
ALTER DEFAULT PRIVILEGES FOR ROLE analytics_owner IN SCHEMA analytics
  GRANT SELECT, INSERT, UPDATE ON TABLES TO analytics_writer;
ALTER DEFAULT PRIVILEGES FOR ROLE analytics_owner IN SCHEMA analytics
  GRANT SELECT ON TABLES TO insights_svc;
ALTER DEFAULT PRIVILEGES FOR ROLE analytics_owner IN SCHEMA analytics
  GRANT USAGE, SELECT ON SEQUENCES TO analytics_writer;
ALTER DEFAULT PRIVILEGES FOR ROLE analytics_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

-- Les fonctions ne sont pas exécutables par PUBLIC par défaut.
ALTER DEFAULT PRIVILEGES FOR ROLE orders_owner    REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE inventory_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE payments_owner  REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
