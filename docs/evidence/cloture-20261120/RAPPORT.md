# Rapport de clôture Market — catalogue, interfaces, film, refonte visuelle (mis à jour 2026-11-23)

> **Remplacé pour les résultats d'exécution par [la validation globale du 2026-11-23](../validation-20261123/RAPPORT.md)** : intégration 575/575, e2e 168/168, recette 231/231, données 32/32 sur le code final, démarrage isolé réussi. Les tableaux ci-dessous sont conservés comme historique de la refonte visuelle ; les 10 échecs d'intégration de l'assistant qu'ils mentionnent sont corrigés.

Statuts utilisés : **vérifié** (preuve exécutée sur le code final, citée), **partiel** (une partie seulement est prouvée), **non vérifié** (pas de preuve exécutée). « Laboratoire » = machine de développement, sans réseau ni CPU bridés : ce n'est pas du terrain.

## 1. Ce qui a été fait
- Matrice de conformité Market : [`docs/market-conformance-matrix.md`](../../market-conformance-matrix.md) (première matrice, §3 ci-dessous pour les lignes touchées par cette clôture).
- Gateway NGINX, recette A1–A10 (A7/A10 planifiés), correctifs de reproductibilité CI : voir les fichiers `01`–`17` de ce dossier.
- Catalogue multisectoriel (secteur, famille, marque, référence fabricant), tableau Produits, fiches, film d'accueil de 30 s : [`docs/design/catalog-ui-video.md`](../../design/catalog-ui-video.md).
- **Refonte visuelle, première tranche (accueil, cartes produit, fiche produit, tableau Produits)** : [`docs/design/reloop-art-direction.md`](../../design/reloop-art-direction.md), photos et licences : [`docs/assets/README.md`](../../assets/README.md), captures et mesures : [`docs/evidence/design-20261123/`](../design-20261123/).

## 2. Résultats d'exécution (code final de la refonte)
| Niveau | Commande | Résultat | Preuve |
|---|---|---|---|
| Typage | `npm run typecheck` (7 espaces de travail) | **vérifié** : 0 erreur | exécuté après le dernier changement de code |
| Jetons / contrastes | `npm test -w @reloop/design-tokens` | **vérifié** : 69/69 | idem |
| e2e navigateur — suite complète | `npm run e2e` | **160 réussis, 7 échecs** (voir ci-dessous) | `design-20261123/e2e-complet.txt` (28 min) |
| e2e — relance après correctifs | `npm run e2e -- customer.spec.ts:88 admin-products admin admin-overview` | **vérifié** : 52/52 | `design-20261123/e2e-relance-corrigee.txt` |
| static / unit / contract / integration | `python scripts/run_tests.py --level static,unit,contract,integration` | static/unit/contract **vérifiés** ; integration **552 réussis / 10 échecs** (tous assistant), corrigés puis assistant 35/35 ×3 (§2.2) | `design-20261123/niveaux-static-unit-contract-integration.txt` |

### 2.1 Les 7 échecs de la suite complète (analysés, aucun masqué)
| # | Test | Cause établie | Action | Statut final |
|---|---|---|---|---|
| 1 | `customer.spec` « liste paginée… » | course : première lecture de la liste avant son rafraîchissement après le clic sur le filtre | attente de la valeur attendue (`expect.poll`) | réussi (relance) |
| 2 | `admin-overview` « lien Commandes » | course : l'URL est lue avant la fin de la navigation | `waitForURL` avant lecture | réussi (relance) ; test **déjà instable avant la refonte**, vu passer isolément |
| 3 | `admin-products` « tableau : colonnes… » | **conséquence de la refonte** : les en-têtes sont désormais `columnheader` (correction axe) | assertion mise à jour | réussi (relance) |
| 4–7 | `admin.spec` (analyste/pipeline, indicateurs, alerte Kafka, observabilité) | **environnement** : Docker Desktop s'était arrêté pendant la session ; `docker compose --profile core up -d` n'avait pas remonté les profils `data` et `observability` (Kafka consommateurs, MinIO, insights, Grafana : `Exited (255)`) | `docker compose --profile core --profile data --profile observability up -d` | réussis (relance) |
La suite complète n'a pas été rejouée **d'un seul tenant** après ces correctifs : la preuve finale est « 160 réussis + 52 rejoués après correctif » (les 52 recouvrent les 7 échecs et leurs fichiers).

