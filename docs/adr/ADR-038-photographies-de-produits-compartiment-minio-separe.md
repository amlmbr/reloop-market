# ADR-038 — Photographies de produits envoyées depuis le back-office : compartiment MinIO séparé du lac de données

Statut : acceptée, 2026-12-11. **Réalisé et vérifié** : tests unitaires du catalogue (78), contrats (53), tests d'intégration sur la pile réelle (15, dont l'isolation des comptes MinIO), parcours navigateur (6 : back-office puis boutique).

## Contexte
Une fiche produit référence ses photographies par un chemin (`images` dans MongoDB). Jusqu'ici, seules des photographies du dépôt (`docs/assets`, servies comme fichiers statiques `/photos/`) existaient : le formulaire « Nouveau produit » n'avait **aucun champ image**. Besoin : à la création, le gestionnaire du catalogue choisit une image **ou laisse vide**.

## Décisions
1. **Où : MinIO, compartiment `product-images`, distinct des zones du lac** (`raw`, `staging`, `curated`, `consumption`). Le lac de données (ADR-008) est réservé aux tables du pipeline ; y mélanger des photographies brouillerait ses droits, ses règles de conservation et ses tests. Deux comptes, deux politiques : `catalog_images` (lecture/écriture/suppression sur `product-images/*` seulement) et `spark_pipeline` (zones du lac seulement). **Testé** : chaque compte reçoit `AccessDenied` sur le compartiment de l'autre, et le compte des images ne peut rien écrire dans `curated`.
2. **Qui parle à MinIO : le catalogue seulement** (SDK `minio`). Le navigateur n'a jamais d'accès direct à MinIO ; le fichier passe par la passerelle puis le catalogue, qui valide.
3. **Envoi après création** : le formulaire crée la fiche (GraphQL) puis envoie le fichier (`POST /v1/catalog/products/{id}/images`, multipart, jeton, rôles `admin` et `catalog_manager`). Si l'envoi échoue, **la fiche reste créée** et le message le dit (« Produit créé, mais la photographie n'a pas pu être envoyée… ») : aucune perte de saisie. Sans image : état valide, la boutique affiche « Photo indisponible ».
4. **Validation et réencodage côté serveur** : JPEG, PNG ou WebP, 5 Mo, 40 millions de pixels au plus ; le fichier est ouvert, vérifié, orienté, aplati sur fond blanc si transparent, réduit à 1600 px et **réencodé en JPEG** (qualité 85). Conséquences : métadonnées **EXIF et position GPS supprimées**, charges cachées dans un fichier polyglotte supprimées, bombes de décompression refusées, SVG refusé. L'extension et le type annoncés par le client ne sont jamais crus.
5. **Provenance obligatoire** (même exigence que le dossier de design) : type de représentation (`instance`, `model`, `family`), description (`alt`), crédit, licence ; source facultative. Ni photo « générée » ni source inventée.
6. **Idempotence** : l'identifiant de l'image est dérivé du produit et du **contenu normalisé** ; renvoyer la même photo (coupure réseau) ou l'envoyer deux fois en même temps n'en crée qu'une (2e réponse `200` + `Idempotent-Replay: true`). La même photo sur deux produits donne deux identifiants distincts : en retirer une ne casse jamais l'autre. En cas de conflit de version, le fichier écrit est supprimé (aucun orphelin).
7. **Panne de MinIO** : l'envoi répond `503 image_storage_unavailable` ; la création de produit, la lecture du catalogue et les photographies historiques ne dépendent pas de MinIO (profil `data`). *Vérifié par test unitaire ; non rejoué en arrêtant le vrai MinIO.*

## Exception explicite : une route publique de plus
`GET`/`HEAD /v1/catalog/images/{id}.jpg` est **lisible sans jeton**, alors que ADR-025 ne rendait publiques que les routes de connexion. Raison : une balise `<img>` ne peut pas envoyer de jeton, et les photographies historiques sont déjà des fichiers statiques publics. Garde-fous : chemin **exact** (32 caractères hexadécimaux aléatoires), GET et HEAD seulement (405 sinon), limite de débit par adresse, `Cache-Control: public, immutable`, `X-Content-Type-Options: nosniff`. L'envoi et le retrait exigent toujours un jeton et un rôle. Le contrat marque cette route `x-public` et les tests de contrat énumèrent désormais **exactement** : les cinq routes de connexion + cette lecture ; la configuration NGINX est comparée au contrat. **Conséquence à assumer** : quiconque connaît l'adresse d'une image la voit ; une photographie ne doit donc jamais contenir de donnée confidentielle (aucun usage prévu pour des documents privés).

## Passerelle
- L'envoi a son propre emplacement avec un corps limité à **6 Mo** (5 Mo de fichier + champs) ; toutes les autres routes gardent `RELOOP_MAX_BODY` (1 Mo). `client_max_body_size` n'acceptant pas de variable, une copie `@routed_upload` de `@routed` existe ; un test de contrat vérifie qu'elles restent identiques.
- Constat sur la pile réelle : la sous-requête interne `/_auth` applique la limite à la taille annoncée de la requête d'origine ; elle est donc aussi relevée à 6 Mo (elle ne transporte aucun corps).

## Limites connues
- Le formulaire de **modification** ne change pas les photographies ; le détail d'un produit permet de **retirer** une photographie envoyée. Les photographies historiques ne se retirent pas d'ici.
- Une seule taille est servie (1600 px max) pour les photographies envoyées ; les trois variantes (480/960/1600) restent propres aux photographies du dépôt.
- Les fichiers de MinIO ne sont pas supprimés quand une fiche est supprimée ou purgée : seul le retrait explicite les efface.
- Sélecteur de fichier : web seulement ; l'application mobile ne propose pas encore l'envoi.
