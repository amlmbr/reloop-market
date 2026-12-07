"""Recherche de photographies réutilisables sur Wikimedia Commons, AVEC leur licence lue par l'API (jamais déduite d'un résultat d'image).

    .venv/Scripts/python scripts/commons_probe.py "requête 1" "requête 2" ... --out D:/Temp/commons --per 6

Pour chaque requête : les fichiers (espace de noms File:) classés par pertinence, la licence courte (`LicenseShortName`), l'auteur (`Artist`), l'URL de la page,
les dimensions et une vignette ; seules les licences permissives (CC0, domaine public, CC BY, CC BY-SA) et les images d'au moins 1000 px de large sont retenues.
Une planche numérotée par requête est écrite dans le dossier de sortie pour un examen VISUEL (forme, connecteurs, marquages) avant tout choix.
Aucune image n'est intégrée par ce script : le choix et la vérification restent manuels (docs/assets/photo-manifest.csv)."""
import argparse
import html
import io
import json
import re
import ssl
import sys
from pathlib import Path

import httpx
from PIL import Image, ImageDraw

API = "https://commons.wikimedia.org/w/api.php"
CA = str(Path(__file__).resolve().parents[1] / "Backend" / "services" / "corporate-ca.pem")
OK_LICENSE = re.compile(r"^(CC0|Public domain|PD|CC BY(-SA)? [0-9.]+|CC BY(-SA)?( [0-9.]+)?)", re.I)
HEADERS = {"User-Agent": "ReLoopMarketResearch/1.0 (educational project; low-volume manual research; see https://commons.wikimedia.org/wiki/Commons:Reuse_of_content_outside_Wikimedia)"}


def strip(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("queries", nargs="+")
    ap.add_argument("--out", default="commons")
    ap.add_argument("--per", type=int, default=6)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    import certifi
    ctx = ssl.create_default_context(cafile=certifi.where())   # autorités publiques, ET celle de l'intermédiaire TLS d'entreprise quand il intercepte la connexion
    ctx.load_verify_locations(CA)
    ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT   # l'autorité racine d'entreprise (Avast) ne satisfait pas le mode strict d'OpenSSL 3.x
    cli = httpx.Client(verify=ctx, timeout=40, headers=HEADERS, follow_redirects=True)
    allres = {}
    for qi, q in enumerate(a.queries):
        r = cli.get(API, params={"action": "query", "generator": "search", "gsrsearch": q, "gsrnamespace": 6, "gsrlimit": 30, "prop": "imageinfo",
                                 "iiprop": "url|size|extmetadata|mime", "iiurlwidth": 420, "format": "json"}).json()
        pages = sorted(r.get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
        cands = []
        for p in pages:
            ii = (p.get("imageinfo") or [{}])[0]
            md = ii.get("extmetadata", {})
            lic = strip(md.get("LicenseShortName", {}).get("value", ""))
            if ii.get("mime", "") not in ("image/jpeg", "image/png", "image/webp") or ii.get("width", 0) < 1000 or not OK_LICENSE.match(lic):
                continue
            cands.append({"title": p["title"], "page": ii.get("descriptionurl"), "url": ii.get("url"), "thumb": ii.get("thumburl"), "w": ii.get("width"), "h": ii.get("height"),
                          "license": lic, "license_url": strip(md.get("LicenseUrl", {}).get("value", "")), "artist": strip(md.get("Artist", {}).get("value", ""))[:80],
                          "credit": strip(md.get("Credit", {}).get("value", ""))[:80], "desc": strip(md.get("ImageDescription", {}).get("value", ""))[:110]})
            if len(cands) >= a.per:
                break
        allres[q] = cands
        tiles = []
        for i, c in enumerate(cands):
            try:
                im = Image.open(io.BytesIO(cli.get(c["thumb"]).content)).convert("RGB")
            except Exception as e:  # noqa: BLE001
                print("  vignette illisible", c["title"], e)
                continue
            im.thumbnail((300, 225))
            t = Image.new("RGB", (300, 250), "white")
            t.paste(im, (0, 0))
            ImageDraw.Draw(t).text((4, 230), f"{qi}.{i} {c['license']}", fill="black")
            tiles.append(t)
        if tiles:
            cols = 3
            rows = (len(tiles) + cols - 1) // cols
            sheet = Image.new("RGB", (cols * 300, rows * 250), "white")
            for i, t in enumerate(tiles):
                sheet.paste(t, ((i % cols) * 300, (i // cols) * 250))
            sheet.save(out / f"q{qi}.jpg", quality=80)
        print(f"[{qi}] {q} : {len(cands)} candidat(s)")
        for i, c in enumerate(cands):
            print(f"   {qi}.{i} {c['license']:<12} {c['w']}x{c['h']}  {c['title'][:70]} | {c['artist'][:30]} | {c['desc'][:70]}")
    (out / "candidates.json").write_text(json.dumps(allres, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
