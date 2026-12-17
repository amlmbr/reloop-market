#!/usr/bin/env python3
"""Fabrique la liste des crédits photo affichée par la boutique (page « Crédits »), à partir du manifeste : aucune saisie à la main.

    python scripts/media_credits.py
"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "Frontend" / "apps" / "customer" / "src" / "services" / "mediaCredits.ts"

with (ROOT / "docs" / "assets" / "photo-manifest.csv").open(encoding="utf-8", newline="") as f:
    rows = [{"id": r["asset_id"], "credit": r["required_credit"], "license": r["license_or_permission"].split(" (")[0], "source": r["source_url"]} for r in csv.DictReader(f)]
OUT.write_text("// Fichier GÉNÉRÉ par scripts/media_credits.py depuis docs/assets/photo-manifest.csv : ne pas modifier à la main.\n"
               f"export const MEDIA_CREDITS: {{ id: string; credit: string; license: string; source: string }}[] = {json.dumps(rows, ensure_ascii=False, indent=1)};\n", encoding="utf-8")
print(len(rows), "crédits ->", OUT.relative_to(ROOT).as_posix())
