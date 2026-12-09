#!/usr/bin/env python3
"""Fine-tuning LoRA (QLoRA 4 bits) d'un petit modèle de langage sur les réponses documentaires de ReLoop.

    <venv GPU>/python Backend/services/assistant-service/ml/train_lora.py --base D:/reloop-ml/base-qwen --out D:/reloop-ml/adapter

Exige torch (CUDA), transformers, peft, bitsandbytes (environnement séparé : voir ml/README.md). Données : ml/data/train.jsonl (build_dataset.py).
Écrit l'adaptateur LoRA et `training.json` (réglages, perte par époque, durée). Une carte de 4 Go suffit pour un modèle de 1,5 milliard de paramètres.

Calculs en 32 bits : sur la carte utilisée (NVIDIA T1200, sans unités 16 bits), le 16 bits était 3 fois plus lent (11 s par exemple au lieu de 3,5).
Seules les couches hautes sont adaptées (--layers) : moins de calcul en retour.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

HERE = Path(__file__).resolve().parent


def encode(tokenizer, row: dict, max_length: int) -> tuple[list[int], list[int]] | None:
    """Jetons de la conversation ; la perte ne porte que sur la réponse (tout le reste vaut -100)."""
    prompt = tokenizer.apply_chat_template(row["messages"][:-1], tokenize=False, add_generation_prompt=True)
    full = prompt + row["messages"][-1]["content"] + tokenizer.eos_token
    p = tokenizer(prompt, add_special_tokens=False)["input_ids"]
    f = tokenizer(full, add_special_tokens=False)["input_ids"]
    if len(f) > max_length:
        return None
    return f, [-100] * len(p) + f[len(p):]


def gpu_temperature() -> int:
    out = subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader"], capture_output=True, text=True, timeout=30)
    return int(out.stdout.split()[0])


def cool_down(limit: int) -> float:
    """Pause tant que la carte dépasse `limit` °C (jusqu'à 6 degrés sous le seuil). Renvoie les secondes d'attente."""
    if gpu_temperature() <= limit:
        return 0.0
    started = time.time()
    torch.cuda.empty_cache()
    while gpu_temperature() > limit - 6 and time.time() - started < 300:
        time.sleep(5)
    return time.time() - started


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--data", type=Path, default=HERE / "data" / "train.jsonl")
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--val", type=Path, default=HERE / "data" / "val.jsonl", help="exemples de validation : le meilleur état est gardé")
    ap.add_argument("--layers", type=int, default=12, help="nombre de couches hautes adaptées")
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--accumulate", type=int, default=4)
    ap.add_argument("--max-length", type=int, default=1100)
    ap.add_argument("--seed", type=int, default=20261208)
    ap.add_argument("--max-temp", type=int, default=0, help="mode doux : pause au-delà de cette température (°C) et priorité basse ; 0 = aucun frein")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.max_temp and os.name == "nt":                     # le PC reste utilisable : priorité « inférieure à la normale »
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x00004000)
    random.seed(args.seed)
    torch.manual_seed(args.seed)

    tokenizer = AutoTokenizer.from_pretrained(args.base)
    rows = [json.loads(line) for line in args.data.read_text(encoding="utf-8").splitlines() if line]
    encoded = [e for e in (encode(tokenizer, r, args.max_length) for r in rows) if e]
    print(f"{len(encoded)} exemples utilisés sur {len(rows)}", flush=True)

    quantized = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float32, bnb_4bit_use_double_quant=False)
    model = AutoModelForCausalLM.from_pretrained(args.base, quantization_config=quantized, device_map={"": 0}, dtype=torch.float32,
                                                 use_kernels=False)                   # jamais de noyau téléchargé et exécuté depuis le Hub
    for parameter in model.parameters():
        parameter.requires_grad = False
    model.enable_input_require_grads()
    depth = model.config.num_hidden_layers
    model = get_peft_model(model, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.1, task_type="CAUSAL_LM", target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
                                             layers_to_transform=list(range(depth - args.layers, depth))))
    model.config.use_cache = False
    trainable = [p for p in model.parameters() if p.requires_grad]
    print(f"paramètres entraînés : {sum(p.numel() for p in trainable):,}", flush=True)

    optimizer = torch.optim.AdamW(trainable, lr=args.lr, weight_decay=0.01)
    steps = args.epochs * (len(encoded) // args.accumulate)
    schedule = torch.optim.lr_scheduler.OneCycleLR(optimizer, args.lr, total_steps=steps + args.epochs, pct_start=0.1, anneal_strategy="cos")
    validation = []
    if args.val and args.val.exists():
        validation = [e for e in (encode(tokenizer, json.loads(line), args.max_length) for line in args.val.read_text(encoding="utf-8").splitlines() if line) if e]
    losses, val_losses, best, started, paused = [], [], (float("inf"), 0), time.time(), 0.0

    def loss_of(ids: list[int], labels: list[int]) -> torch.Tensor:
        answer = sum(x != -100 for x in labels)                           # la perte ne porte que sur la réponse : ne calculer les scores que là
        logits = model(input_ids=torch.tensor([ids], device="cuda"), logits_to_keep=answer + 1, use_cache=False).logits
        return torch.nn.functional.cross_entropy(logits[0, :-1].float(), torch.tensor(ids[-answer:], device="cuda"))

    model.train()
    for epoch in range(args.epochs):
        order = random.sample(range(len(encoded)), len(encoded))
        total = 0.0
        for n, i in enumerate(order, 1):
            loss = loss_of(*encoded[i])
            (loss / args.accumulate).backward()
            total += loss.item()
            if n % args.accumulate == 0 or n == len(order):
                torch.nn.utils.clip_grad_norm_(trainable, 1.0)
                optimizer.step()
                optimizer.zero_grad(set_to_none=True)
                if schedule.last_epoch < schedule.total_steps - 1:
                    schedule.step()
                if args.max_temp:
                    paused += cool_down(args.max_temp)
            if n % 50 == 0 or n == 8:
                print(f"époque {epoch + 1} : {n}/{len(order)} perte moyenne {total / n:.4f} ({time.time() - started:.0f} s, {torch.cuda.max_memory_allocated() / 1e9:.2f} Go)", flush=True)
        losses.append(total / len(order))
        if validation:                                                # le meilleur état sur la VALIDATION est gardé : pas d'apprentissage par cœur au-delà
            model.eval()
            with torch.no_grad():
                val_loss = sum(loss_of(ids, labels).item() for ids, labels in validation) / len(validation)
            model.train()
            val_losses.append(val_loss)
            print(f"époque {epoch + 1}/{args.epochs} terminée, perte {losses[-1]:.4f}, perte de validation {val_loss:.4f}", flush=True)
            if val_loss < best[0]:
                best = (val_loss, epoch + 1)
                args.out.mkdir(parents=True, exist_ok=True)
                model.save_pretrained(args.out)
                tokenizer.save_pretrained(args.out)
        else:
            print(f"époque {epoch + 1}/{args.epochs} terminée, perte {losses[-1]:.4f}", flush=True)

    if not validation:
        args.out.mkdir(parents=True, exist_ok=True)
        model.save_pretrained(args.out)
        tokenizer.save_pretrained(args.out)
    report = {"base": args.base.name, "examples": len(encoded), "epochs": args.epochs, "learning_rate": args.lr, "lora_rank": 16, "adapted_top_layers": args.layers,
              "validation_examples": len(validation), "validation_loss_per_epoch": [round(x, 4) for x in val_losses], "kept_epoch": best[1] if validation else args.epochs,
              "loss_per_epoch": [round(x, 4) for x in losses], "minutes": round((time.time() - started) / 60, 1), "cooling_pause_minutes": round(paused / 60, 1), "max_temp_c": args.max_temp or None,
              "gpu": torch.cuda.get_device_name(0), "peak_gpu_gb": round(torch.cuda.max_memory_allocated() / 1e9, 2), "seed": args.seed}
    (args.out / "training.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
