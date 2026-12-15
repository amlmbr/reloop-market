# Exécuter la CI sur GitHub — état au 2026-11-24 et prérequis restant

## Constat (vérifié sur ce poste)
| Élément | État |
|---|---|
| Dépôt Git du projet | **aucun** : pas de dossier `.git` dans `reloop-market` ni dans ses parents (recherche jusqu'à 3 niveaux au-dessus du dossier du projet) ; pas de remote, pas d'historique |
| Configuration Git globale | présente (identité, LFS). **`http.sslverify=false` est défini globalement** : Git ne vérifie plus aucun certificat. Non modifié (configuration personnelle) ; à remplacer par `git config --global http.sslCAInfo <fichier .pem de l'autorité d'entreprise>` puis `git config --global --unset http.sslverify` |
| Accès GitHub | **aucun accès utilisable** : pas de CLI `gh`, aucun assistant d'identifiants GitHub dans la configuration Git (seul un fournisseur Hugging Face), GitHub Desktop installé mais aucun dépôt enregistré et aucune session constatée |
| Fichier de pipeline | `.github/workflows/ci.yml` : 4 jobs sur `ubuntu-latest`, **aucune référence à `secrets.`** (rien à configurer côté GitHub) ; vérifié par **actionlint 1.7.7 : aucune erreur** (`docs/evidence/validation-20261123/41-actionlint.txt`) et par `scripts/run_ci_locally.py` (job `fast` rejoué dans un dossier neuf, 218 s) |
| Répétition à blanc d'un premier commit | dans une copie jetable : 1 292 fichiers, 77,7 Mo, **aucun fichier sensible suivi** (`.env`, `.local-pg.env`, `corporate-ca*.pem`, `backups/`, `*.dump` sont ignorés), aucune valeur secrète du `.env` retrouvée dans un fichier suivi (`40-git-repetition-a-blanc.txt`) |

**Conséquence : la CI distante n'a PAS été exécutée.** Aucun dépôt n'a été créé, rien n'a été publié.

## Prérequis précis restant (à fournir par l'équipe)
1. Un compte GitHub avec le droit de créer un dépôt **privé** (organisation de l'école ou compte personnel).
2. Une authentification utilisable depuis ce poste : soit connexion dans GitHub Desktop, soit un jeton d'accès personnel à portée limitée (`repo`, `workflow`) saisi par vous dans l'assistant d'identifiants Windows. **Aucun jeton ne doit être donné à l'assistant ni écrit dans un fichier du dépôt.**
3. Derrière l'interception TLS : configurer `http.sslCAInfo` (voir plus haut) avant de pousser.

## Procédure (à exécuter par vous, une fois les prérequis réunis)
```powershell
cd <racine-du-dépôt>     # le dossier qui contient docker-compose.yml, quel que soit son emplacement sur votre poste
git init -b main
git status --short | Select-String -Pattern "\.env$|corporate-ca|backups|\.dump"   # doit ne rien afficher
git add -A
git commit -m "ReLoop Market : premier commit"
# créer un dépôt PRIVÉ vide sur GitHub (jamais public), puis :
git remote add origin https://github.com/<compte>/<depot-prive>.git
git push -u origin main
```
Puis dans GitHub : onglet **Actions** → workflow `ci` → suivre les 4 jobs (garde-fous et tests rapides ; compilation Java 21 et images ; plateforme réelle ; temps réel nocturne). Attendus : le job `fast` (≈ 4 min) a déjà passé en local ; le job « plateforme réelle » construit toutes les images (25 à 40 min sur un exécuteur GitHub) ; la clé de pseudonymisation `PSEUDO_KEY` est générée par `scripts/setup.py` dans le job, elle n'est donc pas un secret GitHub.

## Ce qui peut échouer sur un vrai exécuteur (non éprouvé ici)
Différences Linux/Windows (`.venv/bin`), délais d'images Docker Hub, exécuteur sans GPU ni Ollama (les tests dépendant du modèle local sont ignorés par conception), durée maximale d'un job. Chaque point sera lisible dans les journaux d'Actions ; aucune réussite ne doit être annoncée avant ce premier passage.
