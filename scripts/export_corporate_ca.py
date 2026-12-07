#!/usr/bin/env python3
"""Exporte du magasin de certificats Windows l'autorité racine d'un intermédiaire TLS (antivirus, proxy d'entreprise) vers un fichier PEM.

Pourquoi : les conteneurs ne font pas confiance à cette autorité, donc Maven, pip ou npm y échouent avec « PKIX path building failed » /
« CERTIFICATE_VERIFY_FAILED ». Le PEM est copié à côté des Dockerfile concernés (jamais versionné : `corporate-ca*.pem` est dans .gitignore).

    python scripts/export_corporate_ca.py --match "Avast Web/Mail Shield Root"                 # écrit Backend/services/corporate-ca.pem
    python scripts/export_corporate_ca.py --match "MonProxy" --out Backend/innovations/repairs-service/corporate-ca.pem

Seuls les certificats dont le sujet contient --match sont exportés (jamais tout le magasin). Windows uniquement.
"""
from __future__ import annotations

import argparse
import base64
import ssl
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--match", required=True, help="texte à trouver dans le certificat (par exemple le nom de l'autorité)")
    ap.add_argument("--out", default="Backend/services/corporate-ca.pem", help="fichier PEM de sortie (relatif à la racine du dépôt)")
    a = ap.parse_args()
    if not hasattr(ssl, "enum_certificates"):
        print("[ca] disponible sous Windows seulement (ssl.enum_certificates).")
        return 2
    needle = a.match.encode()
    found: list[bytes] = []
    for store in ("ROOT", "CA"):
        for der, _enc, _trust in ssl.enum_certificates(store):
            if needle in der and der not in found:
                found.append(der)
    if not found:
        print(f"[ca] aucun certificat contenant « {a.match} » dans les magasins ROOT et CA.")
        return 1
    pem = ""
    for der in found:
        b64 = base64.b64encode(der).decode()
        pem += "-----BEGIN CERTIFICATE-----\n" + "\n".join(b64[i:i + 64] for i in range(0, len(b64), 64)) + "\n-----END CERTIFICATE-----\n"
    out = ROOT / a.out
    out.write_text(pem, encoding="ascii")
    print(f"[ca] {len(found)} certificat(s) écrit(s) dans {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
