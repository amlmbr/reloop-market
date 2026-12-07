# ADR-021 — gRPC interne pour la lecture des exemplaires (2026-12-07)

## Contexte
`repairs-service` interrogeait l'inventaire **une fois par produit** (`GET /v1/inventory/units?product_id=…`) pour la correspondance, les
recommandations et le plan d'achats : jusqu'à 40 appels successifs pour une recommandation. Le cours réserve gRPC à la communication interne
fréquente à contrat fortement typé ; REST reste le contrat des navigateurs et des intégrateurs.

## Décision
- Contrat unique : `Backend/contracts/proto/inventory/v1/inventory.proto` ; code Java et Python **généré à la construction**, jamais versionné.
- `BatchListCertifiedUnits` : **ajoutée** au contrat proposé le 2026-11-20. `BatchGetAvailability` seule ne répondait pas au besoin réel
  (elle donne des quantités agrégées, pas les exemplaires avec leur grade et leur numéro de série).
- Serveur dans le service d'inventaire (port 9090), mêmes services métier que le REST ; jeton Keycloak revalidé (même décodeur), rôles par
  méthode, refus par défaut.
- Client dans `repairs-service` : échéance de 2 s ; toute erreur devient « résultat inconnu » (`Upstream`), jamais « aucun stock ».
- Pas de repli REST : un repli masquerait la panne et doublerait les chemins à tester.

## Conséquences et limites
- Port **non publié** sur l'hôte et non routé par la passerelle.
- **TLS côté serveur** (ajouté le 2026-12-07) : le service Compose `grpc-certs` génère une autorité locale et le certificat de `stock-service` dans
  des volumes Docker ; la clé de l'autorité est détruite aussitôt ; les clients (`repairs`, `catalog`) vérifient le certificat. **Pas de mTLS** :
  le client reste identifié par son jeton. Le REST entre conteneurs reste sans TLS. Certificat valable 825 jours, sans rotation automatique.
- Au plus 100 produits par appel et 100 exemplaires par produit (même borne que le REST).
- Pas de reprise automatique ni de disjoncteur côté client ; la surveillance de `repairs-service` relance les dossiers en attente.
- Pas de flux (streaming) : les volumes ne le justifient pas.

## Preuves
- JUnit `InventoryGrpcServiceTest` (4 tests, serveur en mémoire) ; pytest `tests/unit/test_inventory_grpc.py` (client).
- TLS : client avec la bonne autorité accepté ; client en clair et client avec une autre autorité refusés (même fichier).
- `tests/integration/repairs/test_grpc_inventory.py` : 6 tests sur les conteneurs réels (jeton absent/forgé, rôles, arguments, égalité avec le
  REST, dossier apparié via gRPC, port non publié).
- Mesure : [grpc-vs-rest-20261207.txt](../evidence/grpc-vs-rest-20261207.txt) — pour 40 produits, médiane 78,9 ms (40 appels REST) contre
  1,5 ms (1 appel gRPC). L'essentiel du gain vient du **regroupement** ; à un produit, 2,9 ms contre 1,5 ms.
