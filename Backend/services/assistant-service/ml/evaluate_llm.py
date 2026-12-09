#!/usr/bin/env python3
"""Compare des modèles (servis par Ollama, ou chargés directement) sur les mêmes questions jamais vues (ml/data/eval.jsonl), avec la même consigne qu'en service.

    python Backend/services/assistant-service/ml/evaluate_llm.py llama3.2:latest reloop-rag:latest [--out resultats.json]
    <venv GPU>/python …/evaluate_llm.py hf:D:/reloop-ml/base-qwen hf:D:/reloop-ml/base-qwen+D:/reloop-ml/colab-adapter     # sans Ollama

Mesures automatiques, donc grossières :
- questions qui ont une réponse : cite le bon document, ne refuse pas, ne contient aucun nombre absent des extraits, reprend les mots utiles de la réponse attendue ;
- extrait manquant ou hors sujet : refuse (au lieu d'inventer).
Elles ne remplacent pas une relecture humaine : quelques réponses sont affichées.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from app.services.rag_prompt import messages  # noqa: E402

REFUSED = re.compile(r"ne trouve pas|pas cette information|pas d'information|aucune information|je ne sais pas|ne permettent pas|ne r[eé]pond(ent)? pas|pas mentionn|pas pr[eé]cis")
KINDS_WITH_ANSWER = ("section_vue", "section_jamais_vue")


def fold(s: str) -> str:
    return unicodedata.normalize("NFKD", s.lower()).encode("ascii", "ignore").decode()


def words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", fold(s))}


def judge(row: dict, text: str) -> dict:
    refused = bool(REFUSED.search(text.lower()))
    if row["kind"] not in KINDS_WITH_ANSWER:
        return {"refuse": refused}
    source = " ".join(e["excerpt"] + " " + e["document_id"] + f" {e['version']}" for e in row["excerpts"])
    body = re.sub(r"\(\s*source[^)]*\)", "", text, flags=re.I)
    body = re.sub(r"(?m)^\s*\d+[.)]\s", "", body)                    # numéros d'une liste : pas des faits
    invented = [n for n in re.findall(r"\d+", body) if n not in re.findall(r"\d+", source + row["question"])]
    expected = words(row["reference"])
    return {"cite": row["expected_document"] in text, "repond": not refused, "sans_nombre_invente": not invented,
            "mots_attendus": len(expected & words(body)) / len(expected) if expected else 0.0}


def pause_if_hot(max_temp: int) -> None:
    """Laisse refroidir la carte (sans effet s'il n'y a pas de nvidia-smi)."""
    def read() -> int:
        try:
            return int(subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader"], capture_output=True, text=True, timeout=30).stdout.split()[0])
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
            return 0
    if max_temp and read() > max_temp:
        started = time.time()
        while read() > max_temp - 6 and time.time() - started < 300:
            time.sleep(5)


def local_model(spec: str, max_temp: int):
    """Charge « hf:<base>[+<adaptateur>] » avec transformers (4 bits, calculs 32 bits : les réglages de l'entraînement) et renvoie une fonction de réponse."""
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from train_lora import cool_down

    base, _, adapter = spec.removeprefix("hf:").partition("+")
    tokenizer = AutoTokenizer.from_pretrained(base)
    quantized = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float32)
    model = AutoModelForCausalLM.from_pretrained(base, quantization_config=quantized, device_map={"": 0}, dtype=torch.float32, use_kernels=False)
    if adapter:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, adapter)
    model.eval()
    count = 0

    def answer(row: dict) -> tuple[str, float]:
        nonlocal count
        count += 1
        if max_temp and count % 3 == 0:
            cool_down(max_temp)
        prompt = tokenizer.apply_chat_template(messages(row["question"], row["excerpts"]), tokenize=False, add_generation_prompt=True)
        inputs = tokenizer(prompt, add_special_tokens=False, return_tensors="pt").to("cuda")
        started = time.time()
        with torch.no_grad():
            out = model.generate(**inputs, max_new_tokens=220, do_sample=False, temperature=None, top_p=None, top_k=None, pad_token_id=tokenizer.eos_token_id)
        return tokenizer.decode(out[0, inputs["input_ids"].shape[1]:], skip_special_tokens=True).strip(), time.time() - started

    return answer


def ask(http, model: str, row: dict) -> tuple[str, float]:
    started = time.time()
    r = http.post("/api/chat", json={"model": model, "messages": messages(row["question"], row["excerpts"]), "stream": False,
                                     "options": {"temperature": 0, "num_predict": 300, "num_ctx": 4096, "seed": 1}})
    r.raise_for_status()
    return r.json()["message"]["content"].strip(), time.time() - started


def summarize(results: list[dict]) -> dict:
    def mean(rows, key):
        return round(sum(r["scores"][key] for r in rows) / len(rows), 3) if rows else None
    out = {}
    for kind in KINDS_WITH_ANSWER:
        rows = [r for r in results if r["kind"] == kind]
        out[kind] = {"questions": len(rows), **{k: mean(rows, k) for k in ("cite", "repond", "sans_nombre_invente", "mots_attendus")}}
    for kind in ("extrait_manquant", "hors_sujet", "voisin_sans_reponse"):
        rows = [r for r in results if r["kind"] == kind]
        out[kind] = {"questions": len(rows), "refuse": mean(rows, "refuse")}
    out["secondes_par_reponse"] = round(sum(r["seconds"] for r in results) / len(results), 1)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("models", nargs="+")
    ap.add_argument("--url", default="http://127.0.0.1:11434")
    ap.add_argument("--data", type=Path, default=HERE / "data" / "eval.jsonl")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--max-temp", type=int, default=76, help="pause au-delà de cette température (0 : jamais)")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    rows = [json.loads(line) for line in args.data.read_text(encoding="utf-8").splitlines() if line]
    report = {}
    http = None
    for model in args.models:
        if model.startswith("hf:"):
            answer = local_model(model, args.max_temp)
        else:
            import httpx
            http = http or httpx.Client(base_url=args.url, timeout=300)
            answer = lambda row, name=model: (pause_if_hot(args.max_temp), ask(http, name, row))[1]      # noqa: E731
        answer(rows[0])                                                # chargement du modèle, non chronométré
        results = []
        for row in rows:
            text, seconds = answer(row)
            results.append({"kind": row["kind"], "question": row["question"], "answer": text, "seconds": seconds, "scores": judge(row, text)})
        report[model] = {"summary": summarize(results), "answers": results}
        summary = json.dumps(report[model]["summary"], ensure_ascii=False, indent=1)
        print(f"\n=== {model}\n{summary}", flush=True)
        if args.out:                                                   # écrit après chaque modèle : une interruption ne perd pas les précédents
            args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
