# Runbook — réparations et traçabilité des exemplaires (incrément 5)

Décision et justification : [ADR-010](../adr/ADR-010-repairs-and-unit-traceability.md). Contrat : `Backend/contracts/openapi/reloop-api.v1.yaml` (tags `repairs` et `inventory`, chemins `/v1/repairs*` et `/v1/inventory/units*`).

## Démarrer
`repairs-service` fait partie du profil `core` :
```bash
python scripts/setup.py                       # complète .env (PG_REPAIRS_*, KEYCLOAK_REPAIRS_CLIENT_SECRET)
docker compose --profile core up -d --build
.venv/Scripts/python scripts/keycloak_reimport.py --yes     # UNE FOIS, si le realm existait déjà : ajoute le client `reloop-repairs-service`
```
Le ré-import supprime le realm local puis le recrée depuis `Backend/infrastructure/keycloak/realm/reloop-realm.json` : les utilisateurs de démonstration sont recréés, ceux inscrits à la main sont perdus (développement uniquement).
`repairs-service` : http://localhost:8006 (direct) ou `/v1/repairs*` via la gateway. Santé : `/v1/health/repairs`.

**Derrière un intermédiaire TLS d'entreprise** : le build Docker de `repairs-service` (`pip install`) peut échouer en `CERTIFICATE_VERIFY_FAILED`. Déposer le PEM des autorités racine sous `Backend/innovations/repairs-service/corporate-ca.pem`
(ignoré par Git) ; le Dockerfile l'utilise alors (`pip --cert`). Jamais `--trusted-host`.

## Parcours
| Acteur | Action | Effet |
|---|---|---|
| logistique / admin | réceptionner un exemplaire (`POST /v1/inventory/units`) | état `PENDING_QC`, **pas** compté au stock |
| logistique / admin | contrôle qualité réussi + grade A/B/C | `IN_STOCK`, stock +1 (mouvement `RECEIPT`) |
| logistique / admin | contrôle échoué | `REJECTED` (et stock −1 si l'exemplaire était déjà en stock) |
| client | créer une demande (modèle d'équipement issu du catalogue, panne, catégorie, budget) | correspondance automatique : propositions **expliquées**, **rien n'est réservé** |
| client (ou commercial/admin pour lui) | **accepter** une proposition | l'exemplaire est réservé (3 jours) ; la demande passe « ACCEPTED » |
| client / commercial / admin | refuser, relancer la recherche, annuler | l'exemplaire réservé est rendu au stock |
| logistique / admin | clôturer | l'exemplaire est installé sur l'équipement et sort du stock |

## Lire une explication
Score = 70 (compatibilité **validée**) ou 40 (documentée, **non validée**) + 10 (catégorie demandée respectée) + 20/10/0 (grade A/B/C de l'exemplaire proposé). La somme des points affichés est le score.
Les pièces compatibles mais écartées sont listées avec leur motif (catégorie différente, aucun exemplaire contrôlé disponible, prix au-dessus du budget). Une pièce d'une autre machine n'est jamais mentionnée.

## Données de démonstration
Aucune demande ni aucun exemplaire n'est semé : tout est créé par les parcours ci-dessus ou par les tests (`RL-TST-*`, purgés). Pour une démonstration, créer un produit avec compatibilité dans le back-office (Catalogue), réceptionner et certifier quelques exemplaires (Logistique → Exemplaires), puis déposer une demande côté client.

## Pannes (testées)
| Panne | Comportement |
|---|---|
| stock-service arrêté, demande créée | demande `SUBMITTED` avec message ; `POST /v1/repairs/{id}/match` la relance au retour |
| stock-service arrêté, acceptation | **503** + `Retry-After`, rien n'est modifié ; rejouer la même clé d'idempotence aboutit sans double réservation |
| exemplaire rendu au stock hors de repairs (libération, expiration) | la lecture réconcilie : demande `MATCHED`, proposition « indisponible », trace `RESERVATION_LOST` |
| deux clients acceptent la dernière pièce | un seul gagne (200), l'autre reçoit 409 `PROPOSAL_UNAVAILABLE` ; sa demande reste ouverte |

## Tests
```bash
(cd Backend/innovations/repairs-service && ../../.venv/Scripts/python -m pytest -q)             # 14 tests unitaires (barème, droits, validation)
.venv/Scripts/python -m pytest tests/integration/repairs -q                        # 23 tests : exemplaires (10) et réparations (13), services réels
.venv/Scripts/python -m pytest tests/integration/db -q                             # inclut droits, contraintes, immuabilité, déclencheur
.venv/Scripts/python -m pytest tests/integration/data/test_repair_events.py -q     # événements jusqu'à curated (profil data)
npm run test:customer -w @reloop/e2e ; npm run test:admin -w @reloop/e2e          # scénarios navigateur
```

## Limites connues
Une commande ne désigne pas d'exemplaire (ADR-010) ; pas de notification au client ; pas de pièce jointe ; l'acteur affiché est l'identifiant Keycloak abrégé (le jeton d'accès ne porte pas le nom de connexion).
