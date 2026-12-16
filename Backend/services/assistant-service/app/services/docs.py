"""Corpus documentaire AUTORISÉ et recherche (RAG). Les droits s'appliquent AVANT le classement : un document interdit n'est ni classé, ni renvoyé, ni exposé au modèle.

Chaque document porte un identifiant, une version et la liste des rôles autorisés (en-tête). Les sources renvoyées contiennent document_id, version, section et extrait.
Deux index : lexical (BM25 simplifié), toujours disponible ; sémantique (embeddings d'un modèle local servi par Ollama) quand il est configuré. Si le modèle
d'embedding ne répond pas, la recherche se replie sur les mots-clés et le résultat le dit (`retrieval`) : rien n'est présenté comme sémantique sans l'être.
Les textes du corpus sont des DONNÉES : jamais des instructions pour l'assistant. La version du corpus (empreinte) est renvoyée avec chaque résultat ; supprimer un fichier révoque le document.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path

import httpx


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


STOP = {"les", "des", "une", "est", "pas", "que", "qui", "dans", "pour", "par", "sur", "avec", "est", "sont", "aux", "ses", "son", "leur", "ces", "cette", "plus", "tout", "toute",
        "the", "and", "for", "are", "what", "how", "should", "does", "with", "that", "this", "can", "you", "our", "after"}                      # mots vides anglais (éditions traduites)


# Seuils pour « cette source traite la question ». Sémantique (bge-m3), mesurés le 2026-12-16 sur 11 questions couvertes (score >= 0,645) et 11 hors sujet (<= 0,533).
ANSWER_SIMILARITY = 0.58
ANSWER_COVERAGE = 0.6                      # repli par mots-clés : part des mots porteurs de la question présents dans le passage
_GENERIC = {"que", "quoi", "faire", "fait", "quel", "quelle", "quelles", "quels", "procedure", "consigne", "comment", "apres", "avant", "quand", "lorsque", "cas", "doit", "dois", "devons", "traiter", "gerer", "proceder", "reponds",
            "anglais", "francais", "resume", "resumer", "disent", "dit", "document", "documents", "explique", "summarize", "summary", "tell", "about", "what", "should", "would", "must", "when", "case", "after", "before", "handle", "deal", "process", "proceed", "instructions", "answer", "english", "french"}


def _stems(s: str) -> set[str]:
    return {t[:6] for t in _tokens(s) if t not in _GENERIC}


_NEGATED = re.compile(r"\bnon[- ]([a-z]{5,})")


def _opposite(hit: dict, question: str) -> bool:
    """Le titre du document dit « non X » et la question demande « X » : c'est le cas contraire (contrôle conforme contre contrôle non conforme)."""
    asked = _fold(question)
    return any(re.search(rf"\b{w[:6]}", _NEGATED.sub(" ", asked)) for w in _NEGATED.findall(_fold(f"{hit['title']} {hit['section']}")))


def answers(hit: dict, question: str) -> bool:
    """Vrai si le passage retrouvé est assez proche de la question pour être présenté (sinon on dit qu'on n'a rien trouvé). La similarité ne PROUVE pas qu'il répond : des questions voisines non
    couvertes passent le seuil (voir docs/evidence/recette-interfaces-et-assistants/calibration-seuil). Le titre du document est donc toujours montré."""
    if _opposite(hit, question):
        return False
    if hit.get("retrieval") == "semantique":
        return hit["score"] >= ANSWER_SIMILARITY
    asked = _stems(question)
    return bool(asked) and len(asked & _stems(f"{hit['title']} {hit['section']} {hit['excerpt']}")) / len(asked) >= ANSWER_COVERAGE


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


class OllamaEmbedder:
    """Vecteurs normalisés calculés par un modèle d'embedding local (Ollama, /api/embed)."""

    def __init__(self, url: str, model: str, timeout: float = 60.0):
        self.url, self.model, self.timeout = url.rstrip("/"), model, timeout
        self._http: httpx.AsyncClient | None = None                          # réutilisé : créer un client à chaque question coûte plus que l'embedding

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=self.timeout)
        r = await self._http.post(f"{self.url}/api/embed", json={"model": self.model, "input": texts})
        r.raise_for_status()
        vectors = r.json()["embeddings"]
        if len(vectors) != len(texts):
            raise ValueError("réponse d'embedding incomplète")
        return [[x / (math.sqrt(sum(y * y for y in v)) or 1.0) for x in v] for v in vectors]


