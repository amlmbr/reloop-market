# Rapport front-office (boutique, `Frontend/apps/customer`, port 8081)

État au 2026-12-16, branche `recette-anomalies-20261216`, non poussée. Ce rapport ne conclut pas que tout fonctionne : les limites sont dans la dernière colonne et dans le [bilan technique](bilan-technique.md).

**Comment lire les statuts.**
- **vérifié** : scénarios réussis dans la suite navigateur **complète** du 16/12 (commit `01fa2db`), ou dans la relance ciblée faite après une correction (commit `1aa17c2`).
- **partiel** : une partie du parcours ou du contenu n'est pas couverte, ou un défaut est connu.
- **non vérifié** : pas exécuté.

Preuves : `suites/navigateur-01fa2db.log` (216 réussis, 2 ignorés, 2 échecs côté back-office), `suites/correctifs-navigateur.log` (70 réussis) et `correctifs-navigateur-2.log` (51 réussis).

## Écrans

| Écran | Route | Rôle | Fonctionnalité | Vérification | Résultat | Preuve | Anomalie ou limite |
|---|---|---|---|---|---|---|---|
| Accueil | `/` | visiteur, client | sélection, vidéo, accès | `customer` 24, `customer-home-video` 7 | **vérifié** | passe complète | — |
| Catalogue | `/catalog` | visiteur, client | recherche, filtres, pagination, photos | `customer-catalog-products` 6, `customer` | **vérifié** | passe complète + relance | recherche par référence **corrigée** (voir bilan §2) |
| Fiche produit | `/product/:id` | visiteur, client | photo, disponibilité, « souvent acheté avec » | `customer-offers` 2, `customer-design-photos` 6 | **vérifié** | passe complète | — |
| Favoris | `/favorites` | visiteur, client | ajout, retrait | `customer`, `customer-shell` 5 | **vérifié** | passe complète | — |
| Panier | `/cart` | visiteur, client | lignes, remises, signal d'activité | `customer-cart-activity` 3, `customer-offers` | **vérifié** | passe complète | — |
| Commande | `/checkout` | client | récapitulatif, validation | `customer`, `customer-delivery` 3 | **vérifié** | passe complète | paiement simulé |
| Retour de paiement | `/payment/return` | client | retour du fournisseur Stripe | `customer-stripe` (2 ignorés) | **non vérifié** | — | `RELOOP_E2E_STRIPE` non défini (paiement simulé par défaut) |
| Mes commandes et suivi | `/orders`, `/order/:id` | client | liste, détail, ticket, annulation | `customer-delivery` 3, `customer` | **vérifié** | passe complète | transporteur simulé |
| Mes réparations | `/repairs`, `/repairs/:id` | client | demande en 3 étapes, propositions, réservation | `customer-repairs` 6, `customer-repairs-wizard` 12 | **vérifié** | passe complète | — |
| **Mon espace** (nouveau) | `/dashboard` | client | à faire, commandes en cours, livraisons, réparations, accès rapide ; vide, indisponible, téléphone, clavier, visiteur | `customer-dashboard` 6 | **vérifié** | passe complète | — |
| Profil | `/account` | client | connexion, déconnexion | `customer`, `customer-shell` | **vérifié** | passe complète | — |
| Aide | `/help` | visiteur, client | contenu statique | `customer-shell` | **vérifié** (affichage) | passe complète | page en français seulement |
| Assistant (panneau) | toutes pages | client | questions, navigation proposée | `customer-assistant` 5 ; intégration 120/120 ; recette réelle | **partiel** | `assistants/image-correctifs/` | qualité des réponses libres du modèle non garantie |
| Affichage téléphone et thèmes | toutes pages | — | tiroir, barre basse, clair/sombre | `customer-responsive` 20, `theme-customer` 3 | **vérifié** | passe complète | émulation de navigateur, pas un vrai téléphone |

## Questions

**Le client a-t-il un tableau de bord personnel ?** Il n'en avait pas. La page **« Mon espace »** (`/dashboard`) a été ajoutée. Elle lit les API déjà ouvertes au client et le panier local ; le filtrage de propriété reste côté serveur. Aucun indicateur interne, aucune route réservée au personnel (vérifié par le scénario). Chargement, absence de données et indisponibilité sont distincts.

**Que répond l'assistant à « How does ReLoop work? » ?** Le guide public en anglais : ce qu'est ReLoop, trouver une pièce, prix et disponibilité, ce que l'assistant peut et ne peut pas faire, et le paiement simulé, avec les sources `PUB-FAQ-001` et `PUB-CMD-004`. Ce texte est présenté par le code, pas rédigé par le modèle.

**Le client reçoit-il des alertes ?** Non. Les alertes métier sont internes. Le client voit le statut de ses commandes, livraisons et réparations.

**Le client reçoit-il des e-mails ?** Aucun e-mail client n'est implémenté.

**Natif (Android/iOS).** Non exécuté.
