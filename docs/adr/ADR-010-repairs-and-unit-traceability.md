# ADR-010 — Réparations, exemplaires traçables et correspondance expliquée

**Statut** : acceptée — **Extensions** : EXT-A1 (réparations), EXT-A2 (traçabilité des exemplaires), EXT-A3 (correspondance automatique)

## Contexte
Un client dont la machine tombe en panne cherche une pièce de réemploi **compatible** et **de qualité connue**. Le stock agrégé (`quantity_on_hand`) ne dit ni quelle pièce précise part chez qui,
ni si elle a été contrôlée. Il faut : suivre chaque pièce physique, ne proposer que des pièces certifiées, **expliquer** chaque proposition, et ne **jamais réserver sans l'accord** du client.

## Décisions
1. **`inventory.units` : une ligne par pièce physique** (numéro de série unique) avec un cycle de vie contraint en base :
   `PENDING_QC → IN_STOCK → RESERVED → INSTALLED`, ou `REJECTED`. Le **stock n'augmente qu'à la certification** (contrôle qualité réussi + grade A/B/C) ; une pièce non contrôlée n'est ni vendable ni proposée.
2. **Contrôles qualité et historique d'exemplaire en ajout seul** : `quality_checks` et `unit_events` ne sont modifiables ni supprimables par les services (droits SQL retirés, testés). C'est l'immuabilité de la preuve.
3. **Une réservation d'exemplaire est une réservation ordinaire** (`reservations.repair_id` au lieu de `order_id`, exactement l'un des deux : contrainte CHECK). Le stock réservé, les mouvements, l'expiration (balayeur) et les invariants existants s'appliquent sans exception ;
   un **déclencheur SQL** remet l'exemplaire en stock quand la réservation prend fin, par n'importe quel chemin (annulation, libération, expiration), et écrit l'historique et l'événement `unit.released` dans la même transaction.
4. **`repairs-service` (FastAPI, schéma `repairs`, rôles propres)** possède demandes, propositions et historique. Il lit le catalogue et l'inventaire **par leurs API**, avec un compte de service dédié (`reloop-repairs-service`, secret distinct de celui du service commandes), jamais avec le jeton de l'utilisateur.
5. **Correspondance déterministe et expliquée** (`Backend/innovations/repairs-service/app/services/matching.py`, aucun apprentissage) : compatibilité validée 70 / documentée non validée 40, +10 catégorie demandée, +20/+10/0 selon le grade de l'exemplaire proposé. Chaque proposition expose critères et points (leur somme égale le score) ;
   chaque candidat écarté expose son motif (catégorie, aucun exemplaire certifié, budget). Le modèle d'équipement doit être **égal après normalisation** (casse, espaces) : pas de correspondance approchante inventée. La liste des modèles proposés à l'utilisateur vient du catalogue.
6. **Validation utilisateur avant réservation** : `POST …/proposals/{id}/accept` est le **seul** appel qui réserve. L'ordre est : réservation de l'exemplaire (idempotente) **puis** enregistrement de la décision ; si l'enregistrement perd une course, l'exemplaire est rendu ; si la réservation échoue (409), la proposition devient « indisponible » et la demande reste ouverte.
7. **Réconciliation à la lecture** : une demande « acceptée » dont l'exemplaire a été rendu au stock (expiration, libération manuelle) repasse à « MATCHED » avec la trace `RESERVATION_LOST` : jamais d'acceptation fantôme.
8. **Droits objet par objet** : un client ne voit que ses demandes (404, pas 403, pour celles des autres : l'existence n'est pas révélée) ; commercial et administrateur décident pour le client ; logistique et administrateur clôturent ; analyste et logistique lisent sans décider ; le responsable catalogue n'a aucun accès. Un client ne voit ni entrepôt ni identifiant d'exemplaire.
9. **Événements** (`unit.*`, `repair.*`) par outbox, publiés par le relais dans `reloop.{inventory,repairs}.events`, validés par le pipeline (nouveaux types ajoutés au contrat et à la validation) ; **aucun texte libre ni identité** dans leurs charges.

## Conséquences
- **Limite connue** : une commande (Saga) ne désigne pas d'exemplaire. Les exemplaires sont comptés dans le stock agrégé, donc une commande peut consommer une quantité qui correspond à un exemplaire certifié ; la réservation d'exemplaire échoue alors proprement (409). La traçabilité couvre le flux « réparation », pas la vente par commande.
- L'acteur enregistré est l'identifiant Keycloak (`sub`) : le jeton d'accès ne porte volontairement pas le nom de connexion (minimisation) ; le back-office l'abrège.
- Pas d'automatisme sans l'utilisateur : la correspondance ne déclenche jamais d'achat ni de réservation ; aucun message n'est envoyé à un fournisseur.
- Une réservation de réparation dure 3 jours (`REPAIRS_RESERVATION_TTL_MINUTES`) puis l'exemplaire est rendu.
- Pas de photo ni de pièce jointe de panne, pas de notification au client (consultation par l'application seulement).
