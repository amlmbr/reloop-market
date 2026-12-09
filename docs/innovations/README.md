# Innovations A1 à A10 — état réel dans ReLoop Market

Ce dossier regroupe, par innovation, la spécification d'origine (fiches du paquet « Innovations Foundry »), **ce qui a été réellement construit** et **comment c'est prouvé**. Chaque `README.md` de fiche commence par un statut honnête ; les preuves sont des fichiers, des tests ou des journaux — jamais une affirmation.

> Règle de lecture : « vérifié » = un test ou une commande a été exécuté et son résultat est conservé. « Implémenté, non exécuté » = le code existe mais n'a pas tourné contre le vrai système cible. Aucune capacité n'est déclarée au-delà.

## Tableau de bord

| Fiche | Sujet | Statut | Où |
|---|---|---|---|
| A1 | Réparations | **vérifié** (incrément 5) | `Backend/services/repairs-service` |
| A2 | Traçabilité des exemplaires | **vérifié** (incrément 5) | `Backend/services/inventory-service` |
| A3 | Rapprochement pièce ↔ demande | **vérifié** (inc. 5–6) | `repairs-service/app/services/matching.py`, `watcher.py` |
| A4 | Recommandations de pièces | **V1 vérifiée** ; « souvent acheté avec » appris sur données simulées | `repairs-service/app/services/part_recommendations.py`, `GET /v1/recommendations` |
| A5 | Priorisation des achats | **plan sous budget et allocation multi-pièces vérifiés** ; les brouillons A9 reprennent le plan multi (`parts=multi`, 2026-11-08) | `repairs-service/app/services/purchase_plan.py`, `multipart.py`, migration V2 |
| A6 | Assistant Foundry + secours Llama | **assistant et Llama local vérifiés** ; **Azure/Foundry : bloqué, jamais exécuté** | `Backend/services/assistant-service`, `Frontend/apps/admin/src/pages/AssistantPage.tsx` |
| A7 | Extraction de documents | **non développé** | — |
| A8 | Prévision de la demande | **vérifié** (MAE seulement) | `repairs-service/app/services/demand_forecast.py` |
| A9 | Agent d'achats (brouillons approuvables) | **vérifié**, fournisseurs **simulés** | `assistant-service/app/services/proposals.py`, page « Approvisionnements » |
| A10 | Fine-tuning | **réalisé sur données synthétiques** (ADR-027) | `assistant-service/ml/`, modèle `reloop-rag` |

## Ce qui bloque, précisément

- **Azure / Microsoft Foundry** : aucun abonnement, ressource, déploiement de modèle ni budget n'a été fourni. L'adaptateur est écrit et testé avec un transport simulé (traduction, 401/403/429/5xx, filtre de contenu) ; il n'a **jamais** appelé Azure. L'état affiché est `NOT_CONFIGURED` ; aucun « agent Foundry publié » n'existe. Définition et runbook : `A6-assistant-interne/foundry/`.
- **Embeddings / OCR** : aucun modèle configuré → pas de recherche sémantique ni d'extraction (A7).

## Documents transverses

- `ROADMAP.md` — phases réalisées et suivantes · `MATRICE_EXIGENCES_PREUVES.md` — exigence → implémentation → preuve → statut.
- `commun/` — documents d'origine (architecture cible, actions d'interface, routage Azure/Llama, contrats et évaluation, configuration d'exemple, déploiement Foundry). Ils décrivent la **cible** ; la réalité est dans les fiches et la matrice.
- `docs/adr/ADR-011-assistant-et-recommandations.md` — découpage en services · `docs/evidence/` — journaux d'exécution.

## Démarrer et vérifier

```bash
python scripts/up.py                               # pile complète (core + assistant-service) ; Ollama doit tourner sur l'hôte pour le secours local
python scripts/run_tests.py --level unit           # tests unitaires (dont assistant-service et repairs-service)
python scripts/eval_assistant.py                   # comportement de l'assistant sur la pile réelle (Llama local)
python scripts/foundry_smoke.py                    # Azure : sans configuration, sort en code 2 « NOT_CONFIGURED » et n'appelle rien
```
