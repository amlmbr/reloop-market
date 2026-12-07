# Audit de la fiche projet « ReLoop Market » face au code réellement livré

Date : 2026-11-06. Sources : la fiche projet de l'équipe (fonctions de base B1–B9, exigences transverses, ajouts A1–A10, scénario de démonstration), le Word `Projet_final_Market (2).docx`
et le PowerPoint `Market (1).pptx`. Légende : **Vérifié** = une commande l'exerce, preuve dans `docs/evidence/` ou dans la suite de tests · **Partiel** · **Non fait**.
Chaque ligne « Vérifié » renvoie à des tests qui existent ; rien n'est déclaré fait sur la seule foi d'un fichier.

## 1. Fonctions de base demandées (B1 à B9)

| Réf. | Exigence de la fiche | État | Où / preuve | Écart ou remarque |
|---|---|---|---|---|
| B1 | Vue d'ensemble : commandes du jour, CA payé, panier moyen, taux de rupture (défini), commandes par heure, bientôt en rupture, alertes | **Vérifié** | `Frontend/apps/admin/src/dashboard.tsx` ; e2e « les indicateurs viennent de l'API et se recoupent » ; `tests/integration/data` | **Événements de NAVIGATION (clics, recherches) : non produits** (seuls les événements métier alimentent Kafka). Alertes du pipeline : rupture proche (`LOW_STOCK`), pic de commandes, échec de paiement ; fraude et panier abandonné non faits (non exigés : un cas suffit) |
| B2 | Commandes : création, détail, statuts, transaction locale, Saga entre services | **Vérifié** | `orders-service` ; `tests/integration/services` | — |
| B3 | Paiement simulé, compensation (stock rendu), échec visible, idempotence ; seuil de refus adaptable et documenté | **Vérifié** | `payment-service` ; tests Saga | Seuil par défaut **20 000 €** (variable `RELOOP_PAYMENTS_DECLINE_ABOVE_CENTS`) contre 200 € dans l'exemple : documenté dans `docs/architecture/saga-and-resilience.md` |
| B4 | Catalogue : formulaire, CRUD GraphQL, `product_id` unique, statut actif/inactif, archivage d'un produit commandé, index | **Vérifié** | `catalog-service`, `Frontend/apps/admin/app/catalog.tsx` ; e2e catalogue | — |
| B5 | Stocks et réservations : entrée, consultation, réservation, confirmation, libération, ajustements ; pas de double réservation ; stock affiché via l'API Stock | **Vérifié** | `stock-service` ; tests de concurrence sur PostgreSQL réel | — |
| B6 | Entrepôts : remplissage, statut, alerte > 90 % | **Partiel** | écran Logistique : taux = stock ÷ capacité lu dans l'API entrepôts ; badge « saturation proche » au-dessus de 90 % ; e2e « le taux affiché est celui de l'API » | **L'alerte n'est pas calculée par le pipeline Kafka/Spark** : la capacité d'entrepôt n'est pas dans les événements (ADR-007) ; le sujet (onglet 4) attend un calcul par le pipeline (volets 2 et 4). Unité = emplacements standardisés |
| B7 | Lac de données : 4 zones, batch + streaming, Delta, qualité, quarantaine, catalogue, traçabilité, retour arrière | **Vérifié** | `Backend/data-platform/`, `docs/architecture/data-catalog.md`, tests time-travel | **Pseudonymisation de l'email « dès staging » : sans objet** car le contrat d'événement interdit l'email (minimisation à la source) ; l'identifiant client interne n'est pas pseudonymisé |
| B8 | Supervision : disponibilité, temps de réponse, erreurs, débit, lag Kafka, traces, alerte « dégradé » | **Vérifié** | Prometheus, Grafana, OTel/Tempo ; `tests/integration/data` | Au moins 2 indicateurs Grafana par rôle : **non contrôlé rôle par rôle** |
| B9 | Authentification, 5 rôles, 401 / 403 / 200, GraphQL contrôlé, refus journalisés | **Vérifié** | Keycloak OIDC + JWT ; `tests/integration/auth` (76 tests) | Pas de service Auth maison ni de `POST /v1/auth/login` / `/v1/admin/users` : **décision d'équipe, Keycloak** (ADR-keycloak-identity). Rôles en plus : `sales`, `customer` |