### 2.2 Niveaux static / unit / contract / integration (`design-20261123/niveaux-static-unit-contract-integration.txt`)
- **Vérifié** : static (secrets, en-têtes, types) OK ; unit (catalog 30, insights 17, gateway-auth 23, repairs 79, assistant 165, JavaScript 9) OK ; contract 38 OK.
- **Échec constaté** : integration — **552 réussis, 10 échecs** en 51 min, tous dans `tests/integration/assistant/`. Trois passes de base du dossier `assistant` : 2, 3 puis 1 échec, **à chaque fois un mélange différent** (`design-20261123/assistant-variabilite.txt`).
- **Causes établies** (lecture des tâches en base `assistant.tasks`/`tool_calls` et du journal d'Ollama) :
  1. **Génération sans plafond** : le modèle local (llama3.2 3 B, température 0) tombait par moments dans une boucle de répétition ; le journal Ollama montre 3 650 jetons générés en 2 min 50 s avant l'expiration du délai de 180 s, d'où des tâches « failed » (« le modèle local n'a pas répondu à temps ») et les échecs aléatoires. Le fournisseur n'envoyait pas `num_predict`.
  2. **Test déterministe `test_procedure_question_cites_the_authorized_document`** (échec à 100 %, 4 passes sur 4) : à la question « Que faire après un contrôle non conforme ? », le modèle n'appelait jamais la recherche documentaire mais `propose_ui_action` (navigation vers la vue d'ensemble). Ce comportement est apparu avec l'élargissement du jeu d'outils et du prompt ; l'évaluation de l'innovation A6 l'avait vu passer avant.
- **Correctifs** (service assistant, hors périmètre visuel) : (1) `num_predict` plafonné (`local_max_tokens = 800`, `OllamaProvider`) ; (2) garde d'intention `PROCEDURE_INTENT` : pour une question de procédure, seul `search_authorized_documents` est exposé (les droits de lecture du corpus restent vérifiés par l'outil ; sans droit, aucun outil). Un test d'injection existant attend désormais un refus `denied` (outil non exposé) au lieu de `error` : la propriété de sécurité (aucune action créée) est inchangée.
- **Vérification après correctifs** : tests unitaires de l'assistant 167/167 (dont 2 nouveaux) ; **dossier `tests/integration/assistant` : 35/35 sur 3 passes consécutives** (`assistant-variabilite-apres-plafond.txt` : plafond seul = 34/35 ×3, le test de procédure restant en échec ; `assistant-variabilite-apres-correctifs.txt` : 35/35 ×3) ; e2e `admin-assistant*` 14/14 (`e2e-assistant-apres-correctifs.txt`).
- **Statut** : **vérifié** pour le dossier assistant (3 passes). Le niveau `integration` complet (≈ 50 min) n'a **pas** été rejoué d'un seul tenant après correctifs : les autres dossiers étaient verts dans la passe d'origine (552 réussis, 0 échec hors assistant) mais n'ont pas été relancés.

## 3. Matrice 1 — Exigence Market (lignes touchées par cette clôture)
| Exigence Market | Source | Implémentation | Preuve | Statut | Correction restante |
|---|---|---|---|---|---|
| Catalogue : produit à attributs variables, référence stable, illustration/photo avec provenance | M-5, M-8 | `Backend/services/catalog-service`, `Backend/database/{mongodb,seeds}`, `images[]` (+ `credit`, `assetId`, `representation`, `width`, `height`) | e2e `customer-catalog-products`, `customer-design-photos`, `admin-products` ; GraphQL typé | **vérifié** (web) | photos d'exemplaire/modèle exact absentes |
| Formulaire et tableau Produits (recherche, filtres, tri, pagination, détail) | M-8 | `Frontend/apps/admin/app/catalog.tsx` | `admin-products.spec` (52/52 relancés) ; axe : 0 violation à 390 et 1440 px | **vérifié** (web) | — |
| Front client : accueil, catalogue, fiche, panier | M-2, M-12 | `Frontend/apps/customer` | `customer*.spec` (160 réussis dans la suite complète) | **vérifié** (web) | mobile natif non testé |
| Données affichées issues des vraies sources | M-12 | comptes par secteur de l'accueil = `useProducts(...).total` (API) | `customer-design-photos`, `customer.spec` | **vérifié** | — |
| Démarrage complet par une commande (README) sur machine vierge | M-13 | `start-all.ps1`, `scripts/up.py` | — | **non vérifié** | test de démarrage isolé (volumes neufs, copie du dépôt) **non réalisé** à cette date |
| Reprise après panne | M-6 | `docs/architecture/disponibilite-et-pannes.md` | **observé involontairement** : arrêt de Docker Desktop → échecs pipeline, rétablis par `compose up` des profils ; la reprise sans perte de messages n'a pas été rejouée | **partiel** | rejouer la panne volontaire documentée |
Les autres lignes de la matrice 1 sont inchangées : voir le fichier source pour leurs preuves antérieures. Rien n'est passé de « prévu / non configuré / non testé » à « vérifié » du seul fait de la refonte.

