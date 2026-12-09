# ml/ : RAG et fine-tuning de l'assistant

| Fichier | Rôle |
|---|---|
| `questions.py` | questions écrites à la main (entraînement, mesure, sections mises de côté, hors sujet) |
| `eval_rag.py` | recherche documentaire : mots-clés contre embeddings ; choisit le seuil |
| `build_dataset.py` | écrit `data/train.jsonl` et `data/eval.jsonl` |
| `train_lora.py` | fine-tuning LoRA (base chargée en 4 bits) sur carte graphique |
| `make_colab.py`, `reloop_finetuning_colab.ipynb` | tout sur Google Colab : entraînement, test, conversion au format d'Ollama (notebook autonome) |
| `export_to_ollama.py` | fusionne et installe le modèle dans Ollama (`reloop-rag`) |
| `evaluate_llm.py` | compare des modèles Ollama sur les questions de mesure |

## Reproduire

Prérequis : Ollama avec `bge-m3` ; pour l'entraînement, un environnement Python séparé avec PyTorch CUDA, `transformers`, `peft`, `bitsandbytes`,
`accelerate`, et le modèle de base `Qwen/Qwen2.5-1.5B-Instruct` (licence Apache 2.0) téléchargé localement. Sur cette machine : `D:\reloop-ml`.

```bash
python Backend/services/assistant-service/ml/eval_rag.py
python Backend/services/assistant-service/ml/build_dataset.py
D:/reloop-ml/venv/Scripts/python.exe Backend/services/assistant-service/ml/train_lora.py --base D:/reloop-ml/base-qwen --out D:/reloop-ml/adapter
D:/reloop-ml/venv/Scripts/python.exe Backend/services/assistant-service/ml/export_to_ollama.py --base D:/reloop-ml/base-qwen --adapter D:/reloop-ml/adapter
python Backend/services/assistant-service/ml/evaluate_llm.py llama3.2:latest reloop-rag:latest
```

### Entraîner sur Google Colab

Importer `reloop_finetuning_colab.ipynb` dans Colab, choisir un GPU T4, « Tout exécuter » (30 à 45 minutes) : il télécharge `resultats.json` et `reloop-rag-q8.gguf`.
L'installer avec `export_to_ollama.py --gguf reloop-rag-q8.gguf`. Sur le PC (T1200 4 Go), l'entraînement dure près d'une heure et chauffe fortement la machine.

Les poids du modèle ne sont pas versionnés (plusieurs Go) : ils restent hors du dépôt.

## Activer dans le chatbot

`ASSISTANT_EMBEDDING_MODEL` (défaut `bge-m3`) active la recherche sémantique ; `ASSISTANT_RAG_MODEL` (défaut `reloop-rag` dans Compose) fait rédiger les réponses
documentaires par le modèle fine-tuné ; absent d'Ollama, l'extrait est affiché tel quel. Résultats et décision : `docs/adr/ADR-027-rag-et-fine-tuning.md`.
