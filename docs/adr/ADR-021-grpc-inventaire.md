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
- **TLS mutuel** (2026-12-07) : le service `grpc-certs` (`Backend/infrastructure/grpc/gen-certs.sh`) tient une autorité locale et émet le certificat
  de `stock-service` et un certificat client pour `repairs` et pour `catalog`. Le serveur refuse un client sans certificat ou signé par une autre
  autorité ; le jeton Keycloak reste exigé en plus. Chaque service ne monte que ses fichiers ; la clé de l'autorité n'est montée que par le script.
- **Renouvellement automatique** : certificats de 30 jours, réémis quand il en reste moins de 10 (contrôle toutes les heures). Le serveur relit ses
  fichiers toutes les 30 s, les clients à l'appel suivant : aucun redémarrage. L'autorité (825 jours) est renouvelée en gardant l'ancienne dans la
  liste de confiance le temps de réémettre les certificats.
- **Révocation** (2026-12-08) : `gen-certs.sh revoke repairs|catalog` inscrit le certificat client dans une liste de révocation, publiée au serveur
  **avant** l'émission du nouveau certificat. `stock-service` la consulte à **chaque appel**, donc aussi sur une connexion déjà ouverte, et refuse
  tout appel si la liste manque ou n'est plus à jour (30 jours ; elle est republiée à chaque passe, toutes les heures).
- **Changement d'autorité** (`gen-certs.sh rotate-ca`) : nouvelle autorité acceptée à côté de l'ancienne, certificats réémis à la passe suivante,
  ancienne autorité retirée après un délai (1 h par défaut). Aucun service redémarré.
- Limites : autorité locale de développement (pas de PKI d'entreprise) ; la révocation est une commande manuelle et ne vise que les certificats
  clients ; le REST entre conteneurs reste sans TLS.
- Au plus 100 produits par appel et 100 exemplaires par produit (même borne que le REST).
- Pas de reprise automatique ni de disjoncteur côté client ; la surveillance de `repairs-service` relance les dossiers en attente.
- Pas de flux (streaming) : les volumes ne le justifient pas.

## Preuves
- JUnit `InventoryGrpcServiceTest` (4 tests, serveur en mémoire) ; pytest `tests/unit/test_inventory_grpc.py` (client).
- TLS mutuel : client en clair, sans certificat ou avec un certificat étranger refusé ; certificats réémis puis appel réussi sans redémarrage.
- `tests/integration/repairs/test_grpc_inventory.py` : 8 tests sur les conteneurs réels (jeton absent/forgé, rôles, arguments, égalité avec le
  REST, dossier apparié via gRPC, port non publié, refus mTLS, renouvellement).
- `tests/integration/repairs/test_grpc_revocation.py` : certificat révoqué refusé sur une connexion ouverte et sur une nouvelle ; autorité
  remplacée sans coupure, puis certificats de l'ancienne refusés (2 tests, 2026-12-08 ; 10 réussis avec le fichier précédent).
- Mesure : [grpc-vs-rest-20261207.txt](../evidence/grpc-vs-rest-20261207.txt) — pour 40 produits, médiane 78,9 ms (40 appels REST) contre
  1,5 ms (1 appel gRPC). L'essentiel du gain vient du **regroupement** ; à un produit, 2,9 ms contre 1,5 ms.
