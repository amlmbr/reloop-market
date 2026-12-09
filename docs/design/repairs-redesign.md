# Refonte de « Mes réparations » (client) — formulaire en trois étapes

Date : 2026-11-07. Périmètre : **interface seulement** (écran `Frontend/apps/customer/src/pages/RepairsPage.tsx`, détail `[id].tsx`). Aucune règle serveur n'a changé : le formulaire réutilise `POST /v1/repairs` et le champ `additional_categories` (voir [A5](../../innovations/A5-priorisation-achats/README.md)). Les extensions multi-pièces de la correspondance (A3), de la réservation et des brouillons d'achat (A9) restent des chantiers séparés.

Captures du rendu réel : `docs/evidence/repairs-redesign/` (données de test e2e) et `docs/evidence/repairs-redesign-demo/` (modèles de démonstration, sans soumission).

## Ce qui a été construit
| Élément | Choix |
|---|---|
| Direction visuelle | fond ivoire, boutons vert jade, dégradé léger (ivoire → menthe) dessiné en SVG dans l'en-tête, bordures fines, titres en serif système (Georgia / `serif`, aucune police embarquée) |
| Portée de la palette | **locale** à l'écran : `Frontend/apps/customer/src/components/repairs/theme.ts`. Les jetons globaux, la coque (barre latérale violette, barre du haut, barre inférieure) et les autres écrans ne changent pas |
| Illustrations | recadrages des maquettes fournies (pompe, carte, moteur, capteur, machine), fond rendu transparent : `Frontend/apps/customer/assets/repairs/`. **Indicatives** : ce ne sont pas des photos du stock. « Accessoires » n'a pas d'image dans les maquettes : illustration SVG générée du projet (teintée jade) |
| Étape 1 — Équipement | cartes de modèles **issues de l'API** (`GET /v1/repairs/equipment-models`, avec le nombre de références compatibles et validées) ; numéro de série facultatif conservé ; chargement, liste vide et indisponibilité (avec « Réessayer ») gérés |
| Étape 2 — Pièces | grille de catégories illustrées (pièce principale, choix unique) + carte « Peu importe » ; section distincte « Pièces complémentaires » avec puces supprimables, bouton « Ajouter », compteur « n sur 3 » et mention « Jusqu'à 3 catégories » ; verrouillée tant qu'aucune principale n'est choisie |
| Étape 3 — Détails | description de la panne, budget facultatif, récapitulatif ; « Rechercher des pièces » (flux de soumission existant) |
| Bureau (≥ 860 px utiles) | barre latérale à gauche, récapitulatif « Votre demande » à droite (collant) |
| Téléphone / tablette | burger en haut et navigation en bas (coque inchangée) ; récapitulatif replié dans une barre « Votre demande · N catégories » qui ouvre une feuille ; Retour / Continuer collés au bas du contenu, **au-dessus** de la navigation (`position: sticky`, web) |
| Résultats (`[id].tsx`) | deux blocs distincts : **« Pièce principale : recherche dans le catalogue et le stock »** (catégorie + résultat réel du statut) et **« Pièces complémentaires : plan d'achats de l'atelier »** (A5). La couverture dans ce plan n'est pas exposée au client : l'écran le dit (« Indisponible ») au lieu d'inventer un état. Demande simple : une phrase indique qu'il n'y a pas de pièce complémentaire |

## Règles appliquées (reprises du serveur, `rules.ts`)
Trois catégories complémentaires au maximum ; sans doublon ; différentes de la principale ; principale obligatoire dès qu'il y a des complémentaires. « Peu importe » n'est possible que sans complémentaires (il les efface). Choisir comme principale une catégorie déjà complémentaire la retire de la liste. Un refus du serveur (422) est rattaché au champ (`fieldFromServerError`) : l'interface revient à l'étape concernée, affiche le message, y place le focus et **conserve toute la saisie**.

## Mouvement
Entre étapes : fondu + léger déplacement latéral en 220 ms (`motion.page`). Carte : bordure jade + coche qui apparaît (180 ms). Puces et lignes du récapitulatif : entrée/sortie 120 ms et réarrangement animé. Feuille de récapitulatif et tiroir : glissement 260 ms. Recherche : barre indéterminée tant que `POST /v1/repairs` n'a pas répondu (état lié à la mutation, pas à un minuteur). **Réduction des animations** : tout est supprimé (`useReducedMotion` et transitions CSS à 0 ms).

## Accessibilité
Étapes : navigation nommée, `aria-current="step"`, nom « Étape n sur 3 : …, terminée / en cours / à venir » ; les étapes passées et celles dont les précédentes sont valides sont des boutons. Cartes : `radio` / `checkbox` avec `aria-checked`, activables à Espace et Entrée (traité explicitement : react-native-web ne le fait que pour les rôles `button` et `link`). Après un changement d'étape ou une erreur, le focus va au titre de l'étape ou au champ fautif. Feuille mobile : le focus entre dans la feuille, Échap la ferme, le focus revient au bouton. Anneau de focus visible **au clavier seulement** (équivalent de `:focus-visible`). Contrastes de la palette vérifiés par test (11 paires, AA).

## Vérifié (navigateur Chromium, pile Docker réelle, Keycloak)
Voir `docs/progress.md`, section « Refonte de Mes réparations », pour les nombres et les journaux. Fichiers : `tests/e2e/specs/customer-repairs-wizard.spec.ts` (12 scénarios), `customer-repairs.spec.ts` (adapté), `Frontend/apps/customer/src/services/repairsRules.test.ts` (9 tests).

## Non vérifié / limites
- **Android et iOS** : jamais exécutés. `position: sticky` n'existe pas en natif : le bas de page n'y est pas collé (repli : les boutons suivent le formulaire) ; la gestion du clavier natif (`KeyboardAvoidingView`) est écrite, non essayée.
- **Clavier mobile** (web) : non essayé sur un vrai téléphone ; sur iOS Safari, un clavier à l'écran peut masquer la barre collée.
- Lecteur d'écran réel : non essayé (vérification par rôles, noms et états ARIA seulement). Firefox et Safari : non testés.
- Les modèles d'équipement de l'API n'ont pas d'image propre : tous reprennent la même illustration de machine.
- La barre latérale et les boutons de la coque restent violets (décision : « conserver la sidebar »). Les cartes de propositions du détail (composant partagé) gardent leur style actuel.
- Le chargement « Recherche en cours » dure le temps de la requête (appel synchrone) ; il n'y a pas de pourcentage d'avancement, le serveur n'en fournit pas.
