#!/usr/bin/env python3
"""Installe le modèle fine-tuné dans Ollama.

    python …/export_to_ollama.py --gguf reloop-rag-q8.gguf                  # fichier converti dans Colab : le chemin qui fonctionne

Autre chemin (fusion locale de l'adaptateur) : Ollama 0.40 ne sait pas importer un modèle Qwen2 au format Hugging Face, il faut alors le convertir.

    <venv GPU>/python Backend/services/assistant-service/ml/export_to_ollama.py --base D:/reloop-ml/base-qwen --adapter D:/reloop-ml/adapter

Fusion sur le processeur (aucune carte nécessaire), écrite dans --merged, puis `ollama create` avec quantification 8 bits. Aucun téléchargement.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

# Format de conversation des modèles Qwen (ChatML).
TEMPLATE = '''TEMPLATE """{{- range .Messages }}<|im_start|>{{ .Role }}
{{ .Content }}<|im_end|>
{{ end }}<|im_start|>assistant
"""
PARAMETER stop "<|im_end|>"
PARAMETER stop "<|im_start|>"
PARAMETER temperature 0
'''


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path)
    ap.add_argument("--gguf", type=Path, help="fichier déjà converti (reloop_finetuning_colab.ipynb) : l'installer tel quel")
    ap.add_argument("--adapter", type=Path, help="absent : installer le modèle de base tel quel (pour comparer)")
    ap.add_argument("--merged", type=Path, help="dossier de sortie du modèle fusionné")
    ap.add_argument("--name", default="reloop-rag")
    ap.add_argument("--quantize", default="int8", help="int8, int4 (formats acceptés par Ollama 0.40) ou vide pour garder le 16 bits")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if args.gguf:
        modelfile = args.gguf.parent / f"Modelfile-{args.name}"
        modelfile.write_text(f"FROM {args.gguf.resolve().as_posix()}\n{TEMPLATE}", encoding="utf-8", newline="\n")
        subprocess.run(["ollama", "create", args.name, "-f", str(modelfile)], check=True)
        print(f"modèle « {args.name} » installé dans Ollama")
        return
    if not args.base:
        ap.error("--base ou --gguf est obligatoire")
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    source = args.base
    if args.adapter:
        source = args.merged or args.adapter.parent / "merged"
        model = AutoModelForCausalLM.from_pretrained(args.base, dtype=torch.float16, device_map="cpu", use_kernels=False)
        PeftModel.from_pretrained(model, args.adapter).merge_and_unload().save_pretrained(source)
        AutoTokenizer.from_pretrained(args.base).save_pretrained(source)
    modelfile = source.parent / f"Modelfile-{args.name}"
    modelfile.write_text(f"FROM {source.as_posix()}\n{TEMPLATE}", encoding="utf-8", newline="\n")
    subprocess.run(["ollama", "create", args.name, *(["--quantize", args.quantize] if args.quantize else []), "-f", str(modelfile)], check=True)
    print(f"modèle « {args.name} » installé dans Ollama")


if __name__ == "__main__":
    main()
