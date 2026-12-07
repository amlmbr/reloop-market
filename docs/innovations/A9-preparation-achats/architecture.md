# A9 — Brouillons d'achat approuvables : machine à états et garde-fous

Le « agent d'achats » est volontairement **un brouillon que l'assistant peut préparer et que des humains valident** : le modèle n'approuve ni n'exécute jamais. Fournisseurs **simulés** (`supplier = 'SIMULATED'`, contrainte SQL) : aucun message sortant, aucun paiement.

```
 (outil du modèle ou bouton « Préparer »)         (administrateur ≠ créateur)        (administrateur)
 plan d'achats A5 ──► DRAFT ──submit──► PENDING_APPROVAL ──approve(version, empreinte)──► APPROVED ──execute(clé)──► EXECUTING ──► COMPLETED
                        │ edit (retirer des lignes : version+1, nouvelle empreinte)         │                                          (FAILED : prévu au schéma, jamais produit)
                        └──────────────── reject ──► REJECTED (terminal) ◄──────────────────┘          EXPIRED : après `expires_at` (24 h), évalué à la lecture
```

| Garde-fou | Mécanisme | Preuve |
|---|---|---|
| Rien n'est écrit sans approbation humaine | le modèle ne dispose que de `prepare_purchase_proposal` (création `DRAFT`) ; `approve`/`reject`/`execute` sont des endpoints à rôle | intégration + unitaire (appel halluciné refusé) |
| L'outil d'écriture n'est exposé que si la demande parle d'achat | `agent.exposed_tools` (garde d'intention) | `test_the_purchase_draft_tool_is_only_exposed…` ; démonstration réelle : aucun brouillon créé sur une question de procédure |
| Approbation liée au contenu | `content_hash` (SHA-256 du contenu canonique : montant, lignes triées, prix) + `version` ; `approve` exige les deux, contrainte `approved_hash`/`approved_version` | intégration : empreinte périmée → 409 ; retrait d'une ligne → nouvelle empreinte |
| Séparation des rôles | le créateur ne peut pas approuver (403) ; seuls les administrateurs approuvent et exécutent | intégration : commercial créateur → 403 ; e2e navigateur |
| Idempotence | création : clé `Idempotency-Key` (rejeu = même brouillon) ; exécution : `execution_key` unique (rejeu = `Idempotent-Replay: true`, une seule exécution journalisée) | intégration |
| Journal | table `proposal_events` (création, soumission, approbation, exécution…) | intégration (`events`) |
| Expiration | `expires_at` = 24 h ; passage `EXPIRED` à la lecture ; approbation/exécution refusées ensuite (`PROPOSAL_EXPIRED`) | **implémenté, non testé** |

## Entrée : le plan d'achats

Le brouillon fige `GET /v1/repairs/recommendations/purchases` (A5) au moment de la création : lignes (référence, quantité, coût estimé, dossiers couverts), total et budget. Le coût est **estimé** depuis le prix catalogue (aucune offre fournisseur). Le multi-pièces (`multipart.py`) n'est pas branché : un brouillon couvre des dossiers à une pièce.

## Limites

Pas d'envoi réel ni de réception de commande fournisseur ; pas de rapprochement avec un bon de commande ; l'état `FAILED` n'a pas de cause de production tant que l'exécution est simulée.
