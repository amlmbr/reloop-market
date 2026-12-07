# Analyse des références (design responsive et animations)

Date des consultations : **2026-11-06**. Ce document distingue ce qui a été **réellement fait**, ce qui a été **observé**, les **hypothèses** et les **limites**.
Aucune référence visuelle (Figma, Dribbble, captures) n'a été jointe à la demande : **aucune analyse d'une boutique ou d'un tableau de bord tiers n'a été faite**.

## 1. REA (`https://github.com/morluto/rea`) — disponibilité et compatibilité

| Vérification | Résultat constaté |
|---|---|
| Dépôt joignable | oui (HTTP 200 le 2026-11-06) ; README lu en entier (30 Ko) |
| Ce que c'est | boîte à outils de rétro-ingénierie exposée en serveur MCP et en CLI (binaires natifs, applications JavaScript/Electron, assemblies .NET, sites web, bases SQLite). Ce n'est pas une bibliothèque d'interface. |
| Prérequis annoncés | Node.js 22.x ≥ 22.23.4, **24.x ≥ 24.22.1** ou ≥ 26.12.1 (confirmé par `npm view rea-agents engines` : paquet `rea-agents` 6.8.0) ; navigateur de la famille Chrome pour l'analyse de sites |
| Environnement local | Node.js **v24.9.0** : **inférieur au minimum requis (24.22.1)** → incompatible sans mise à jour de Node |
| Installation | `npx rea-agents setup` **modifie la configuration globale de l'agent** (enregistre un serveur MCP et des instructions de workflow) : **non exécuté** (règle du projet : aucune modification globale à l'aveugle, aucune dépendance du projet à cet outil) |
| Déjà présent ? | non : pas de commande `rea` dans le PATH, aucun outil MCP REA dans cette session |
| Session | cette session tourne dans l'application Claude (onglet Code), pas dans Cowork ; la compatibilité de REA avec Cowork n'a **pas** été vérifiée |

**Conclusion honnête : REA n'a pas été utilisé et aucune analyse REA n'a été réalisée.** L'outil n'était ni installé, ni compatible avec la version de Node locale, et la procédure d'installation touche à la configuration globale. Pour l'utiliser, il faudrait d'abord mettre Node à jour, puis exécuter `npx rea-agents setup` de façon délibérée, en dehors du projet.

## 2. Références publiques réellement consultées

| N° | URL exacte | Question posée | Outil réellement utilisé |
|---|---|---|---|
| 1 | https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/ | Comment un tiroir ou une feuille modale doit-il gérer le focus, Tab et Échap ? | `curl` + extraction du texte (page lue) |
| 2 | https://docs.expo.dev/router/advanced/platform-specific-modules/ | Comment isoler les adaptations web sans casser le mobile ? | `curl` + extraction du texte (page lue) |
| 3 | https://docs.swmansion.com/react-native-reanimated/docs/device/useReducedMotion/ | Comment lire la préférence « réduire les animations » ? | `curl` : page récupérée, mais son contenu est rendu côté client et **l'extraction de texte n'a rendu que la navigation** ; la consigne n'a donc **pas** été lue. Le comportement a été vérifié par test (voir §4). |

Les références 1 à 3 sont des documents, pas des interfaces : elles ont informé le **comportement**, pas l'apparence.

### Observations (page 1, APG « Dialog (Modal) »)
- À l'ouverture, le focus entre dans la boîte ; Tab et Maj+Tab bouclent à l'intérieur ; Échap ferme.
- Le contenu hors de la boîte est inerte (non interactif) et visuellement atténué.
### Observations (page 2, Expo Router)
- Les extensions de plateforme (`.web.tsx`, `.native.tsx`…) sont prises en charge, à condition qu'une version sans extension existe aussi, pour que les routes restent universelles.
### Hypothèses
- Le focus initial sur le bouton « Fermer » du tiroir est un choix raisonnable (contenu court) ; non validé avec des utilisateurs.

## 3. Adaptations retenues (réimplémentation originale)
| Observation | Adaptation dans ReLoop |
|---|---|
| Boîte modale : focus piégé, Échap, arrière-plan inerte | `NavigationDrawer` (`Frontend/packages/ui/src/shell.tsx`) : focus sur « Fermer », Tab bouclé, Échap, attribut `inert` sur le fond, focus rendu au burger ; `AccessibleDialog` (`dialog.tsx`) s'appuie sur `Modal` (piège de focus fourni par react-native-web) |
| Routes universelles | aucun fichier `.web.tsx` n'a été nécessaire : la coque lit la largeur (`useWindowDimensions`) et les rares API web sont gardées par `Platform.OS === 'web'` |
| Réduction des animations | `useReducedMotion` (Reanimated) dans le tiroir, la feuille, les favoris, le badge du panier |

## 4. Limites et licences
- Aucun code, aucune image, aucune marque ni feuille de style tiers n'a été reproduit : les illustrations sont des SVG écrits pour ce projet, le logo est original, la police est la police système (aucune licence à vérifier).
- Les trois pages consultées sont de la documentation publique ; rien n'en est copié.
- Le style (néo-brutalisme maîtrisé + dégradés + cartes arrondies) est la **direction choisie par la demande** ; il n'est pas présenté comme issu d'une analyse de produit existant.
- Aucun portfolio Figma/Dribbble n'a été ouvert : la composition a été dessinée à partir du besoin métier.
