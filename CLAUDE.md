# CLAUDE.md — ReLoop Market

Les conventions, responsabilités, commandes et critères de vérification sont dans [AGENTS.md](AGENTS.md) : les appliquer.

Rappels spécifiques à Claude Code :
- Ne jamais afficher le contenu de `.env` ni coller un secret dans une réponse, un test ou un fichier versionné.
- Environnement connu : Windows + Git Bash/PowerShell ; Docker Desktop ; JDK local 17 (le projet exige Java 21 : builds Java via Docker ou JDK 21) ;
  pas de `psql`/`mongosh` locaux (utiliser les tests Python ou `docker compose exec`). `pip` derrière un intermédiaire TLS : `--cert`, jamais `--trusted-host`.
- Les documents pédagogiques d'origine sont `Projet_final_Market.docx` et `Market.pptx` (dossier Téléchargements de l'utilisateur,
  hors dépôt) ; leurs exigences sont tracées dans `docs/requirements-matrix.md`.
- Avant de déclarer un incrément fini : lancer les tests, mettre à jour `docs/progress.md` et la matrice, régénérer le dictionnaire si une migration a changé.
