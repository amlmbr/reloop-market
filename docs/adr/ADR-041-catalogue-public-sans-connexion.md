# ADR-041 : catalogue publié lisible sans connexion

Date : 2026-12-17. Statut : vérifié sur la pile locale (voir le rapport d'expérience).

## Contexte
ADR-025 ne rendait publiques que les routes de connexion (puis, avec ADR-038, la lecture d'une photographie). Le catalogue et les fiches exigeaient un compte : un visiteur ne pouvait rien consulter avant de s'inscrire.

## Décision
- Trois routes en **lecture seule** : `GET /v1/catalog/public/products`, `/products/{id}`, `/referentials`, ouvertes par un emplacement NGINX exact (GET et HEAD, limite par adresse), sans validation de jeton.
- Le service ne renvoie que les références **publiées et actives** ; un brouillon, une référence retirée ou inconnue répondent de la même façon (404).
- **Projection explicite**, champ par champ : un champ ajouté au document MongoDB ne devient pas public par accident. Ni disponibilité ni quantité (elles exigent un jeton), ni version, ni champs internes.
- L'API GraphQL et toutes les écritures restent inchangées (jeton exigé).

## Conséquences
- La disponibilité n'est affichée qu'après connexion : la lire sans compte demanderait un compte de service, que le projet n'a pas créé.
- Les prix et les fiches publiés deviennent consultables par tout visiteur, y compris par des robots : la limite par adresse est le seul frein.
- Le test de passerelle vérifie que les routes ouvertes par NGINX sont exactement les routes `x-public` du contrat.
