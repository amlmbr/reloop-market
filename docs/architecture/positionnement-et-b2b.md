# Positionnement multisectoriel et préparation du B2B

## Positionnement

ReLoop Market propose des **pièces, moteurs, équipements et matériels** de réemploi ou reconditionnés. La plateforme accueille **plusieurs secteurs**, avec **priorité à l'automobile et à l'aéronautique**, sans exclure les autres (industrie et maintenance, électroménager, agriculture, construction, et tout secteur ajouté ensuite).

Deux choses à ne pas confondre :
- **présent dans les données** : secteurs qui ont des références publiées (automobile, aéronautique civile, industrie) ;
- **accueilli** : secteurs du référentiel sans référence à ce jour (électroménager, agriculture, construction, autres). Aucune offre n'y est affichée ni inventée.

Pour l'automobile et l'aéronautique comme ailleurs, ReLoop **n'affirme aucune compatibilité, certification ni aptitude à l'installation** qui ne figure pas dans les données de la référence. Les documents affichés sont ceux réellement enregistrés.

## Quatre notions distinctes

| Notion | Où elle vit | Valeurs | Modifiable sans code |
|---|---|---|---|
| Secteur du produit | référentiel `sector`, champ `sector` | automobile, aéronautique, industrie… | oui (Réglages, administration) |
| Nature du produit | référentiel `nature`, champ `nature` | pièce, moteur, équipement, matériel | oui (API des référentiels) |
| Catégorie de pièce | référentiel `category`, champ `category` | pompe, carte, moteur, capteur, accessoire | oui pour le catalogue ; **non pour l'appariement des réparations** (voir limites) |
| État | champ `condition` | reconditionné, réemploi testé, occasion, neuf de surplus | non (liste fermée) |
| Type de client | `customers.customer_type` | professionnel, particulier | colonne préparée, non exploitée |

L'état et la nature ne sont renseignés que s'ils sont justifiés par la saisie ; le jeu de démonstration ne pose que « pièce » et « moteur » (déduit de la catégorie) et aucun « équipement » ni « matériel ».

## Cohérence du secteur

Le même référentiel sert : les fiches et la saisie au back-office, les filtres de la boutique et du tableau de gestion, la bibliothèque d'images, et les recherches des assistants (un secteur ajouté est reconnu quand la demande nomme « secteur … »).

## Limites connues

- **Réparations** : la base et l'assistant de saisie n'acceptent que les cinq catégories d'origine. Une catégorie ajoutée est vendable au catalogue mais non appariée.
- Les photos de l'accueil et le texte du film ne montrent que trois secteurs ; les autres sont listés en texte.
- Assistant : un secteur ajouté n'est reconnu dans une recherche que si la demande contient « secteur » ou « domaine » ; la navigation assistée vers ce secteur n'est connue qu'après une telle lecture.

## B2B

### Ce qui fonctionne aujourd'hui

- Une **entreprise cliente** est une ligne `customers` (`company_name`, coordonnées) avec **au plus un compte de connexion** (`auth_issuer`, `auth_subject`).
- Commandes, livraisons, paiements et réparations sont filtrés par propriétaire **côté serveur** : un compte n'accède qu'aux données de son entreprise (tests d'accès directs et d'isolation par l'assistant).

### Ce qui est préparé (schéma seulement, aucun effet fonctionnel)

- `customers.customer_type` (migration `orders` V5), `PROFESSIONAL` par défaut.
- Table `company_members` : plusieurs utilisateurs par entreprise, rôles `OWNER`, `BUYER`, `VIEWER`. Contraintes : un compte appartient à une seule entreprise, et le titulaire d'une entreprise ne peut pas en rejoindre une autre (V5, V6 ; `tests/integration/db/test_b2b_schema.py`). Le service ne peut que la lire, et **ne la lit pas encore**.

### Droits cibles (à développer)

| Action | OWNER | BUYER | VIEWER |
|---|---|---|---|
| Voir commandes, livraisons, réparations de l'entreprise | oui | oui | oui |
| Commander, accepter un devis | oui | oui | non |
| Gérer les membres et les adresses | oui | non | non |
| Voir les factures | oui | oui | non |

Règle d'isolation à respecter partout : l'entreprise de l'appelant se **déduit de son jeton** (jamais d'un identifiant envoyé par le client), toute lecture et écriture filtre sur elle, et un objet d'une autre entreprise répond « introuvable ».

### Reste à développer

| Domaine | Adaptations nécessaires |
|---|---|
| Rattachement | invitation et retrait de membres, résolution de l'entreprise dans orders, payment, repairs et l'assistant, tests d'isolation entre entreprises et entre rôles |
| Devis | objet devis (lignes, prix figés, validité, statut), acceptation par un rôle habilité, conversion en commande sans double réservation |
| Commandes professionnelles | référence d'achat du client, validation interne, livraisons et adresses multiples, quantités importantes et réapprovisionnement |
| Facturation | numérotation légale continue, mentions obligatoires, TVA et identifiants fiscaux, avoirs, conservation ; aujourd'hui **aucune facture** n'est produite |
| Conditions commerciales | tarifs et remises par entreprise, encours, délais de paiement, conditions générales acceptées et datées |

Rien de ce tableau n'existe aujourd'hui.
