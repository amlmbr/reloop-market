# Intégration locale de la migration JPA : `f55c127`

Cette note clôt la validation. Elle décrit l'état **après** l'intégration locale et ne lance aucune reconstruction ni aucune suite. Elle complète `BILAN-INTEGRATION-LOCALE.md`, écrit **avant** l'intégration (sa procédure y est marquée « non exécutée » : c'est l'état d'alors).

## 1. État

| | |
|---|---|
| Branche principale | `structure-backend-frontend-android` : `91c33a4` → **`f55c127`** |
| Mode | avance rapide, enregistrée dans le journal de la branche le 2026-12-15 à 23:48:20 (heure locale) ; aucun commit de fusion |
| Branche de validation | `validation-jpa-20261215` = `f55c127` (même commit) ; `refonte-java-jpa` reste en `4181d2e` |
| Étiquette de retour arrière | `sauvegarde-avant-refonte-java-20261215` (= `2e932b3`) |
| Dépôt distant | aucun pour la source : **rien n'est poussé** |
| Copie de publication | **inchangée, en `212fad9`** : elle ne contient **pas** la migration JPA et ne doit pas être présentée comme la contenant |

Ensemble intégré (`91c33a4` → `f55c127`) : 234 fichiers, +24 959 / −3 422 lignes.

## 2. Code et images validés : ceux de `4416498`, intégrés dans `f55c127`

- Le **code validé est celui de `4416498`** (révision de code figée). Entre `4416498` et `f55c127`, **aucun fichier de `Backend/`, `Frontend/` ni `tests/` n'a changé** (0 fichier). Le reste est de la documentation (78 fichiers), `.gitignore` (règle de `.env.iso`), `docker-compose.iso.yml` et les outils d'inspection `scripts/embedded_versions.py`, `iso_env.py`, `iso_inspect.py`, `iso_load.py`, `iso_report.py`. Ces outils servent à l'inspection sur pile isolée ; le démarrage normal de la plateforme ne les utilise pas.
- Les **images exécutées** ont été construites depuis `4416498`. Contrôle fait à la rédaction de cette note (lecture seule, aucune reconstruction) : les conteneurs en marche utilisent bien les identifiants consignés dans `validation/images-4416498.txt`.

| Service | Identifiant d'image |
|---|---|
| orders-service | `a3011df17a2a` |
| stock-service | `efda23a7354e` |
| payment-service | `d42b70d8ef18` |

## 3. Résultats retenus (images `4416498`)

| Quoi | Résultat | Journal |
|---|---|---|
| JUnit (base neuve, dont 43 tests sur PostgreSQL réel) | 108 verts : common 17, stock 28, payment 22, orders 41 | hook de commit |
| `services` (passe complète) | 522 réussis, 10 ignorés (Stripe), 0 échec | `validation/services.log` |
| `repairs` (passe complète) | 81 réussis | `validation/repairs.log` |
| `db` | 151 réussis | `validation/db.log` |
| `auth` | 77 réussis | `validation/auth.log` |
| `data` (passe complète **continue**) | 116 réussis en 1 h 12 min 33 s | `validation/data-continue.log` |
| Navigateur (suite complète, 2 378 s, sur secteur) | 211 réussis, 2 ignorés, **1 échec** | `validation/navigateur.log`, `navigateur-scenarios.md` |
| Inspection des requêtes (pile isolée `reloop-iso`, 60 000 commandes, 500 000 mouvements) | 2 répétitions de requêtes d'origine supprimées, plans de même forme | `inspection/`, `docs/architecture/inspection-requetes-resultats.md` |
| Versions embarquées | Boot 4.1.2, Hibernate 7.4.13.Final, Lombok 1.18.48… | `versions-embarquees.md` |

La première passe `data` sur ces images a été **traversée par une veille du poste de 28 min 22 s** (17:34:52Z → 18:03:17Z). Elle est consignée (`validation/data.log`, `data-interrompue-par-veille.md`) et **non retenue** : seule la passe continue de 116 réussis compte. Les passes complètes ont tourné sur des commits qui ne diffèrent de `f55c127` que par de la documentation, des journaux et des outils (voir §2) : **aucune nouvelle suite n'a été lancée pour cette note**, et aucune reconstruction non plus.

## 4. Anomalies ouvertes et limites, conservées telles quelles

1. **503 intermittent `repairs-service` → `stock-service`** (premier appel après un redémarrage de stock-service, plus de 2 s) : **non résolu**. L'instrumentation de `a2b230d` est conservée, aucun délai ni nouvel essai n'a été modifié. Les passes vertes ne le corrigent pas.
2. **Échec intermittent de la photo de produit** (`admin-product-photo.spec.ts:52`) : 1 échec dans la passe navigateur complète, 6 réussites sur 6 en relance ciblée de ce seul fichier ; **cause non établie**.
3. **Paiement par carte Stripe** : 10 tests de la suite `services` et 2 scénarios navigateur ignorés (aucune clé de test dans l'environnement) ; aucun paiement réel n'a été exécuté.
4. **Horodatages d'état** : les quatre colonnes (`refunded_at`, `completed_at` des tentatives de paiement, `certified_at`, `installed_at`) reviennent à l'horloge de la base dans `4416498` ; justification et tests dans `docs/architecture/horloges-jpa.md`.
5. **Choix et écarts assumés** : DTO conservés en `record` (décision de l'utilisateur, aucune conversion de masse) ; Lombok est empaqueté dans les jars (observation, non corrigée) ; la transaction de création de commande est environ 10 ms plus longue en régime établi (cause non établie, voir le rapport d'inspection) ; le message du commit `481dd1d` annonce 13 dépôts pour orders-service, le nombre réel est 12 (message non réécrit).
6. **Limite de l'inspection** : mesures faites sur une pile isolée avec des données fictives, non sur la base de la pile principale (70 commandes seulement, plans sans intérêt).

## 5. Réglages d'alimentation

Aucun réglage temporaire de cette session ne reste à restaurer. Relevé du 2026-12-15 à 23:58 (heure locale) : fermeture du capot, bouton d'alimentation et bouton de veille valent tous **1 (« mettre en veille ») sur secteur**, soit les valeurs initiales documentées dans `docs/evidence/diagnostic-20261213/reglages-alimentation-valeurs-initiales.json` ; aucun marqueur de restauration en attente. La demande d'autorisation d'alimentation posée à propos de la passe interrompue est **close** : les passes ont été menées à terme sans modification de ces réglages. Rien n'a été modifié pour cette note.

## 6. Ce que cette étape ne fait pas

- Pas de reconstruction d'image, pas de nouvelle suite complète.
- Pas de push, pas de modification de la copie de publication. Quand elle sera mise à jour, il faudra y appliquer les commits de la migration, **comparer à nouveau les fichiers** et **refaire le contrôle des secrets** (fichiers et historique).
- Dossiers de travail `reloop-market-jpa` et `reloop-market-validation`, branche `refonte-java-jpa` et sauvegardes d'images `reloop-backup-*:pre-jpa-2eb6999` conservés jusqu'à décision de l'utilisateur.
