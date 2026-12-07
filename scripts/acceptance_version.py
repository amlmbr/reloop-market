"""Relève la version réellement testée : images Docker (id, date de construction), empreinte des sources des services Python comparée à celles des conteneurs,
date de la dernière modification des sources Java (comparée à la construction des images), modèle Ollama, versions d'outils. Aucune donnée secrète.
Sortie : docs/evidence/innovations-acceptance/version.json — usage : .venv/Scripts/python scripts/acceptance_version.py"""
import hashlib, json, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "evidence" / "innovations-acceptance" / "version.json"


def sh(*a, **k):
    return subprocess.run(a, capture_output=True, text=True, cwd=ROOT, timeout=120, **k).stdout.strip()


def tree_hash(d: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(d.rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        h.update(p.relative_to(d).as_posix().encode()); h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()[:16]


def container_hash(svc: str) -> str:
    out = sh("docker", "compose", "exec", "-T", svc, "sh", "-c", "cd /srv/app 2>/dev/null || cd /app; find . -name '*.py' -not -path '*/__pycache__/*' | sort | xargs sha256sum")
    h = hashlib.sha256()
    for line in sorted(out.splitlines(), key=lambda l: l.split()[-1]):
        digest, name = line.split()[0], line.split()[-1].lstrip("*").removeprefix("./")
        h.update(name.encode()); h.update(bytes.fromhex(digest))
    return h.hexdigest()[:16]


imgs = {}
for s in ("api-gateway", "orders-service", "stock-service", "payment-service", "catalog-service", "insights-service", "repairs-service", "assistant-service", "spark-streaming"):
    tag = "reloop-spark-streaming:4.0.5" if s == "spark-streaming" else f"reloop-{s}:dev"
    imgs[s] = dict(zip(("id", "built"), sh("docker", "image", "inspect", tag, "--format", "{{.Id}} {{.Created}}").split(" ", 1)))
py = {}
for s in ("repairs-service", "assistant-service", "insights-service", "catalog-service"):
    d = ROOT / "Backend" / ("innovations" if s in ("repairs-service", "assistant-service") else "services") / s / "app"
    py[s] = {"source_tree": tree_hash(d), "container_tree": container_hash(s)}
    py[s]["identique"] = py[s]["source_tree"] == py[s]["container_tree"]
java_latest = max((p.stat().st_mtime for p in (ROOT / "Backend" / "services").rglob("*") if p.is_file() and "src" in p.parts and p.suffix in {".java", ".sql", ".yml", ".properties"}), default=0)
doc = {
    "relevé_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    "depot_git": "aucun dépôt Git (pas de commit à citer) : la version est identifiée par les images, les empreintes de sources et les dates",
    "images": imgs, "services_python": py,
    "java_dernière_modification_des_sources": datetime.fromtimestamp(java_latest, timezone.utc).isoformat(timespec="seconds"),
    "java_sources_plus_anciennes_que_les_images": all(java_latest < datetime.fromisoformat(i["built"].replace("Z", "+00:00")).timestamp() for k, i in imgs.items() if k in ("api-gateway", "orders-service", "stock-service", "payment-service")),
    "conteneurs": sh("docker", "compose", "ps", "--format", "{{.Service}}={{.Status}}").splitlines(),
    "docker_server": sh("docker", "version", "--format", "{{.Server.Version}}"),
    "python": sys.version.split()[0], "node": sh("node", "--version"),
    "ollama_modele": json.loads(sh("curl", "-s", "http://localhost:11434/api/tags")).get("models", [{}])[0].get("digest", "?")[:16],
    "applications_web": {a: datetime.fromtimestamp((ROOT / "Frontend" / "apps" / a / "dist" / "index.html").stat().st_mtime, timezone.utc).isoformat(timespec="seconds") for a in ("customer", "admin") if (ROOT / "Frontend" / "apps" / a / "dist" / "index.html").exists()},
}
OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({k: doc[k] for k in ("services_python", "java_sources_plus_anciennes_que_les_images", "applications_web")}, ensure_ascii=False, indent=1))
