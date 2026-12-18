# ADR-044 — Réparateurs partenaires (B2B) et suivi de l'intervention

Statut : acceptée, 2026-12-18. Vérifiée sur la pile réelle (voir « Preuves »).

## Besoin
ReLoop vend des pièces de réemploi (automobile, aéronautique civile, ferroviaire, industrie…) **et** fait réparer par des réparateurs partenaires (B2B), chacun dans son domaine. Quand un client regarde un moteur, on lui propose, en plus des recommandations d'achat, de faire réparer ; le personnel rapproche sa demande d'un réparateur disponible du bon domaine, le contacte, puis suit l'intervention jusqu'à la fin.

## Décision
- **Annuaire** `repairs.repairers` (repairs-service) : nom unique, contact, ville, **secteurs** (codes du référentiel du catalogue, dont `RAIL` et `MARITIME` ajoutés), **catégories** traitées (vide = toutes), disponibilité (`AVAILABLE`, `LIMITED`, `UNAVAILABLE`), charge maximale, fiche active, marque « synthétique » pour les fiches de démonstration.
- **Intervention** `repairs.repair_assignments` : un seul réparateur actif par dossier (index unique partiel) ; états `CONTACTED → ACCEPTED → IN_PROGRESS → COMPLETED`, ou `DECLINED` / `CANCELLED` qui libèrent le dossier. Le personnel enregistre la réponse du réparateur (les réparateurs n'ont pas de compte).
- **Rapprochement** : fonction pure `rank()` : écarte les fiches inactives, indisponibles, à charge maximale, hors secteur ou hors catégorie ; classe les autres (secteur +50, catégorie +30, disponible +10, places libres) et **explique** chaque score et chaque exclusion.
- **Secteur du dossier** : champ facultatif `sector` d'une demande de réparation (boutique : choix à l'étape 1, ou prérempli depuis la fiche produit).
- **API sans POST** : création de fiche = `PUT /v1/repairers/{id}` (identifiant choisi par l'appelant : rejouable sans doublon) ; `PUT /v1/repairers/{id}/availability` ; `GET /v1/repairs/{id}/repairer-suggestions` ; `PUT /v1/repairs/{id}/assignment` (même réparateur = même intervention, autre réparateur actif = 409) ; `PUT /v1/repairs/{id}/assignment/status` (transitions contrôlées, même état = même réponse).
- **Droits** : administration et commercial écrivent ; logistique et analyse lisent ; le **client** ne voit que les réparateurs actifs et joignables, **sans coordonnées**, et l'avancement de SON dossier ; ses contacts (nom, téléphone) n'apparaissent **qu'après l'acceptation** ; l'e-mail et la note interne ne sont jamais montrés au client.
- **E-mail au réparateur** à la prise de contact, vers le serveur de **capture** (Mailpit) : jamais de serveur réel sans décision de l'exploitant ; un échec d'envoi ne bloque pas le suivi (`repairer_notified` reste faux).
- **Historique** : chaque étape s'ajoute à `repair_events` (append-only) : le client la voit dans la chronologie de sa demande. Aucun événement Kafka (pas de nouveau type d'événement à contractualiser).

## Preuves
`Backend/services/repairs-service/tests/unit/test_repairers.py` (rapprochement, vues, transitions, validation) ; `tests/integration/services/test_repairers.py` (7 tests sur la pile réelle : annuaire, droits, suggestions, contact et e-mail capté, suivi jusqu'à la fin, rejeu, conflits, charge maximale) ; `tests/e2e/specs/admin-repairers.spec.ts` et `customer-repairers.spec.ts` (6 scénarios navigateur) ; contrat OpenAPI et routes de la passerelle ; base 157/157 (modèles et migration V4).

## Limites
Réparateurs **fictifs** (démonstration), aucune certification ni agrément inventé ; pas de compte ni de portail pour le réparateur (le personnel saisit sa réponse) ; pas de prix ni de devis d'intervention ; pas de notification au client par e-mail (il suit dans l'application) ; le moteur de recommandation reste celui des pièces (apprentissage statistique des paniers) : la proposition de réparation est une règle explicable, pas un modèle appris.
