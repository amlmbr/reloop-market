"""Scores de la recherche réelle (bge-m3) pour calibrer le seuil « cette source traite la question ». Lancer depuis Backend/services/assistant-service, Ollama démarré.

`Q` : les 22 questions qui ont servi à CHOISIR le seuil. `NEAR` : questions voisines non couvertes par le corpus, ajoutées APRÈS le choix, pour en montrer les limites."""
import asyncio, sys
sys.path.insert(0, ".")
from pathlib import Path
from app.services.docs import Corpus, OllamaEmbedder
c = Corpus(Path("corpus"), OllamaEmbedder("http://127.0.0.1:11434", "bge-m3"), min_similarity=0.0)
ROLES = frozenset({"admin"})
Q = {"fr": [(1, "Que faire après un contrôle non conforme ?"), (1, "Quelle est la procédure d'approbation d'un achat ?"), (1, "Que faire à la réception d'un exemplaire ?"), (1, "Quelle est la procédure de certification ?"),
            (1, "Comment traiter un exemplaire rejeté ?"), (1, "Que faire si l'annulation échoue après le remboursement ?"),
            (0, "Quelle est la procédure pour poser des congés ?"), (0, "Que faire en cas d'incendie ?"), (0, "Quelle est la procédure de paie ?"), (0, "Que faire après un accident du travail ?"),
            (0, "Comment gérer une fuite de données personnelles ?"), (0, "Quelle est la consigne pour le télétravail ?")],
     "en": [(1, "What should we do after a non-compliant inspection?"), (1, "What is the procedure for approving a purchase?"), (1, "What should we do when receiving an item?"), (1, "How should we handle a rejected item?"),
            (1, "What is the certification procedure?"), (0, "What is the procedure to request a holiday?"), (0, "What should we do in case of fire?"), (0, "What is the payroll procedure?"),
            (0, "What should we do after a workplace accident?"), (0, "What is the remote work procedure?")]}
NEAR = {"fr": ["Que faire après un contrôle conforme ?", "Quelle est la procédure pour annuler une réparation ?", "Quelle est la procédure de retour d'une pièce par le client ?",
               "Comment traiter une réclamation d'un fournisseur ?", "Quelle est la procédure d'approbation d'un congé ?", "Que faire si le colis est perdu par le livreur ?"],
        "en": ["What should we do after a compliant inspection?", "What is the procedure to cancel a repair?", "What is the procedure for a customer to return a part?",
               "How should we handle a supplier complaint?", "What is the procedure for approving a holiday?", "What should we do if the courier loses a parcel?"]}
async def main():
    for lang, qs in Q.items():
        for relevant, q in qs:
            h = await c.retrieve(q, ROLES, limit=2, lang=lang)
            top = h[0]
            gap = top["score"] - h[1]["score"]
            print(f"{lang} {'OUI' if relevant else 'non'} {top['score']:.3f} écart={gap:.3f} {top['document_id']} « {top['section'][:38]} » <- {q[:52]}")
    print("--- voisines non couvertes (hors calibration) ; seuil 0.58")
    for lang, qs in NEAR.items():
        for q in qs:
            top = (await c.retrieve(q, ROLES, limit=1, lang=lang))[0]
            print(f"{lang} {'PRÉSENTÉ' if top['score'] >= 0.58 else 'refusé  '} {top['score']:.3f} {top['document_id']} « {top['section'][:30]} » <- {q}")
asyncio.run(main())
