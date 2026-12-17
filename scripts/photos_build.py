"""Récupère les photographies retenues sur Wikimedia Commons (licence lue par l'API ; exceptions listées dans EXTERNAL), écrit le manifest et fabrique les variantes optimisées.

    .venv/Scripts/python scripts/photos_build.py            # télécharge (si absent), vérifie la licence, écrit docs/assets/photo-manifest.csv, génère les variantes
    .venv/Scripts/python scripts/photos_build.py --offline  # régénère seulement les variantes depuis docs/assets/photos/original/

Sorties : docs/assets/photos/original/<asset_id>.jpg (copie locale de 1600 px au plus pour les ajouts de 2026-12, 2000 px pour les dix premières, sans retouche), docs/assets/photo-manifest.csv, et pour chaque application
(`Frontend/apps/customer/public/photos`, `Frontend/apps/admin/public/photos`) : <asset_id>-<largeur>.jpg (les dix premières ont aussi avif/webp, non chargés) + <asset_id>.json (dimensions, ratio).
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
import time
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
    ("RL-PH-11", "File:ABS Sensor VAG IMG 0562.JPG", "sensor-automotive-wheel-speed", "Deux capteurs de vitesse de roue ABS d'automobile avec leur connecteur (photo illustrative, pas la référence vendue)"),
    ("RL-PH-12", "File:DTPMS direct Tire-pressure monitoring system sensors.jpg", "sensor-automotive-tpms", "Capteur de pression des pneus (TPMS) présenté sur un support de démonstration (photo illustrative, pas la référence vendue)"),
    ("RL-PH-13", "File:Philips HD8823 - water pump Ulka EP5GW-5029.jpg", "pump-coffee-vibratory", "Pompe vibratoire Ulka EP5GW démontée d'une machine à café (photo illustrative, pas la référence vendue)"),
    ("RL-PH-14", "File:Oil Pump from Toyota Coaster Bus.JPG", "pump-automotive-oil", "Pompe à huile à engrenages intérieurs d'un moteur Toyota, couvercle ouvert (photo illustrative, pas la référence vendue)"),
    ("RL-PH-15", "File:Oring gr.jpg", "accessory-o-ring", "Assortiment de joints toriques d'étanchéité de plusieurs diamètres (photo illustrative, pas la référence vendue)"),
    ("RL-PH-16", "File:Pepperl+Fuchs inductive proximity switch 3RG4113-3AG33-PF.jpg", "sensor-inductive-proximity", "Détecteur de proximité inductif cylindrique Pepperl+Fuchs (photo illustrative, pas la référence vendue)"),
    ("RL-PH-17", "File:Float switches.jpg", "sensor-float-level", "Petit interrupteur à flotteur de détection de niveau, avec ses fils (photo illustrative, pas la référence vendue)"),
    ("RL-PH-18", "File:Philips HD8823 - flow meter 932-9521-B-5038.jpg", "sensor-coffee-flow", "Débitmètre démonté d'une machine à café (photo illustrative, pas la référence vendue)"),
    ("RL-PH-19", "File:ThermocoupleProbe.jpg", "sensor-temperature-probe", "Sonde de température à thermocouple avec sa tige et sa poignée (photo illustrative, pas la référence vendue)"),
    ("RL-PH-20", "File:Digital Pressure Sensor.jpg", "sensor-pressure-board", "Capteur de pression à souder sur carte électronique, avec son piquage (photo illustrative, pas la référence vendue)"),
    ("RL-PH-21", "File:GAS COOLED THERMOCOUPLE PROBE - NARA - 17418595.jpg", "sensor-aeronautics-thermocouple", "Sonde à thermocouples refroidie par gaz pour essais de réacteur (archive NASA) (photo illustrative, pas la référence vendue)"),
    ("RL-PH-22", "File:Philips HD8823 - board 1-4696.jpg", "board-coffee-control", "Carte de commande d'une machine à café Philips démontée (photo illustrative, pas la référence vendue)"),
    ("RL-PH-23", "File:Springlane Mila Mini - board 1-3742.jpg", "board-appliance-power", "Carte de puissance d'un appareil électroménager, avec dissipateur et composants de commutation (photo illustrative, pas la référence vendue)"),
    ("RL-PH-24", "File:24V3A and 24V9A AC-DC SMPS boards 02(DXO).jpg", "board-power-supply", "Deux cartes d'alimentation à découpage 24 V (photo illustrative, pas la référence vendue)"),
    ("RL-PH-25", "File:Philips HD8823 - board 2-3924.jpg", "board-coffee-display", "Carte de façade d'une machine à café : voyants et boutons (photo illustrative, pas la référence vendue)"),
    ("RL-PH-26", "File:Pompe palettes.jpg", "pump-rotary-vane", "Pompe rotative à palettes ouverte montrant le rotor (photo illustrative, pas la référence vendue)"),
    ("RL-PH-27", "File:Peristaltic pump.jpg", "pump-peristaltic-dosing", "Petite pompe doseuse péristaltique sur panneau, avec débitmètre (photo illustrative, pas la référence vendue)"),
    ("RL-PH-28", "File:Wilo Yonos PICO circulator pump.jpg", "pump-circulator", "Pompe de circulation Wilo Yonos PICO installée sur une tuyauterie (photo illustrative, pas la référence vendue)"),
    ("RL-PH-29", "File:Philips HD8823 - grinder with motor Philips Cod42194405481-3933.jpg", "motor-coffee-grinder", "Broyeur à café démonté avec son moteur électrique (photo illustrative, pas la référence vendue)"),
    ("RL-PH-30", "File:Bauer Bosch VCC 836 - drive unit - Matsushita VRD0026-41321.jpg", "motor-small-dc", "Petit moteur électrique à courant continu démonté d'un appareil (photo illustrative, pas la référence vendue)"),
    ("RL-PH-31", "File:Hughes H-4 Hercules Interior Hydraulic pumps EASM 4Feb2010 (14591080835).jpg", "pump-aeronautics-hydraulic", "Pompes hydrauliques à bord de l'avion Hughes H-4 Hercules (photo illustrative, pas la référence vendue)"),
    ("RL-PH-32", "File:Nv82fuelhighpreassure.jpg", "pump-aeronautics-fuel", "Pompe d'injection de carburant haute pression d'un moteur d'avion ASh-82, exposée au musée (photo illustrative, pas la référence vendue)"),
    ("RL-PH-33", "File:Fitok Tube Fittings.jpg", "accessory-tube-fitting", "Raccord de tube inox en vue éclatée : écrou, bagues et corps (photo illustrative, pas la référence vendue)"),
    ("RL-PH-34", "flickr:54553064876", "accessory-hydraulic-hose", "Flexibles hydrauliques et leurs raccords sur une machine (photo illustrative, pas la référence vendue)"),
]

# Images hors Wikimedia Commons : métadonnées relevées sur la page d'origine (licence vérifiée à la main le 2026-12-17).
EXTERNAL = {"flickr:54553064876": {"url": "https://live.staticflickr.com/65535/54553064876_7d3be0fd4b_b.jpg", "page": "https://www.flickr.com/photos/202846129@N03/54553064876",
                                   "creator": "Nenad Stojkovic", "license": "CC BY 2.0", "license_url": "https://creativecommons.org/licenses/by/2.0/", "site": "Flickr"}}


def strip(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def client() -> httpx.Client:
    ctx = ssl.create_default_context(cafile=certifi.where())
    ctx.load_verify_locations(str(ROOT / "Backend" / "services" / "corporate-ca.pem"))
    return httpx.Client(verify=ctx, timeout=90, headers=UA, follow_redirects=True)


def save_original(response: httpx.Response, local: Path) -> None:
    """Copie locale : au plus 1600 px de large (la plus grande variante affichée), sans recadrage ni retouche."""
    response.raise_for_status()
    im = Image.open(io.BytesIO(response.content)).convert("RGB")
    if im.width > WIDTHS[-1]:
        im = im.resize((WIDTHS[-1], round(im.height * WIDTHS[-1] / im.width)), Image.LANCZOS)
    im.save(local, quality=90)


def fetch_all() -> list[dict]:
    ORIG.mkdir(parents=True, exist_ok=True)
    cli = client()
    rows = []
    previous = {}
    if MANIFEST.exists():
        with MANIFEST.open(encoding="utf-8", newline="") as f:
            previous = {r["asset_id"]: r for r in csv.DictReader(f)}
    for aid, title, family, alt in ASSETS:
        local = ORIG / f"{aid}.jpg"
        if aid in previous and local.exists():          # déjà récupérée : la ligne (licence, auteur, date de récupération) est conservée, sans nouvelle requête
            rows.append({**previous[aid], "product_id": family, "alt_text": alt})
            continue
        time.sleep(3)                                    # politique Wikimedia : une requête à la fois, faible débit
        if title in EXTERNAL:
            e = EXTERNAL[title]
            save_original(cli.get(e["url"]), local)
            w, h = Image.open(local).size
            rows.append({"asset_id": aid, "product_id": family, "instance_id": "", "representation": "family", "source_url": e["page"], "creator": e["creator"],
                         "license_or_permission": f"{e['license']} ({e['license_url']})", "required_credit": f"{e['creator']} — {e['license']} — via {e['site']}",
                         "retrieved_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "local_path": local.relative_to(ROOT).as_posix(), "width": w, "height": h, "alt_text": alt})
            print(f"{aid} {e['license']:<14} {w}x{h} {title}")
            continue
        r = cli.get(API, params={"action": "query", "titles": title, "prop": "imageinfo", "iiprop": "url|size|extmetadata|mime", "iiurlwidth": 1920, "format": "json"}).json()
        page = next(iter(r["query"]["pages"].values()))
        ii = page["imageinfo"][0]
        md = ii["extmetadata"]
        lic = strip(md.get("LicenseShortName", {}).get("value", ""))
        if not re.match(r"^(CC0|Public domain|CC BY(-SA)? )", lic, re.I):
            raise SystemExit(f"{aid} : licence non permissive ({lic}) : refus")
        if not local.exists():
            save_original(cli.get(ii.get("thumburl") or ii["url"]), local)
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
    for out in OUTS:
        out.mkdir(parents=True, exist_ok=True)
    for aid, *_ in ASSETS:
        im = Image.open(ORIG / f"{aid}.jpg").convert("RGB")
        w0, h0 = im.size
        widths = sorted({min(w, w0) for w in WIDTHS})
        if all((out / f"{aid}-{w}.jpg").exists() for out in OUTS for w in widths):
            continue                                     # variantes déjà fabriquées : rien à réécrire
        for out in OUTS:
            (out / f"{aid}.json").write_text(json.dumps({"assetId": aid, "width": w0, "height": h0, "ratio": round(w0 / h0, 4), "widths": [w for w in WIDTHS if w < w0] + [min(w0, WIDTHS[-1])]}), encoding="utf-8")
        for w in widths:
            v = im.resize((w, round(h0 * w / w0)), Image.LANCZOS) if w < w0 else im
            for out in OUTS:
                v.save(out / f"{aid}-{w}.jpg", quality=82, optimize=True, progressive=True)
    print("variantes JPEG à jour (seul format chargé par les applications)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args()
    if not a.offline:
        fetch_all()
    build_variants()


if __name__ == "__main__":
    sys.exit(main())
