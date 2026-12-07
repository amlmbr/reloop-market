"""Récupère les photographies retenues sur Wikimedia Commons (licence lue par l'API), écrit le manifest et fabrique les variantes optimisées.

    .venv/Scripts/python scripts/photos_build.py            # télécharge (si absent), vérifie la licence, écrit docs/assets/photo-manifest.csv, génère les variantes
    .venv/Scripts/python scripts/photos_build.py --offline  # régénère seulement les variantes depuis docs/assets/photos/original/

Sorties : docs/assets/photos/original/<asset_id>.jpg (copie locale 2000 px, sans retouche), docs/assets/photo-manifest.csv, et pour chaque application
(`Frontend/apps/customer/public/photos`, `Frontend/apps/admin/public/photos`) : <asset_id>-<largeur>.{avif,webp,jpg} + <asset_id>.json (dimensions, ratio).
RÈGLES : aucune retouche ni suppression de filigrane ; le recadrage n'est jamais appliqué (le ratio natif est conservé, l'affichage utilise `contain`) ;
une photo d'une FAMILLE n'est jamais présentée comme la pièce vendue (representation = family) ; les licences à partage dans les mêmes conditions (CC BY-SA)
imposent l'attribution et le même régime pour la photo adaptée (redimensionnée), pas pour l'application."""
import argparse
import csv
import html
import io
import json
import re
import ssl
import sys
from datetime import datetime, timezone
from pathlib import Path

import certifi
import httpx
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "ReLoopMarketResearch/1.0 (educational project; low-volume manual research; see https://commons.wikimedia.org/wiki/Commons:Reuse_of_content_outside_Wikimedia)"}
ORIG = ROOT / "docs" / "assets" / "photos" / "original"
MANIFEST = ROOT / "docs" / "assets" / "photo-manifest.csv"
OUTS = [ROOT / "Frontend" / "apps" / "customer" / "public" / "photos", ROOT / "Frontend" / "apps" / "admin" / "public" / "photos"]
WIDTHS = (480, 960, 1600)

# asset_id, titre du fichier Commons, famille de pièces représentée (clé), texte alternatif français
ASSETS = [
    ("RL-PH-01", "File:Pitot tube (Kollsman AN5816-2).jpg", "sensor-aeronautics-pitot", "Tube de Pitot Kollsman AN5816-2 exposé au musée : sonde de pression d'un avion (photo d'une pièce de la famille « capteurs de vitesse et de pression », pas la référence vendue)"),
    ("RL-PH-02", "File:Lambda sond till volvo240 etc.jpg", "sensor-automotive-lambda", "Sonde lambda d'automobile avec son câble et son connecteur (photo d'une pièce de la famille « capteurs de moteur », pas la référence vendue)"),
    ("RL-PH-03", "File:Gearmotors.jpg", "motor-automotive-gearmotor", "Motoréducteurs, dont un moteur d'essuie-glace à vis sans fin (photo de la famille « moteurs d'accessoires », pas la référence vendue)"),
    ("RL-PH-04", "File:Detailed view of a cutaway electric motor showing internal parts and design.jpg", "motor-electric-cutaway", "Moteur électrique en coupe montrant rotor, stator et bobinages (photo de la famille « moteurs électriques », pas la référence vendue)"),
    ("RL-PH-05", "File:CIR Connector.jpg", "accessory-circular-connector", "Connecteur circulaire multibroches ITT Cannon, contacts dorés (photo de la famille « connecteurs », pas la référence vendue)"),
    ("RL-PH-06", "File:Audi electric motor control, Paris Motor Show 2018, Paris (1Y7A1113).jpg", "board-automotive-control-unit", "Unité de commande moteur Audi e-tron en coupe, électronique de puissance visible (photo de la famille « calculateurs », pas la référence vendue)"),
    ("RL-PH-07", "File:Wikitrip to MAI museum 2016-02-02 079.JPG", "board-aeronautics-flight-computer", "Carte de calculateur embarqué de la sonde spatiale Phobos (URSS, 1985), musée de l'Institut d'aviation de Moscou (photo de la famille « calculateurs embarqués », pas la référence vendue)"),
    ("RL-PH-08", "File:Gwynnes centrifugal pump Brede Waterworks.jpg", "pump-industrial-centrifugal", "Pompe centrifuge Gwynnes d'une station de pompage, carter et boulonnerie visibles (photo de la famille « pompes », pas la référence vendue)"),
    ("RL-PH-09", "File:Lens-ring-gaskets-01.jpg", "accessory-hp-gasket", "Joints à lentille en métal pour hautes pressions, trois tailles (photo de la famille « joints haute pression », pas la référence vendue)"),
    ("RL-PH-10", "File:Brain of the B-1 120509-F-YG608-003.jpg", "editorial-aeronautics-maintenance", "Deux techniciens de l'armée de l'air américaine remettent en état une unité d'avionique d'un bombardier B-1 (photo éditoriale de maintenance aéronautique)"),
]


