# A7 — Extraction sourcée des fiches techniques

**Statut dans le projet ReLoop : NON DÉVELOPPÉ.**

## Carte de repérage (état du 2026-11-20, après la refonte des paquets)

| Rubrique | Contenu |
|---|---|
| Besoin métier | Produire des fiches techniques structurées à partir de documents, avec provenance et validation humaine avant publication. |
| Service responsable | Aucun (non développé). |
| Fichiers et fonctions | Aucun : pas de route, pas de worker, pas de moteur OCR ou d'extraction (vérifié par `scripts/acceptance_a6_a10.py`). |
| Contrat | Aucun. |
| Données | Aucune ; la saisie des compatibilités est manuelle dans le catalogue. |
| Droits | Sans objet. |
| Scénario de démonstration | Aucun : l'annoncer comme non développé. |
| Preuves | `docs/evidence/innovations-acceptance/A7.json` (absence constatée). |
| Limites | Prérequis avant tout code : un moteur d'extraction, des documents réels, un jeu d'évaluation. |


## Réalisation (preuves et limites)

- Aucun code. Raison : l'extraction de fiches techniques exige un moteur OCR/extraction et un jeu de documents réels, absents ; en produire une version simulée aurait donné une fausse impression de capacité.
- Ce qui existe autour : le corpus documentaire de l'assistant (procédures en Markdown avec droits) et la saisie manuelle des compatibilités dans le catalogue.
- Prochaine étape : choisir un moteur d'extraction, collecter des fiches réelles, définir un jeu d'évaluation avant tout code.

> Le reste de ce fichier reprend la fiche d'origine (spécification) ; seule cette section décrit ce qui a réellement été fait et vérifié.

## Besoin métier

Préparer des fiches structurées à partir de documents, avec provenance et validation avant publication.

## Fonctionnalités

- Upload contrôlé, original versionné et traitement asynchrone.
- Texte natif ou OCR selon type de document.
- Extraction, normalisation des unités et schéma validé.
- Interface document/champs, corrections puis publication via API Catalogue.

## Intégration et propriété

Worker documentaire et API de jobs ; OCR Azure configuré ou local, puis modèle d’extraction autorisé. Un Llama textuel ne remplace pas l’OCR.

## Règles essentielles

- Champ absent laissé inconnu plutôt qu’inventé.
- Compatibilité uniquement si la source la justifie.
- Publication idempotente avec contrôle de version.
- Une confiance LLM déclarée n’est pas une probabilité calibrée.

## Vérifications à réaliser

- Scan, texte natif et document partiellement lisible.
- Référence absente et unités incohérentes.
- Provenance par champ et validation avant écriture.
- Exactitude par champ sur un jeu annoté.

## Relations

Enrichit catalogue/A2 ; A6 retrouve les sources ; A10 peut étudier une amélioration ciblée.

## Scénario de démonstration

Déposer une fiche, corriger une tension extraite, consulter la preuve puis publier la fiche autorisée.

## Suivi à renseigner pendant le développement

- Code et migrations : chemins à compléter après création réelle.
- Contrats : chemins et versions à compléter.
- Données de test : provenance et caractère synthétique à documenter.
- Résultats : mesures réelles et limites à consigner.
- Preuves : captures/logs expurgés uniquement lorsqu’ils existent.

Lire le prompt global et les documents communs avant implémentation.

