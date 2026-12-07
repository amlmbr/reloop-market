# ADR-015 — Pseudonymisation des données personnelles dès la zone staging

Statut : accepté et implémenté le 2026-11-24. Remplace la « minimisation à la source seule » de l'audit du 2026-11-20 (qui laissait un écart avec le sujet).

## Exigence du support
`Projet_final_Market.docx`, volet 2 (Data Lake & Lakehouse) : « **Protégez les données personnelles : remplacez l'email du client par un code dès la zone staging.** » (paragraphe 127 de la version lue ; livrable associé : pipeline, schéma des 4 zones, catalogue, rapport de qualité). Aucun autre passage du Word ou des deux présentations ne traite de pseudonymisation ou d'anonymisation.

## Contexte
Le contrat d'événement interdit déjà l'e-mail (minimisation à la source) ; l'événement `order.created` porte l'identifiant interne `customer_id`. Constat avant correction : `customer_id` en clair en staging et curated (balayage du 2026-11-23). Deux lectures de la consigne ont été retenues ensemble : le client ne doit plus être identifié directement dans le lac à partir de staging, **et** si une adresse e-mail y arrivait (champ de charge utile, texte libre, événement rejeté), elle est remplacée par un code.

## Décision
1. **Mécanisme** : empreinte à clé **HMAC-SHA256**, déterministe, dans `Backend/data-platform/streaming/pseudonym.py`. Code = `cus.<id de clé>.<24 hex>` pour un client, `eml.<id de clé>.<24 hex>` pour une adresse (normalisée en minuscules).
   Pourquoi pas un simple SHA-256 : un identifiant numérique se retrouve par essai de toutes les valeurs. Pourquoi pas un jeton aléatoire stocké : il exigerait une table de correspondance partagée, un point de défaillance et une jointure en plus.
2. **Où** : à l'entrée de staging (`typed()` pour les événements valides ; valeur brute pseudonymisée pour la **quarantaine**). La colonne `customer_id` est remplacée par `customer_code STRING` ; la charge utile (`payload`) est nettoyée (clé `customer_id` retirée, clé évoquant un courriel retirée au profit de `customer_email_code`, texte ressemblant à une adresse remplacé par son code). Curated et consumption héritent de staging.
3. **Raw inchangée** : copie brute des messages Kafka, à accès restreint, conservée pour pouvoir reconstruire (`scripts/migrate_pseudonymisation.py` recalcule staging, curated et consumption depuis raw). Limite assumée : raw contient ce que Kafka a reçu (aucune adresse en exploitation normale ; 8 lignes fictives de démonstration).
4. **Liens analytiques conservés** : même client = même code dans toutes les zones et tous les temps (tant que la clé et son identifiant ne changent pas) : commandes par client, clients distincts par jour (`orders_by_day.customers` = `countDistinct(customer_code)`), rapprochements. Les mesures métier (montants, quantités) ne bougent pas.
5. **Gestion de la clé** : `PSEUDO_KEY` générée localement par `scripts/setup.py` dans `.env` (ignoré par Git, jamais dans le dépôt, jamais journalisée, absente de la définition de l'image), passée au conteneur `spark-streaming` par `compose.yaml` ; `PSEUDO_KEY_FILE` accepté (secret Docker). **Sans clé ou clé de moins de 24 caractères, le pipeline refuse de démarrer** (aucune écriture en clair « par défaut »). La clé est lue à l'exécution, pas au moment de bâtir le plan Spark.
6. **Rotation** : changer `PSEUDO_KEY_ID` (k1 → k2) et la clé, puis relancer `scripts/migrate_pseudonymisation.py --yes` : les nouveaux codes portent k2 ; les liens entre périodes ne sont conservés qu'après reconstruction complète (limite de la rotation). Sauvegarde de la clé : hors dépôt, dans le coffre de l'organisation (non fournie ici).
7. **Ré-identification contrôlée** : `scripts/pseudonym_reidentify.py --code …` recalcule les codes de `orders.customers` avec la clé et retrouve l'identifiant interne (jamais l'adresse). Sans la bonne clé : aucun résultat. L'organisation devrait journaliser chaque usage (non automatisé).

## Pseudonymisation n'est pas anonymisation
| | Pseudonymisation (ce qui est fait) | Anonymisation (ce qui n'est PAS fait) |
|---|---|---|
| Réversibilité | possible pour qui détient la clé et la table des clients | irréversible par tout moyen raisonnable |
| Statut RGPD | **reste une donnée personnelle** (considérant 26) | sort du champ du RGPD |
| Liens individuels | conservés (même code = même client) | rompus, ou agrégés avec seuils |
| Ici | zones staging, curated | non réalisée : les agrégats de consumption (commandes par minute, niveaux de stock) ne contiennent aucune colonne client, mais de petits effectifs par minute pourraient permettre un recoupement ; on ne prétend pas qu'ils sont anonymes |

## Conséquences et limites
- **Preuves** : 14 tests unitaires (`Backend/data-platform/streaming/tests/`), 7 tests d'intégration avec des clients **fictifs identifiables** (Alice, id 9 000 001, `alice.fictive@example.invalid` ; Bob, id 9 000 002) publiés dans Kafka et suivis dans raw, staging, curated, quarantaine ; 1 test de contrat ; balayage du lac (`docs/evidence/validation-20261123/22-lac-apres-pseudonymisation.txt`).
- **Non couvert** : chiffrement du lac au repos ; contrôle d'accès distinct sur raw (un seul compte de pipeline lit et écrit tout) ; politique de conservation ; clé non sauvegardée hors du poste ; Spark exécute la fonction de codage en Python (clé présente en mémoire du processus).
- **Zones et traitements en aval vérifiés** : `batch.py` (clients distincts) mis à jour ; insights-service ne lit que les tables PostgreSQL d'agrégats (aucun client) ; catalogue de données régénéré ; contrat d'événement : section `x-lake` ; le message Kafka lui-même ne change pas (les services émetteurs sont inchangés).
