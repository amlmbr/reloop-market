#!/usr/bin/env python3
"""Fabrique le notebook Google Colab du fine-tuning, AUTONOME : entraînement, test sur les questions jamais vues, conversion au format d'Ollama, téléchargements.

    python Backend/services/assistant-service/ml/make_colab.py        # écrit ml/reloop_finetuning_colab.ipynb

À refaire après tout changement de train_lora.py, evaluate_llm.py ou des données (ml/data). Le code et les données sont DANS le fichier. Elles sont synthétiques
(corpus et catalogue de démonstration) : aucune donnée personnelle, aucun secret. Ce sont les mêmes scripts que sur le PC ; la carte de Colab a plus de mémoire,
donc toutes les couches sont adaptées. La conversion utilise l'outil officiel llama.cpp, exécuté sur la machine de Colab.
"""
from __future__ import annotations

import base64
import gzip
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "reloop_finetuning_colab.ipynb"
VERSIONS = "transformers==5.27.0 peft==0.22.0 bitsandbytes==0.50.2 accelerate==1.16.0"
LLAMA_CPP_TAG = "v1.1.1"


def packed(path: Path) -> str:
    return base64.b64encode(gzip.compress(path.read_bytes().replace(b"\r\n", b"\n"), mtime=0)).decode("ascii")


def code(*lines: str) -> dict:
    source = "\n".join(lines)
    return {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": source.splitlines(keepends=True)}


def text(*lines: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": "\n".join(lines).splitlines(keepends=True)}


def main() -> None:
    files = {"ml/train_lora.py": HERE / "train_lora.py", "ml/evaluate_llm.py": HERE / "evaluate_llm.py", "app/services/rag_prompt.py": HERE.parent / "app" / "services" / "rag_prompt.py",
             "train.jsonl": HERE / "data" / "train.jsonl", "val.jsonl": HERE / "data" / "val.jsonl", "eval.jsonl": HERE / "data" / "eval.jsonl"}
    cells = [
        text("# ReLoop Market : fine-tuning de l'assistant documentaire (tout en un)",
             "",
             "1. Menu **Exécution > Modifier le type d'exécution** : choisir **GPU T4**, puis Enregistrer.",
             "2. Menu **Exécution > Tout exécuter**. Compter 30 à 45 minutes. Laisser l'onglet ouvert.",
             "3. À la fin, deux fichiers se téléchargent dans le dossier Téléchargements : **resultats.json** (quelques dizaines de Ko) et **reloop-rag-q8.gguf** (environ 1,6 Go).",
             "",
             "Le notebook : entraîne le modèle, le compare au modèle de base sur des questions jamais vues, puis le convertit au format d'Ollama avec l'outil officiel llama.cpp "
             "(exécuté ici, sur la machine de Google). Données synthétiques (documents et catalogue de démonstration) : aucune donnée personnelle, aucun mot de passe."),
        code("import torch", "assert torch.cuda.is_available(), 'Pas de GPU : Exécution > Modifier le type d\\'exécution > GPU T4'", "print(torch.cuda.get_device_name(0))"),
        code(f"!pip install -q {VERSIONS}"),
        code("import base64, gzip, pathlib",
             "def ecrire(nom, contenu):",
             "    p = pathlib.Path(nom); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(gzip.decompress(base64.b64decode(contenu)))",
             *[f"ecrire('{name}', '{packed(path)}')" for name, path in files.items()],
             "print(sum(1 for _ in open('train.jsonl', encoding='utf-8')), 'exemples d\\'entraînement')"),
        code("!python -c \"from huggingface_hub import snapshot_download; snapshot_download('Qwen/Qwen2.5-1.5B-Instruct', local_dir='base-qwen')\""),
        code("!python ml/train_lora.py --base base-qwen --data train.jsonl --val val.jsonl --out adapter --epochs 4 --layers 28"),
        code("!python ml/evaluate_llm.py hf:base-qwen hf:base-qwen+adapter --data eval.jsonl --max-temp 0 --out resultats.json",
             "from google.colab import files", "files.download('resultats.json')"),
        code("import torch",
             "from peft import PeftModel",
             "from transformers import AutoModelForCausalLM, AutoTokenizer",
             "modele = AutoModelForCausalLM.from_pretrained('base-qwen', dtype=torch.float16, device_map='cpu', use_kernels=False)",
             "PeftModel.from_pretrained(modele, 'adapter').merge_and_unload().save_pretrained('merged')",
             "AutoTokenizer.from_pretrained('base-qwen').save_pretrained('merged')",
             "del modele"),
        code(f"!git clone -q --depth 1 --branch {LLAMA_CPP_TAG} https://github.com/ggml-org/llama.cpp",
             "!python llama.cpp/convert_hf_to_gguf.py merged --outtype q8_0 --outfile reloop-rag-q8.gguf",
             "!ls -lh reloop-rag-q8.gguf"),
        code("from google.colab import files", "files.download('reloop-rag-q8.gguf')"),
    ]
    notebook = {"cells": cells, "metadata": {"accelerator": "GPU", "colab": {"provenance": []}, "kernelspec": {"display_name": "Python 3", "name": "python3"}},
                "nbformat": 4, "nbformat_minor": 0}
    OUT.write_text(json.dumps(notebook, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print(f"écrit : {OUT} ({OUT.stat().st_size // 1024} Ko)")


if __name__ == "__main__":
    main()
