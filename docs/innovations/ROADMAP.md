# Feuille de route des innovations (phases P0 à P6)

Légende : ✅ réalisé et vérifié · ◐ partiel · ⛔ bloqué · ◻ non développé.

| Phase | Contenu | État | Preuve / remarque |
|---|---|---|---|
| **P0** Cadrage | Dossier `docs/innovations/`, matrice, ADR, contrat | ✅ | `README.md`, `MATRICE_EXIGENCES_PREUVES.md`, `docs/adr/ADR-011-…` ; contrat OpenAPI + tests de contrat (6) |
| **P1** Socle assistant | Service FastAPI, schéma `assistant`, migrations, rôles, passerelle, Keycloak | ✅ | migration appliquée sur la pile réelle ; 401/403 vérifiés par la passerelle ; 94 tests unitaires |
| **P2** Recommandations et achats | A4 V1 ; A5 multi-pièces ; A9 brouillons | ◐ | A4 V1 ✅ (18 unitaires, 8 intégration, évaluation synthétique) ; A9 ✅ (cycle, rôles, empreinte) ; A5 multi-pièces ✅ branché le 2026-11-07 (donnée, saisie, API, interface ; brouillons A9 non concernés) |
| **P3** Assistant complet | Outils, mémoire, actions d'interface, secours local | ✅ | Llama local réel : tâches de bout en bout, sources, action enregistrée + accusé ; bascule « Azure injoignable » constatée sur la pile réelle ; interface de chat |
| **P3-Azure** | Foundry : adaptateur, définition, runbook | ⛔ | adaptateur testé par transport simulé ; **aucun accès Azure** → ni déploiement, ni appel réel, ni agent publié |
| **P4** Évaluation | Jeux de cas, mesures séparées qualité / sécurité / latence | ◐ | `scripts/eval_assistant.py` (comportement, modèle local) ; A4 hors ligne synthétique ; **pas de mesure de coût** (rien de payant), **pas d'évaluation Azure** |
| **P5** Documentation et démonstration | Guides, scénario, preuves | ✅ | fiches, `evidence/`, scénario de démonstration ci-dessous |
| **P6** Ouverture | A7 extraction, A10 fine-tuning, V2 collaborative, streaming, embeddings | ◻ | aucun développement : voir « Prochaines étapes » |

## Scénario de démonstration (rejouable)

1. `python scripts/up.py` (Ollama lancé sur l'hôte). Ouvrir le back-office (8082), se connecter en `sales.demo`.
2. Créer une demande de réparation côté client (8081) pour un modèle sans pièce certifiée → statut « sans correspondance ».
3. Côté logistique : réceptionner un exemplaire et le contrôler → la surveillance relance la correspondance et la demande passe à l'état `MATCHED` (propositions disponibles).
4. Ouvrir **Assistant** : demander « Montre-moi les demandes de réparation sans proposition » → réponse sourcée (`GET /v1/repairs`), carte d'action d'interface « autorisée » puis « exécutée » après navigation.
5. Demander « Prépare un brouillon d'achat avec 2000 € de budget » (ou le bouton **Approvisionnements → Préparer un brouillon**) → brouillon `DRAFT` avec lignes, empreinte et mention « fournisseur simulé ».
6. En `sales.demo` : soumettre. Constater qu'**approuver est refusé** (bouton absent, 403 côté serveur). Se connecter en `admin.demo` : approuver cette version exacte, puis exécuter (simulation).
7. **Azure indisponible** : démarrer le service avec un point d'accès Foundry injoignable (voir `A6-assistant-interne/evidence/`) → la même question est traitée par Llama, badge « Mode dégradé », sans rejouer d'action.
8. Montrer `GET /v1/assistant/status` : `azure.state = NOT_CONFIGURED` (ou `UNVERIFIED`), jamais « prêt » sans preuve.

## Prochaines étapes (ordre recommandé)

1. **Obtenir un périmètre Azure** (abonnement, ressource Foundry, déploiement, budget) → suivre `A6-assistant-interne/foundry/RUNBOOK_PUBLICATION.md`, lancer `scripts/foundry_smoke.py`, consigner la preuve.
2. Étendre le multi-pièces : correspondance et réservation des pièces complémentaires (A3), et brouillons d'achat A9 calculés en multi-pièces.
3. **Collecter des événements** (impression, clic, panier, favori) puis seulement évaluer une V2 collaborative (A4).
4. **Embeddings** pour le retrieval sémantique et **streaming** des réponses.
5. A7 (extraction) : choisir un moteur, réunir des fiches réelles, définir le jeu d'évaluation **avant** le code.
6. A10 : uniquement si une mesure sur données réelles montre qu'une baseline ne suffit pas.
