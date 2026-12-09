# ADR-027 — Chatbot : recherche par embeddings et petit modèle fine-tuné pour les réponses documentaires

Date : 2026-12-09 · Statut : accepté et appliqué (demandé par l'utilisateur)

## Contexte
L'assistant cherchait dans 8 documents par mots-clés et laissait `llama3.2` (3 B, non entraîné) rédiger, ou montrait l'extrait tel quel.
L'utilisateur demande un vrai RAG et un modèle de langage réellement fine-tuné.

## Décision
**Recherche** (`app/services/docs.py`)
- Embeddings `bge-m3` (Ollama), comparés à la question ; les droits sont appliqués avant le classement. Repli sur les mots-clés si le modèle ne répond pas.
- Seuil de similarité 0,45, choisi sur les questions de réglage.

**Rédaction** (`app/services/rag_answer.py`, `ml/`)
- `Qwen2.5-1.5B-Instruct` (Apache 2.0) adapté par LoRA sur 466 exemples : répondre à partir des extraits, citer la source, refuser sinon.
- Installé dans Ollama sous le nom `reloop-rag` ; il ne rédige que les réponses documentaires. Les outils restent pilotés par `llama3.2`.
- La réponse n'est gardée que si elle cite un document fourni et n'ajoute aucun nombre. Un refus affiche aussi le passage le plus proche, annoncé comme tel.

## Mesures (questions jamais utilisées pour entraîner ni régler)

Recherche, 72 questions reformulées et 12 hors sujet :

| | Bon passage en premier | Dans les 3 premiers | Hors sujet qui reçoit une source |
|---|---|---|---|
| Mots-clés (avant) | 27,8 % | 45,8 % | 33,3 % |
| Embeddings `bge-m3` | 48,6 % | 72,2 % | 25,0 % |

Rédaction, 108 cas (le bon extrait est fourni quand il existe) :

| | `llama3.2` | Qwen 1,5 B non entraîné | `reloop-rag` |
|---|---|---|---|
| Cite le bon document (sections vues / jamais vues) | 40 % / 40 % | 32 % / 47 % | **74 % / 87 %** |
| Répond quand la réponse existe | **98 % / 87 %** | 77 % / 100 % | 79 % / 87 % |
| Refuse quand le bon extrait manque | 4 % | 42 % | **83 %** |
| Refuse hors sujet | 100 % | 92 % | 100 % |
| Secondes par réponse (T1200) | 2,2 | — | 1,1 |

Les colonnes `llama3.2` et `reloop-rag` sont mesurées dans Ollama sur le PC ; le modèle non entraîné l'a été sur Colab (4 bits, `resultats.json`).

## Deuxième entraînement (2026-12-09, nouveau jeu : 400 exemples dont 22 % de refus, évalué sur 146 questions)
Mesuré dans Ollama sur le PC (`docs/evidence/rag-finetuning-v2-ollama-20261209.json`), modèle converti en 8 bits :

| Mesure | Première version | Deuxième version |
|---|---|---|
| Section vue pendant l'entraînement : source citée / réponse donnée | 68 % / 82 % | 65 % / 81 % |
| Section jamais vue : source citée / réponse donnée | 76 % / 86 % | 62 % / 67 % |
| Extrait manquant : refus correct | 84 % | 87 % |
| Hors sujet / voisin sans réponse : refus correct | 100 % / 100 % | 100 % / 100 % |
| Nombres inventés | aucun | aucun |

**Conclusion honnête : la deuxième version ne fait pas mieux que la première.** Elle refuse un peu plus souvent à raison (87 % contre 84 %), mais répond
moins sur les sections jamais vues. Sur Colab (4 bits, jeu de 146 questions), l'adaptateur apporte un net gain face au modèle non entraîné (refus des extraits
manquants 84 % contre 36 %, source citée 67 % contre 36 %). Les écarts entre les deux versions (quelques questions sur 21 ou 31) sont dans la marge de bruit ;
la version installée sous le nom `reloop-rag` est la deuxième, la première reste disponible sous `reloop-rag-v1`.

## Ce que ces chiffres ne disent pas
- Mesures automatiques (document cité, mots attendus, refus) ; aucune évaluation humaine systématique.
- La perte d'entraînement est tombée à 0,001 : le modèle **récite** largement les paragraphes appris. Sur des sections jamais vues, il reprend moins de
  la moitié des mots attendus, et il peut répondre avec assurance sur le mauvais passage.
- Il refuse à tort environ une question sur cinq.
- Corpus et questions écrits par nous (données synthétiques) ; rien n'est mesuré sur de vrais utilisateurs.

## Conditions d'entraînement
Google Colab, GPU Tesla T4, 4 époques, 26 minutes (`ml/reloop_finetuning_colab.ipynb`). Essai préalable sur le PC (T1200, 4 Go) interrompu :
près d'une heure et forte chauffe. La conversion au format Ollama a aussi été faite sur Colab (`ml/reloop_evaluation_colab.ipynb`) avec `llama.cpp` v1.1.1.
Les poids (1,6 Go) ne sont pas versionnés.

## Alternatives écartées
- Fine-tuner sur les faits plutôt que la manière de répondre : les faits changent, ils viennent de la recherche.
- Remplacer aussi le pilotage des outils par le petit modèle : non mesuré, risque trop élevé.
- Azure : toujours non configuré.

## Conséquences
- Sans `reloop-rag` dans Ollama, le chatbot affiche l'extrait comme avant (`ASSISTANT_RAG_MODEL` vide pour le désactiver).
- Après tout changement du corpus, la recherche suit automatiquement ; le modèle, lui, n'est pas réentraîné.
