# Rapport front-office (boutique, `Frontend/apps/customer`, port 8081)

État au 2026-12-16, branche `recette-anomalies-20261216`. **Rapport provisoire : la suite navigateur complète n'a pas été exécutée sur la révision finale** (chargeur débranché). Aucune conclusion « tout fonctionne » n'est donnée.

**Comment lire les statuts.**
- **vérifié** : exécuté sur les sources actuelles.
- **partiel** : exécuté le 2026-12-15 sur la révision précédente (images `4416498`, suite navigateur complète : 211 réussis, 2 ignorés, 1 échec) ; les fichiers de l'écran n'ont pas changé depuis, sauf mention.
- **non vérifié**, **absent**, **en échec**.

## Écrans

| Écran | Route | Rôle | Fonctionnalité | Vérification | Résultat | Preuve | Anomalie ou limite |
|---|---|---|---|---|---|---|---|
| Accueil | `/` | visiteur, client | sélection, vidéo, accès | `customer.spec` 24, `customer-home-video` 7 | partiel | `migration-jpa-20261215/validation/navigateur-scenarios.md` | passe finale non lancée |
| Catalogue | `/catalog` | visiteur, client | recherche, filtres, pagination, photos | `customer-catalog-products` 6, `customer.spec` | partiel | idem | — |
| Fiche produit | `/product/:id` | visiteur, client | photo, disponibilité, « souvent acheté avec » | `customer-offers` 2, `customer-design-photos` 6 | partiel | idem | photo d'un produit neuf : échec intermittent (voir bilan) |
| Favoris | `/favorites` | visiteur, client | ajout, retrait | `customer.spec`, `customer-shell` 5 | partiel | idem | — |
| Panier | `/cart` | visiteur, client | lignes, remises, signal d'activité | `customer-cart-activity` 3, `customer-offers` | partiel | idem | — |
| Commande | `/checkout` | client | récapitulatif, validation | `customer.spec`, `customer-delivery` 3 | partiel | idem | — |
| Retour de paiement | `/payment/return` | client | retour du fournisseur Stripe | `customer-stripe` (2 ignorés) | non vérifié | — | ignorés : `RELOOP_E2E_STRIPE` non défini (paiement simulé par défaut) |
| Mes commandes et suivi | `/orders`, `/order/:id` | client | liste, détail, ticket, annulation | `customer-delivery` 3, `customer.spec` | partiel | idem | — |
| Mes réparations | `/repairs`, `/repairs/:id` | client | demande en 3 étapes, propositions, réservation | `customer-repairs` 6, `customer-repairs-wizard` 12 | partiel | idem | — |
| **Mon espace** (nouveau) | `/dashboard` | client | à faire, commandes en cours, livraisons, réparations, accès rapide ; vide, indisponible, téléphone, clavier, visiteur | `customer-dashboard` 6/6 | **vérifié** | sortie de `npm run e2e -- customer-dashboard` (2026-12-16) | scénarios ciblés ; la passe complète reste à rejouer |
| Profil | `/account` | client | connexion, déconnexion | `customer.spec`, `customer-shell` | partiel | idem | — |
| Aide | `/help` | visiteur, client | contenu statique | `customer-shell` | partiel | idem | — |
| Assistant (panneau) | toutes pages | client | questions, navigation proposée | `customer-assistant` 5 ; recette réelle 26 scénarios (image précédente) | partiel | `assistants/recette-assistants.md` | image de l'assistant à reconstruire avec le dernier code |
| Affichage téléphone et thèmes | toutes pages | — | tiroir, barre basse, clair/sombre | `customer-responsive` 20, `theme-customer` 3 | partiel | idem | — |

## Questions

**Le client a-t-il un tableau de bord personnel ?** Il n'en avait pas. La page **« Mon espace »** (`/dashboard`, entrée de navigation « Mon espace ») a été ajoutée. Elle lit les API déjà ouvertes au client (commandes, réparations) et le panier local ; le filtrage de propriété reste côté serveur. Elle n'affiche aucun indicateur interne et ne demande aucune route réservée au personnel (vérifié par le scénario). Chargement, absence de données et indisponibilité sont distincts.

**Le client reçoit-il des alertes ?** Non. Les alertes métier sont internes (voir le rapport back-office). Le client voit le statut de ses commandes, livraisons et réparations dans la boutique.

**Le client reçoit-il des e-mails ?** Aucun e-mail client n'est implémenté (aucune confirmation de commande ni d'expédition).

**Natif (Android/iOS).** Non exécuté dans ce chantier.
