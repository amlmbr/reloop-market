# Configurations locales à fournir

Certains fichiers dont ReLoop Market a besoin **ne sont pas versionnés** : ils contiennent un secret, dépendent de votre poste ou se régénèrent. Un dépôt cloné à neuf démarre avec la procédure du [démarrage rapide](quickstart.md) ; ce document dit ce qui manque volontairement dans le dépôt et comment l'obtenir. **Aucun secret n'est copié dans un fichier suivi par Git** : seules les valeurs publiques sont dans `.env.example`.

| Fichier ou élément | Rôle | Obligatoire | Comment l'obtenir |
|---|---|---|---|
| `.env` | secrets (mots de passe de bases, clés, secret Keycloak), ports, URLs | oui | `python scripts/setup.py` le crée avec des secrets aléatoires ; il ajoute les variables manquantes sans toucher aux existantes (`--force` régénère tout : les volumes existants gardent leurs anciens mots de passe, voir [databases.md](databases.md)). `python scripts/up.py` l'appelle déjà. Jamais affiché ni versionné |
| `.env.example` | modèle public (aucun secret) | fourni | suivi par Git ; `python scripts/gen_env_examples.py` le régénère |
| `corporate-ca.pem` (`Backend/services/` pour les services Java, Airflow et Flink ; dans le dossier du service pour les services Python) | autorité racine d'un réseau qui intercepte le TLS (antivirus, proxy d'entreprise) | **non** : seulement derrière un tel réseau | `python scripts/export_corporate_ca.py --match "<nom de l'autorité>"` (Windows ; exporte seulement les certificats dont le sujet correspond ; `--out` choisit le dossier) ; ignoré par Git. Mécanisme ci-dessous |
| `Frontend/apps/customer/dist`, `Frontend/apps/admin/dist` | applications web exportées | pour les applications web | `python scripts/up.py --apps` (ou `npm run export:web -w @reloop/customer` et `-w @reloop/admin`) ; ignorés par Git |
| `.env.iso` | variables de la pile isolée de mesure (`reloop-iso`) | non | copie de `.env` avec d'autres ports, voir [pile-isolee-inspection.md](pile-isolee-inspection.md) ; `scripts/iso_env.py` le charge ; ignoré par Git |
| `.local-pg.env` | mot de passe de votre PostgreSQL local, ligne `LOCAL_PG_PASSWORD=…` | non | à créer pour `scripts/load_local_databases.py` seulement (sinon le mot de passe est demandé) ; ignoré par Git |
| `Backend/data/database/demo/dist/` | images de bases de démonstration | non | `scripts/build_demo_images.py` ; ignoré par Git |
| Ollama et le modèle `llama3.2` | modèle de l'assistant | non | installés sur le poste ; sans eux tout fonctionne sauf la page Assistant (« indisponible ») |
| Clés de test Stripe (`STRIPE_*` dans `.env`) | paiement Stripe en **mode test** | non | voir [paiement-stripe-test.md](paiement-stripe-test.md) ; sans elles, le fournisseur de paiement simulé est utilisé et les tests Stripe sont ignorés. Jamais de clé réelle |
| Java 21, Docker Desktop, Python 3.12, Node 22 ou plus | outils de construction | Docker, Python et Node oui ; Java 21 seulement hors Docker | les constructions et tests Java passent par Docker (`python scripts/maven_test.py`) |

Fichiers d'état locaux, créés par les outils et ignorés par Git : `.test-run/` (verrou et registre des exécutions de test), `backups/`, `.kube/`, `tests/e2e/test-results/`.

## Pourquoi le certificat d'entreprise est facultatif

Les 11 Dockerfile qui le citent utilisent le même mécanisme : `COPY requirements.txt corporate-ca*.pem ./` (ou `COPY pom.xml corporate-ca*.pem /tmp/ca/`, avec le contexte nommé `services` pour Airflow et Flink). Le joker `corporate-ca*.pem` est placé **à côté d'une source obligatoire** (`requirements.txt` ou `pom.xml`) : s'il ne correspond à aucun fichier, il est ignoré et la copie réussit. Ensuite, chaque installation teste le fichier (`RUN if [ -f corporate-ca.pem ]; then … --cert corporate-ca.pem …; else … ; fi`) : sans PEM, la construction suit le chemin normal ; avec un PEM, elle l'utilise pour `pip`, Maven et le magasin de certificats du conteneur.

Vérifié le 2026-12-16 avec des Dockerfile d'essai de même forme : sans PEM, la construction réussit et affiche `PEM-ABSENT` ; avec un PEM, elle affiche `PEM-PRESENT` ; avec le contexte nommé, de même ; l'ancien constructeur (`DOCKER_BUILDKIT=0`) accepte aussi le joker sans correspondance. Cette garantie tient tant que le joker reste **accompagné d'une source obligatoire** : une ligne `COPY corporate-ca*.pem ./` seule échouerait sans PEM. Aucun script de démarrage (`up.py`, `setup.py`) n'exige ce fichier.

## Vérifier qu'aucun fichier local n'est suivi par erreur

```powershell
git status --short | Select-String -Pattern "\.env$|corporate-ca|backups|\.dump|\.local-pg"   # doit ne rien afficher
python scripts/secret_scan.py                                                                  # valeurs secrètes du .env, motifs de clés : doit répondre « OK »
```

Les règles d'exclusion sont dans `.gitignore`. Aucun fichier exclu n'est nécessaire au démarrage : chacun est soit généré par la procédure ci-dessus, soit optionnel.