def strip(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def client() -> httpx.Client:
    ctx = ssl.create_default_context(cafile=certifi.where())
    ctx.load_verify_locations(str(ROOT / "Backend" / "services" / "corporate-ca.pem"))
    return httpx.Client(verify=ctx, timeout=90, headers=UA, follow_redirects=True)


def fetch_all() -> list[dict]:
    ORIG.mkdir(parents=True, exist_ok=True)
    cli = client()
    rows = []
    for aid, title, family, alt in ASSETS:
        r = cli.get(API, params={"action": "query", "titles": title, "prop": "imageinfo", "iiprop": "url|size|extmetadata|mime", "iiurlwidth": 2000, "format": "json"}).json()
        page = next(iter(r["query"]["pages"].values()))
        ii = page["imageinfo"][0]
        md = ii["extmetadata"]
        lic = strip(md.get("LicenseShortName", {}).get("value", ""))
        if not re.match(r"^(CC0|Public domain|CC BY(-SA)? )", lic, re.I):
            raise SystemExit(f"{aid} : licence non permissive ({lic}) : refus")
        local = ORIG / f"{aid}.jpg"
        if not local.exists():
            data = cli.get(ii.get("thumburl") or ii["url"]).content
            Image.open(io.BytesIO(data)).convert("RGB").save(local, quality=92)
        w, h = Image.open(local).size
        artist = strip(md.get("Artist", {}).get("value", "")) or "auteur non précisé sur la page"
        artist = re.sub(r"\s*\([^)]*\)", "", artist).strip() or artist   # retire les parenthèses (identifiants de compte, adresses e-mail) : le crédit porte le nom de l'auteur seulement
        credit = f"{artist} — {lic} — via Wikimedia Commons" if not lic.lower().startswith(("cc0", "public domain")) else f"{artist} — {lic} (aucune attribution requise ; crédit conservé) — via Wikimedia Commons"
        rows.append({"asset_id": aid, "product_id": family, "instance_id": "", "representation": "family" if not family.startswith("editorial") else "editorial",
                     "source_url": ii["descriptionurl"], "creator": artist, "license_or_permission": lic + (f" ({strip(md.get('LicenseUrl', {}).get('value', ''))})" if md.get("LicenseUrl") else ""),
                     "required_credit": credit, "retrieved_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "local_path": local.relative_to(ROOT).as_posix(), "width": w, "height": h, "alt_text": alt})
        print(f"{aid} {lic:<14} {w}x{h} {title}")
    with MANIFEST.open("w", encoding="utf-8", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=["asset_id", "product_id", "instance_id", "representation", "source_url", "creator", "license_or_permission", "required_credit", "retrieved_at", "local_path", "width", "height", "alt_text"])
        wr.writeheader()
        wr.writerows(rows)
    return rows


def build_variants() -> None:
    try:
        have_avif = "AVIF" in Image.registered_extensions().values() or Image.features.check("avif")
    except Exception:  # noqa: BLE001
        have_avif = False
    for out in OUTS:
        out.mkdir(parents=True, exist_ok=True)
    for aid, *_ in ASSETS:
        im = Image.open(ORIG / f"{aid}.jpg").convert("RGB")
        w0, h0 = im.size
        for out in OUTS:
            (out / f"{aid}.json").write_text(json.dumps({"assetId": aid, "width": w0, "height": h0, "ratio": round(w0 / h0, 4), "widths": [w for w in WIDTHS if w < w0] + [min(w0, WIDTHS[-1])]}), encoding="utf-8")
        for w in sorted({min(w, w0) for w in WIDTHS}):
            v = im.resize((w, round(h0 * w / w0)), Image.LANCZOS) if w < w0 else im
            for out in OUTS:
                v.save(out / f"{aid}-{w}.jpg", quality=82, optimize=True, progressive=True)
                v.save(out / f"{aid}-{w}.webp", quality=80, method=5)
                if have_avif:
                    v.save(out / f"{aid}-{w}.avif", quality=55)
    print("variantes écrites ; AVIF :", "oui" if have_avif else "non (WebP + JPEG)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args()
    if not a.offline:
        fetch_all()
    build_variants()


if __name__ == "__main__":
    sys.exit(main())
