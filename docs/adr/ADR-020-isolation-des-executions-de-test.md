# ADR-020 — Isolation des exécutions de test

Statut : accepté (2026-11-25). Complète `tests/README.md` (pyramide de tests).

## Contexte
Les niveaux integration, data et e2e s'exécutent sur la pile réelle (PostgreSQL, MongoDB, services, Keycloak). La purge des tests était **globale** : produits `^RL-TST-`, toutes les clés d'idempotence, tout l'outbox non synthétique, toutes les tables de réparations. Deux exécutions simultanées se supprimaient donc leurs données : le 2026-11-25, une passe d'intégration lancée en parallèle de la passe « assistant » a supprimé dans Mongo le produit d'essai d'une suite de réceptions, laissant son stock dans PostgreSQL ; un test de cohérence produits est alors tombé en échec (faux négatif provoqué par la méthode, sans défaut produit).

## Décision
1. **Verrou exclusif** (`.test-run/lock.json`, `tests/run_guard.py`) pris par le lanceur officiel (`scripts/run_tests.py`) pour les niveaux integration/data/e2e, par pytest dès qu'un test d'intégration est sélectionné et par Playwright. Une exécution concurrente est refusée (code 3, détenteur nommé). Verrou d'un processus mort : repris, exécution marquée « abandonnée ». Les niveaux s'exécutent séquentiellement dans le lanceur.
2. **Identité d'exécution** `R<6 hex>`, transmise par l'environnement avec un jeton d'héritage (un identifiant sans le bon jeton n'ouvre rien).
3. **Propriété des données** : produits `RL-TST-<identité>-…` ; la purge ne retire que (a) les produits de son identité et ceux des exécutions abandonnées (preuve : registre `.test-run/runs/`), (b) leurs dépendances (commandes, paiements, réservations, mouvements, exemplaires), (c) dans les tables sans lien produit, les lignes créées depuis le début de l'exécution à l'horloge de la base.
4. **Résidus anciens** (sans marque, ou d'une exécution terminée sans nettoyage) : jamais supprimés par une exécution ; `scripts/test_residue.py` les liste, `--purge-legacy --yes` les retire sous verrou.

## Conséquences
- Une exécution lancée seule produit les mêmes résultats qu'avant ; deux exécutions simultanées sont impossibles (refus explicite) au lieu de se corrompre.
- Un test ne peut plus créer de produit « RL-TST-… » sans marque sans qu'un test de contrat ne le détecte (`tests/contract/test_run_guard.py`).
- Limites : la plage d'identifiants 990000–990999 reste réservée aux tests ; une action manuelle sur la pile PENDANT une exécution peut être retirée si elle tombe dans les tables « fenêtre » (clients, réparations, idempotence) — éviter d'utiliser l'application pendant les tests ; le registre est local à la machine (pas de verrou distribué entre machines).
- Alternatives écartées : schéma de base dédié par exécution (réécriture des services et de leurs droits, hors périmètre) ; purge globale « si personne d'autre ne tourne » (n'identifie pas les données).
