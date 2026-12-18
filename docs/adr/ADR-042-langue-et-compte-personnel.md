# ADR-042 : français / anglais et « mon compte »

Date : 2026-12-17. Statut : vérifié sur la pile locale (voir le rapport d'expérience).

## Langue de l'interface
- La phrase française écrite dans le code sert de clé ; le dictionnaire anglais est versionné (`Frontend/packages/ui/src/locales/`). Les composants partagés traduisent à l'affichage ; `scripts/i18n_extract.mjs` mesure les phrases sans traduction.
- Traductions rédigées par l'assistant de développement, **non relues par un traducteur**. Aucune traduction automatique à l'exécution. Les noms et descriptions de produits, références et saisies restent tels quels.
- **Règle de préférence : le choix explicite le plus récent gagne.** Il est gardé sur l'appareil et, connecté, sur le compte (`orders.user_preferences`, migration V7). Français par défaut : la langue du navigateur ne décide pas.
- La langue de l'interface n'est pas transmise aux assistants : ils continuent de répondre dans la langue du message ou dans celle demandée (ADR des instructions).
- Dates et nombres suivent la langue ; la devise et les montants ne changent pas.

## Mon compte
- `GET/PUT /v1/customers/me` (rôle `customer`) : la fiche de l'appelant, identifiée par son jeton seul. Création d'une fiche de **particulier** si aucune n'existe ; ensuite seules les coordonnées se modifient. Nom, e-mail, type, rôle et rattachement à une entreprise ne sont pas modifiables.
- Identité de connexion, mot de passe et inscription restent chez Keycloak (page d'inscription et console de compte).
- L'e-mail de contact saisi n'est **pas vérifié** (aucun serveur d'envoi configuré) et il est distinct de l'e-mail de connexion, que le jeton ne porte pas. **Observé (2026-12-18)** : « Mot de passe oublié » affiche « Vous devriez recevoir rapidement un courriel » alors que **aucun e-mail n'est envoyé** (Keycloak n'a pas de serveur d'envoi) ; le message est donc trompeur tant que ce serveur n'est pas configuré. Les pages de connexion et d'inscription de Keycloak suivent la langue choisie dans l'application (`ui_locales`, français/anglais activés dans le realm).
- Préférences de notification : aucune notification n'est envoyée aux clients, il n'y a donc rien à régler.