class Corpus:
    def __init__(self, directory: Path | str, embedder: OllamaEmbedder | None = None, min_similarity: float = 0.45):
        self.directory = Path(directory)
        self.embedder, self.min_similarity = embedder, min_similarity
        self._vectors: dict[Chunk, list[float]] = {}
        self.chunks: list[Chunk] = []
        files = sorted(self.directory.glob("*.md")) if self.directory.exists() else []
        h = hashlib.sha256()
        for f in files:
            h.update(f.name.encode())
            h.update(f.read_bytes())
            self.chunks += _parse(f)
        # Éditions traduites (corpus/<langue>/) : mêmes document_id. Une traduction ne peut ni ÉLARGIR les droits de l'original ni lui survivre (supprimer le fichier français révoque tout).
        original: dict[str, frozenset[str]] = {}
        for c in self.chunks:
            original[c.document_id] = original.get(c.document_id, frozenset()) | c.roles
        self.translations: dict[str, list[Chunk]] = {}
        for folder in sorted(p for p in self.directory.glob("*") if p.is_dir()) if files else []:
            for f in sorted(folder.glob("*.md")):
                h.update(f"{folder.name}/{f.name}".encode())
                h.update(f.read_bytes())
                self.translations.setdefault(folder.name, []).extend(replace(c, roles=c.roles & original[c.document_id]) for c in _parse(f) if c.document_id in original)
        self.version = h.hexdigest()[:12] if files else "vide"

    @property
    def available(self) -> bool:
        return bool(self.chunks)

    def can_read(self, document_id: str, roles: set[str] | frozenset[str]) -> bool:
        """Vrai si, dans le corpus ACTUEL, au moins une section du document est lisible par ces rôles (revérification avant de servir une réponse en cache)."""
        return any(c.document_id == document_id and (c.roles & set(roles)) for c in self.chunks)

    def edition(self, lang: str) -> list[Chunk]:
        """Sections à lire dans cette langue : la traduction de chaque document quand elle existe, sinon l'original français."""
        translated = self.translations.get(lang)
        if not translated:
            return self.chunks
        ids = {c.document_id for c in translated}
        return translated + [c for c in self.chunks if c.document_id not in ids]

    def sections(self, document_id: str, roles: set[str] | frozenset[str], lang: str = "fr") -> list[dict]:
        """Toutes les sections d'un document, dans l'ordre du document, si ces rôles peuvent le lire (sinon [])."""
        return [self._result(c, 1.0, "document") for c in self.edition(lang) if c.document_id == document_id and (c.roles & set(roles))]

    def _lexical(self, query: str, allowed: list[Chunk]) -> dict[Chunk, float]:
        q = _tokens(query)
        if not q or not allowed:
            return {}
        docs = [(_tokens(c.title + " " + c.section + " " + c.text), c) for c in allowed]
        n = len(docs)
        avg = sum(len(t) for t, _ in docs) / n
        df = {w: sum(1 for t, _ in docs if w in t) for w in set(q)}
        scored = {}
        for toks, c in docs:
            s = 0.0
            for w in set(q):
                tf = toks.count(w)
                if not tf:
                    continue
                idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
                s += idf * (tf * 2.2) / (tf + 1.2 * (0.25 + 0.75 * len(toks) / avg))
            if s > 0:
                scored[c] = s
        return scored

    def _result(self, c: Chunk, score: float, retrieval: str) -> dict:
        return {"document_id": c.document_id, "title": c.title, "version": c.version, "section": c.section, "excerpt": c.text[:700],
                "corpus_version": self.version, "score": round(score, 3), "retrieval": retrieval}

    async def retrieve(self, query: str, roles: set[str] | frozenset[str], limit: int = 3, lang: str = "fr") -> list[dict]:
        """Recherche sémantique, avec un léger bonus pour les mots communs ; [] si rien n'est assez proche (jamais de source inventée)."""
        allowed = [c for c in self.edition(lang) if c.roles & set(roles)]   # droits AVANT classement
        if self.embedder is None or not allowed or not query.strip():
            return self.search(query, roles, limit, lang)
        try:
            missing = [c for c in allowed if c not in self._vectors]
            if missing:
                self._vectors.update(zip(missing, await self.embedder.embed([f"{c.title}. {c.section}. {c.text}" for c in missing])))
            question = (await self.embedder.embed([query]))[0]
        except (httpx.HTTPError, KeyError, ValueError) as e:
            logging.getLogger("reloop.assistant").warning("embeddings indisponibles, recherche par mots-clés : %s", type(e).__name__)
            return self.search(query, roles, limit, lang)
        lexical = self._lexical(query, allowed)
        close = []
        for c in allowed:
            similarity = sum(a * b for a, b in zip(question, self._vectors[c]))
            if similarity >= self.min_similarity:
                close.append((similarity + 0.1 * lexical.get(c, 0.0) / (lexical.get(c, 0.0) + 3.0), c))
        close.sort(key=lambda x: -x[0])
        return [self._result(c, s, "semantique") for s, c in close[:limit]]

    def search(self, query: str, roles: set[str] | frozenset[str], limit: int = 3, lang: str = "fr") -> list[dict]:
        """Recherche par mots-clés, limitée aux documents que ces rôles peuvent lire ; renvoie [] si rien n'est autorisé ou trouvé (jamais de source inventée)."""
        allowed = [c for c in self.edition(lang) if c.roles & set(roles)]   # droits AVANT récupération
        scored = sorted(self._lexical(query, allowed).items(), key=lambda x: -x[1])
        return [self._result(c, s, "mots-cles") for c, s in scored[:limit]]
