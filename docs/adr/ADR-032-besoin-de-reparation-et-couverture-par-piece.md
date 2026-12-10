# ADR-032 — Besoin de réparation complété et couverture par pièce

Statut : acceptée, 2026-12-10. Backend, contrat, interfaces et tests réalisés ; la vérification de non-régression complète est tracée dans `docs/evidence/`.

## Contexte
Une demande portait l'équipement, la panne, un budget et des catégories de pièces complémentaires, mais seule la **pièce principale** était recherchée, réservée et installée : les pièces complémentaires n'alimentaient que le plan d'achats (A5). Manquaient aussi la quantité, l'urgence, l'échéance et les documents. Le service Stock n'autorisait qu'**une réservation vivante par réparation**.

## Décisions
- **Champs du besoin** (migration repairs V3, contrat OpenAPI compatible : champs optionnels avec valeurs par défaut) : `quantity` (1 à 20, quantité de CHAQUE pièce requise), `urgency` (`LOW|NORMAL|HIGH|CRITICAL`), `due_date` (jamais dans le passé à la création), `documents` (5 au plus : nom, type, lien **https** facultatif). Les documents sont des **références** : aucun fichier n'est téléversé, lu ni extrait (A7 reste non développé).
- **Un besoin par catégorie** : pièce principale puis chaque pièce complémentaire. La correspondance (A3) est exécutée **besoin par besoin** ; chaque proposition porte `need_category` et sa quantité.
- **Quantité** : une proposition réserve autant d'exemplaires certifiés que demandé (les `N` meilleurs : grade puis date de contrôle) ; sinon la pièce n'est pas proposée et la raison est dite (« quantité demandée : N ; seulement k exemplaire(s) »).
- **Couverture** : une acceptation couvre UN besoin. La demande reste `MATCHED` tant qu'un besoin n'est pas couvert et ne passe à `ACCEPTED` que lorsque **tous** le sont (événements d'historique `NEED_COVERED` puis `ACCEPTED`). Elle n'est clôturable qu'alors. Réponse : `needs[]` (catégorie, couverte, étape `NONE|PROPOSED|RESERVED|INSTALLED`) et `coverage` (requis, couverts, complète, manquants).
- **Proposition ≠ réservation ≠ consommation** : `PROPOSED` ne réserve rien ; l'acceptation réserve (`RESERVED`) ; la clôture installe réellement tous les exemplaires (`INSTALLED`).
- **Double attribution** : l'exclusivité est celle de l'**exemplaire** (verrou et statut côté Stock). Une réservation partielle (un exemplaire pris entre-temps) est **défaite** : les exemplaires déjà réservés par cette tentative sont rendus. L'annulation d'un dossier partiellement couvert rend tous les exemplaires.
- **Stock-service** (migration inventory V4) : l'index unique « une réservation vivante par réparation » est remplacé par un index de recherche ; un exemplaire reste réservable par une seule réparation à la fois.
- **Atelier** (back-office) : tri par priorité (urgence puis échéance), filtres urgence et « échéance dépassée », badges, couverture par pièce, documents.
- **Responsable de l'atelier (attribution d'un dossier à une personne)** : **non retenu** dans ce chantier (aucun besoin établi) ; documenté comme non développé.

## Preuves
`tests/integration/repairs/test_repair_needs.py` (7 : champs et validations, filtres et priorité, couverture besoin par besoin et clôture, besoin sans pièce, quantité, réservation partielle défaite, double attribution), unitaires repairs-service (+4 : besoins, quantité, meilleurs exemplaires), règles du formulaire (+4), e2e du formulaire.

## Limites
- Le budget s'applique **par pièce**, pas au total du dossier.
- Le plan d'achats A5 et les brouillons A9 gardent leur logique (ils calculent la couverture d'achat, distincte de la réservation d'exemplaires déjà en stock).
- Pas de téléversement de documents ; pas de responsable d'atelier.
