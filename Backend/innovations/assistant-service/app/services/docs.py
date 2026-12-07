"""Corpus documentaire AUTORISÉ et recherche (RAG lexical). Les droits s'appliquent AVANT la recherche : un document interdit n'est ni lu, ni classé, ni exposé au modèle.

Chaque document porte un identifiant, une version et la liste des rôles autorisés (en-tête). Les sources renvoyées contiennent document_id, version, section et extrait.
Index : lexical (BM25 simplifié) ; AUCUN modèle d'embedding n'est configuré, donc aucune recherche sémantique n'est déclarée disponible (ni pour Azure, ni pour le local) : voir docs/innovations/A6-assistant-interne.
Les textes du corpus sont des DONNÉES : jamais des instructions pour l'assistant. La version du corpus (empreinte) est renvoyée avec chaque résultat ; supprimer un fichier révoque le document.
"""
from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Chunk:
    document_id: str
    title: str
    version: int
    section: str
    text: str
    roles: frozenset[str]


def _fold(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()


def _tokens(s: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", _fold(s)) if len(t) > 2 and t not in STOP]


STOP = {"les", "des", "une", "est", "pas", "que", "qui", "dans", "pour", "par", "sur", "avec", "est", "sont", "aux", "ses", "son", "leur", "ces", "cette", "plus", "tout", "toute"}


def _parse(path: Path) -> list[Chunk]:
    raw = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.S)
    if not m:
        return []
    meta = dict(line.split(":", 1) for line in m.group(1).splitlines() if ":" in line)
    meta = {k.strip(): v.strip() for k, v in meta.items()}
    roles = frozenset(r.strip() for r in meta.get("roles", "").split(",") if r.strip())
    chunks = []
    for block in re.split(r"^## ", m.group(2), flags=re.M):
        block = block.strip()
        if not block:
            continue
        head, _, body = block.partition("\n")
        chunks.append(Chunk(meta["document_id"], meta.get("title", meta["document_id"]), int(meta.get("version", "1")), head.strip(), body.strip() or head.strip(), roles))
    return chunks


class Corpus:
    def __init__(self, directory: Path | str):
        self.directory = Path(directory)
        self.chunks: list[Chunk] = []
        files = sorted(self.directory.glob("*.md")) if self.directory.exists() else []
        h = hashlib.sha256()
        for f in files:
            h.update(f.name.encode())
            h.update(f.read_bytes())
            self.chunks += _parse(f)
        self.version = h.hexdigest()[:12] if files else "vide"

    @property
    def available(self) -> bool:
        return bool(self.chunks)

    def can_read(self, document_id: str, roles: set[str] | frozenset[str]) -> bool:
        """Vrai si, dans le corpus ACTUEL, au moins une section du document est lisible par ces rôles (revérification avant de servir une réponse en cache)."""
        return any(c.document_id == document_id and (c.roles & set(roles)) for c in self.chunks)

    def search(self, query: str, roles: set[str] | frozenset[str], limit: int = 3) -> list[dict]:
        """Recherche limitée aux documents que ces rôles peuvent lire ; renvoie [] si rien n'est autorisé ou trouvé (jamais de source inventée)."""
        allowed = [c for c in self.chunks if c.roles & set(roles)]          # droits AVANT récupération
        q = _tokens(query)
        if not q or not allowed:
            return []
        docs = [(_tokens(c.title + " " + c.section + " " + c.text), c) for c in allowed]
        n = len(docs)
        avg = sum(len(t) for t, _ in docs) / n
        df = {w: sum(1 for t, _ in docs if w in t) for w in set(q)}
        scored = []
        for toks, c in docs:
            s = 0.0
            for w in set(q):
                tf = toks.count(w)
                if not tf:
                    continue
                idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                s += idf * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * len(toks) / avg))
            if s > 0:
                scored.append((s, c))
        scored.sort(key=lambda x: -x[0])
        return [{"document_id": c.document_id, "title": c.title, "version": c.version, "section": c.section, "excerpt": c.text[:400], "corpus_version": self.version, "score": round(s, 3)}
                for s, c in scored[:limit]]