## 4. Matrice 2 — qualité de réalisation (refonte visuelle)
| Critère | Référence / choix | Mesure | Preuve | Statut | Correction restante |
|---|---|---|---|---|---|
| Identité (ivoire, jade, menthe, ambre) | choix graphique, pas une norme | revue visuelle des captures | `apres/*.png` | **vérifié** (visuel) | — |
| Dégradé thermique réservé à l'accueil | choix | inspection du code (`ThermalSurface` : accueil seulement) | `apps/customer/app/(tabs)/index.tsx` | **vérifié** | — |
| Photos réelles, provenance, licence | droit d'auteur / licences Commons | manifeste 10 lignes ; crédit affiché avec la photo | `docs/assets/photo-manifest.csv`, test `photo-credit` | **vérifié** | revue juridique non faite ; photos de niveau « famille » seulement |
| Absence explicite de photo | règle du skill | « Photo indisponible » sur les références sans photo ; test de fichier absent | `customer-design-photos` | **vérifié** | 24/47 références sans photo |
| Pas d'image d'une autre référence | règle métier | test : fichiers bloqués → absence affichée, pas de substitut | idem | **vérifié** | — |
| Contraste ≥ 4,5:1 sur fonds composés | WCAG 1.4.3 | pixels échantillonnés, pire cas : 12,13 / 10,25 / 16,27 / 11,80 | `mesures.txt` | **partiel** | thème clair, 1440 px, 4 éléments seulement ; axe liste 8 à 21 contrastes « à vérifier » par écran (texte sur dégradé/photo) |
| Boutons citron en thème sombre | WCAG 1.4.3 | trouvé à 1,03:1 par axe, corrigé (texte fixe sombre) | `customer-design-photos` (clair + sombre, 0 violation) | **vérifié** (accueil) | autres écrans en thème sombre non audités |
| Accessibilité automatisée | WCAG 2.0/2.1/2.2 A-AA, sous-ensemble axe-core 4.10.2 | 0 violation après correction sur accueil, catalogue, fiche, tableau Produits (390 et 1440 px) | `mesures.txt` ; 3 défauts ARIA corrigés (§5 de la direction artistique) | **partiel** | l'automatisation ne couvre qu'une partie de WCAG ; 31 `aria-prohibited-attr` (admin) « à vérifier » |
| Clavier et focus | WCAG 2.1.1, 2.4.7 | zoom ouvert/fermé au clavier, focus rendu, tiroir | `customer-responsive` | **partiel** | pas de parcours manuel complet des 4 écrans ; lecteur d'écran **non testé** |
| Cibles tactiles | WCAG 2.5.8 (24 px), confort 44 px | 0 cible < 24 px ; 1 à 4 cibles de 24–44 px par écran | `mesures.txt` | **vérifié** (24 px) / **partiel** (44 px) | agrandir les cibles de 24–44 px |
| Ratios (cartes 4:3, film 16:9), pas de déformation | choix | `object-fit: contain`, `width/height` réservés ; ratio du film mesuré | `customer-responsive`, `customer-home-video` | **vérifié** | — |
| LCP ≤ 2,5 s, CLS ≤ 0,1, INP ≤ 200 ms | Core Web Vitals | **laboratoire** : LCP 530–830 ms, CLS 0,006–0,012 ; INP **non mesuré** | `mesures.txt` | **partiel** | terrain non mesuré ; pas de mesure « avant » ; pas de limitation réseau/CPU |
| Film non chargé avant action | choix + performance | 0 requête vidéo avant le clic | `mesures.txt`, `customer-home-video` | **vérifié** | — |
| Effets dégradés (verre opaque, contraste forcé, réduction de transparence) | media queries | contraste forcé testé (reflets/trame supprimés, verre sans ombre) | `customer-design-photos` | **partiel** | `prefers-reduced-transparency` non testé |
| Réduction des animations | WCAG 2.3.3 | aucun effet animé ; film au clic | `customer-home-video` | **vérifié** | animations d'arrivée non ajoutées |
| Responsive 320/390/768/1440/1920 | choix | captures aux 5 largeurs (viewport), 0 débordement à 360–1440 | `apres/`, `customer-responsive` | **vérifié** (320, 1920 : captures seulement) | tests de débordement automatisés ne couvrent pas 320 ni 1920 |
| Mobile natif (iOS/Android) | — | repli prévu dans le code | — | **non vérifié** | non testé sur appareil |
| Navigateurs | — | Chromium seulement | — | **partiel** | Firefox, Safari non testés |
| Comparaison avant/après | — | captures aux mêmes largeurs et données | `avant/`, `apres/` | **vérifié** (1440, 390) | « avant » absent pour 320, 768, 1920 |

## 5. Limites restantes (à lire avant de conclure)
- Test de **démarrage depuis machine vierge** (volumes neufs, README seul) : **non réalisé**.
- Tests d'intégration de l'assistant : causes établies et corrigées (§2.2) ; le niveau `integration` complet n'a pas été rejoué d'un seul tenant depuis.
- CI GitHub jamais exécutée ; gRPC/MCP absents ; Azure NOT_CONFIGURED ; A7/A10 planifiés ; film en 720p ; pas de dossier PDF.
- Photos : niveau famille uniquement ; 24 références sans photo.
- Mesures de performance : laboratoire, sans « avant ».
- Mobile natif, lecteur d'écran, Firefox/Safari : non testés.
- `admin-overview` « lien Commandes » : instabilité préexistante corrigée par `waitForURL` mais non observée sur plusieurs passes.
