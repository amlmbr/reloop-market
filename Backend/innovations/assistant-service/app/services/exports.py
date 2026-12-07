"""Exports d'un rapport : JSON, CSV, Markdown et XLSX. CHAQUE fichier est généré PUIS RELU et comparé au rapport source ; un fichier non relu n'est pas proposé au téléchargement.

Formats : JSON (le rapport tel quel), CSV (tableau « section;clé;valeur » précédé de lignes `#` de métadonnées), Markdown (lecture humaine), XLSX (openpyxl : une feuille de métadonnées et une par section).
PDF n'est PAS fourni : aucune génération PDF n'est présente et vérifiée dans cette version (voir ADR-016).
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from typing import Any

FORMATS = ("json", "csv", "md", "xlsx")


def _flat(report: dict) -> list[tuple[str, str, Any]]:
    """Lignes (section, clé, valeur) du rapport : la forme qui sert de référence à la relecture de chaque export."""
    rows: list[tuple[str, str, Any]] = []
    for name, sec in report["sections"].items():
        for k, v in sec.items():
            if isinstance(v, dict):
                for kk, vv in v.items():
                    rows.append((name, f"{k}.{kk}", vv))
            elif isinstance(v, list):
                rows.append((name, f"{k}.count", len(v)))
            else:
                rows.append((name, k, v))
    return rows


def _meta(report: dict) -> list[tuple[str, str]]:
    p = report["period"]
    return [("titre", report["title"]), ("période", p["label"]), ("début (UTC, inclus)", p["start"]), ("fin (UTC, exclue)", p["end"]), ("fuseau", p["timezone"]),
            ("filtres", json.dumps(report["filters"], ensure_ascii=False) if report["filters"] else "aucun"), ("généré le", report["generated_at"]),
            ("sources", " | ".join(f"{s['api']} lu {s['fetched_at']}" for s in report["sources"]) or "aucune"),
            ("sections indisponibles", " | ".join(f"{u['section']} : {u['reason']}" for u in report["unavailable"]) or "aucune"), ("rapport complet", "oui" if report["complete"] else "NON : voir sections indisponibles ou tronquées")]


def to_json(report: dict) -> bytes:
    return json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")


def to_csv(report: dict) -> bytes:
    buf = io.StringIO()
    for k, v in _meta(report):
        buf.write(f"# {k} : {v}\n")
    w = csv.writer(buf, delimiter=";", lineterminator="\n")
    w.writerow(["section", "clé", "valeur"])
    for sec, k, v in _flat(report):
        w.writerow([sec, k, "" if v is None else v])
    for u in report["unavailable"]:
        w.writerow([u["section"], "INDISPONIBLE", u["reason"]])
    return buf.getvalue().encode("utf-8-sig")


def to_md(report: dict) -> bytes:
    lines = [f"# {report['title']}", ""] + [f"- **{k}** : {v}" for k, v in _meta(report)] + [""]
    for name, sec in report["sections"].items():
        lines += [f"## {name}", "", "| clé | valeur |", "|---|---|"] + [f"| {k} | {'' if v is None else v} |" for s, k, v in _flat(report) if s == name] + [""]
    if report["unavailable"]:
        lines += ["## Données indisponibles", ""] + [f"- **{u['section']}** : {u['reason']}" for u in report["unavailable"]] + [""]
    return "\n".join(lines).encode("utf-8")


def to_xlsx(report: dict) -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Métadonnées"
    ws.append(["Champ", "Valeur"])
    for k, v in _meta(report):
        ws.append([k, v])
    for name in report["sections"]:
        sh = wb.create_sheet(name[:31])
        sh.append(["clé", "valeur"])
        for sec, k, v in _flat(report):
            if sec == name:
                sh.append([k, v if isinstance(v, (int, float, str, bool)) or v is None else json.dumps(v, ensure_ascii=False)])
    if report["unavailable"]:
        sh = wb.create_sheet("Indisponible")
        sh.append(["section", "cause"])
        for u in report["unavailable"]:
            sh.append([u["section"], u["reason"]])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def verify(fmt: str, data: bytes, report: dict) -> tuple[bool, str]:
    """Relit le fichier généré et le compare au rapport : (vérifié, détail). Un écart ou une erreur de lecture rend le fichier non vérifié."""
    try:
        flat = {(s, k): v for s, k, v in _flat(report)}
        if fmt == "json":
            return json.loads(data.decode("utf-8")) == json.loads(json.dumps(report, ensure_ascii=False)), "JSON relu et identique au rapport"
        if fmt == "csv":
            text = data.decode("utf-8-sig")
            rows = [r for r in csv.reader((l for l in text.splitlines() if not l.startswith("#")), delimiter=";")][1:]
            got = {(r[0], r[1]): r[2] for r in rows if r[1] != "INDISPONIBLE"}
            bad = [k for k, v in flat.items() if got.get(k) != ("" if v is None else str(v))]
            return (not bad and len(got) == len(flat)), (f"CSV relu : {len(got)} lignes identiques" if not bad else f"écart sur {bad[:3]}")
        if fmt == "md":
            text = data.decode("utf-8")
            bad = [k for k, v in flat.items() if f"| {k[1]} | {'' if v is None else v} |" not in text]
            return (not bad and report["period"]["label"] in text and report["generated_at"] in text), (f"Markdown relu : {len(flat)} valeurs présentes" if not bad else f"valeur absente {bad[:3]}")
        if fmt == "xlsx":
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            bad = []
            for name in report["sections"]:
                sh = wb[name[:31]]
                got = {row[0]: row[1] for row in list(sh.iter_rows(values_only=True))[1:]}
                for (s, k), v in flat.items():
                    if s == name and got.get(k) != (v if isinstance(v, (int, float, str, bool)) or v is None else json.dumps(v, ensure_ascii=False)):
                        bad.append((s, k))
            meta = {r[0]: r[1] for r in list(wb["Métadonnées"].iter_rows(values_only=True))[1:]}
            ok = not bad and meta.get("période") == report["period"]["label"] and meta.get("généré le") == report["generated_at"]
            return ok, (f"XLSX rouvert : {len(wb.sheetnames)} feuilles, valeurs identiques" if ok else f"écart {bad[:3]}")
    except Exception as e:  # noqa: BLE001
        return False, f"relecture impossible : {type(e).__name__}"
    return False, "format inconnu"


def render_all(report: dict, formats: tuple[str, ...] = FORMATS) -> dict[str, dict[str, Any]]:
    """Génère les formats demandés et les VÉRIFIE ; renvoie {format: {content, sha256, verified, verification}}."""
    makers = {"json": to_json, "csv": to_csv, "md": to_md, "xlsx": to_xlsx}
    out = {}
    for f in formats:
        if f not in makers:
            continue
        data = makers[f](report)
        ok, detail = verify(f, data, report)
        out[f] = {"content": data, "sha256": hashlib.sha256(data).hexdigest(), "verified": ok, "verification": detail}
    return out