## 2. Exigences transverses

| Domaine | État | Remarque |
|---|---|---|
| ≥ 3 microservices (Commandes, Stock, Paiement, Catalogue) | **Vérifié** | + insights, repairs, gateway |
| Un schéma et un rôle PostgreSQL par service ; aucun accès croisé | **Vérifié** | 0 clé étrangère entre schémas (contrôlé en SQL) |
| Index, `EXPLAIN` avant/après, partitionnement, sauvegarde + restauration testées | **Vérifié** | `docs/evidence/explain-*`, `backup-restore-*` ; `stock_movements` partitionnée par mois |
| Contrats REST + GraphQL avant le code, versionnés | **Vérifié** | `Backend/contracts/` ; 44 opérations `/v1` |
| Gateway (identité, limitation d'appels) | **Vérifié** | `Backend/services/api-gateway` |
| Timeout, retry, circuit breaker, bulkhead ; idempotence | **Vérifié** | tests de panne (stock arrêté : circuit ouvert) |
| Streaming : fenêtres, état, watermark, checkpoint, reprise sans perte ni doublon | **Vérifié** | arrêt brutal de Spark testé ; **niveau obtenu : au moins une fois + écritures idempotentes = effet exactement une fois** (ADR-007) |
| Déploiement conteneurisé, **une commande** documentée | **Fait, partiellement vérifié** | `python scripts/up.py` créé ; testé sur la pile déjà construite, **jamais depuis zéro** (une reconstruction forcée a échoué sur la construction MinIO derrière un proxy TLS d'entreprise) |
| Tests unitaires, API, parcours complet **en intégration continue** | **Partiel** | `.github/workflows/ci.yml` écrit et validé (YAML) ; **jamais exécuté sur GitHub** (pas de dépôt distant) |
| Aucun secret dans le dépôt | **Vérifié** | `scripts/secret_scan.py` : 23 valeurs secrètes du `.env` recherchées, aucune trouvée |
| ADR par volet | **Vérifié** | 10 ADR |
| Dossier technique 15–25 p., soutenance 20–30 min | **Fait en documents** (cette livraison) | voir `docs/dossier/` ; la soutenance elle-même n'a évidemment pas eu lieu |

## 3. Ajouts métier et IA (A1 à A10)

| Réf. | Fonction | État | Détail |
|---|---|---|---|
| A1 | Demandes de réparation | **Partiel** | Fait : modèle, n° de série, catégorie, symptôme, budget, statuts, historique. **Manque** : quantité, date souhaitée, états de pièce acceptés, documents, niveau d'urgence ; état « pièce commandée » (nos états : soumise, propositions, aucune pièce, acceptée, terminée, annulée) |
| A2 | Traçabilité de chaque exemplaire | **Vérifié** | identifiant, provenance, n° de série, état, réception, contrôle (grade), emplacement, historique immuable ; une pièce non contrôlée n'est jamais disponible |
| A3 | Rapprochement automatique besoin / stock | **Vérifié (nouveau)** | explication des critères et des écartés ; **correspondance automatique** : une pièce certifiée rapproche d'elle-même les demandes en attente (surveillance toutes les 30 s, test d'intégration), visible sur la vue d'ensemble ; **aucune réservation sans accord** |
| A4 | Recommandation expliquée | **Partiel** | score transparent : compatibilité (condition d'éligibilité), catégorie, grade ; **coût total et délai absents** du barème |
| A5 | Aide à la priorisation des achats | **Vérifié (nouveau)** | plan d'achats sous budget (sac à dos **exact**), dossiers pondérés par l'ancienneté, hypothèses et incertitudes affichées, compatibilité non validée signalée ; 18 tests unitaires + 7 d'intégration + e2e. **Limite** : coût estimé à partir du prix catalogue (pas d'offres fournisseurs) |
| A6 | Assistant interne (RAG + API + droits) | **Non fait** | écran « Indisponible » |
| A7 | Extraction de fiches techniques | **Non fait** | — |
| A8 | Prévision de la demande | **Vérifié (nouveau)** | par catégorie, lissage exponentiel **comparé** à la moyenne récente par validation glissante ; dit quand l'historique est insuffisant et quand le modèle ne fait pas mieux ; demandes non satisfaites affichées à côté des ventes. **Limite** : ~7 semaines d'historique, pas de saisonnalité ; ce n'est pas un modèle appris sur de grands volumes |
| A9 | Agent de préparation des achats | **Non fait** | aucun envoi externe n'existe |
| A10 | Fine-tuning ciblé | **Non fait** | à n'envisager que si un gain est démontré |

Honnêteté sur « IA » : les recommandations livrées (A3 à A5, A8) sont des **règles transparentes, de l'optimisation exacte et de la statistique de séries temporelles**, pas des modèles de langage ni de l'apprentissage profond.
Un assistant à base de modèle de langage (A6, A9) exigerait un fournisseur de modèle et des clés ; rien de tel n'est branché.

## 4. Scénario de démonstration (fiche, §7)

| Étape | État |
|---|---|
| 1. Demande de réparation pour une pompe indisponible | **Vérifié** (`scripts/demo_requests.py`, écran client) |
| 2. Le gestionnaire crée la référence par le formulaire | **Vérifié** |
| 3. La logistique réceptionne, contrôle, rend disponible | **Vérifié** |
| 4. Événement de disponibilité publié dans Kafka | **Vérifié** (`unit.quality_checked` ; chaîne outbox → Kafka) |
| 5. Détection de la correspondance et alerte | **Vérifié (nouveau)** : passage automatique à « propositions disponibles » + carte sur la vue d'ensemble. Ce n'est pas une alerte Spark : c'est la surveillance du service |
| 6. Justification et réservation par l'utilisateur | **Vérifié** |
| 7. Commande, paiement refusé, réservation libérée | **Vérifié** |
| 8. Nouvelle tentative autorisée, commande payée | **Vérifié** |
| 9. Indicateurs et lac actualisés | **Vérifié** |
| 10. Arrêt volontaire du streaming, reprise cohérente | **Vérifié** (tests de chaos) ; la démonstration en direct reste à répéter |

## 5. Ce qui reste à faire, par ordre de valeur

1. Compléter A1 (quantité, urgence, date souhaitée, états acceptés, état « pièce commandée ») et enrichir le barème de A4 (coût total, délai).
2. Événements de navigation (clics, recherches) pour B1, avec un point d'entrée dédié.
3. Faire tourner la CI sur un vrai dépôt ; démarrage depuis zéro avec `scripts/up.py` sur une machine propre.
4. Contrôler 2 indicateurs Grafana par rôle. *(Mise à jour 2026-11-24 : l'identifiant client est pseudonymisé en staging, ADR-015 ; voir la matrice de conformité.)*
5. A6 / A9 (assistant, agent) : seulement avec un fournisseur de modèle et un cadre de droits ; A7, A10 : à évaluer après.

> **Mise à jour 2026-11-24** : la ligne B7 ci-dessus date du 2026-11-20 (« pseudonymisation sans objet »). Depuis, la consigne du sujet est implémentée à la lettre : `customer_id` devient `customer_code` en staging et curated, toute adresse est remplacée par un code, clé hors dépôt (ADR-015). Limites : raw conservée brute, pas de chiffrement au repos, pseudonymisation ≠ anonymisation.
